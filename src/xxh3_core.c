/*
 * SPDX-License-Identifier: MPL-2.0
 * Copyright (c) 2026 FredericCJF
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at mozilla.org/MPL/2.0/.
 */

/**
 * @file
 * @brief Scalar XXH3 algorithm shared by the public modules (private).
 *
 * @details Implements sections "XXH3 algorithm overview" to "Long inputs"
 * of the xxHash format specification v0.2.0. Function names give the input
 * length class they handle, as in that document.
 *
 * All arithmetic is on unsigned bit-precise integers and wraps modulo
 * 2^32 or 2^64 as the specification requires (CERT INT30-C, exception 1).
 * Every shift distance is a constant below the operand width (CERT
 * INT34-C). Input and secret octets are read through character pointers
 * only (CERT EXP39-C), at offsets bounded by the input length or by
 * #XXH3_MIN_SECRET_SIZE (CERT ARR30-C).
 */

#include "xxh3_core.h"

#include <limits.h>
#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "xxh3_dispatch.h"

/** Longest input of the 1 to 3 octet class. */
#define XXH3_TINY_MAX (3U)
/** Longest input of the 4 to 8 octet class. */
#define XXH3_SMALL_MAX (8U)
/** Longest input of the short (0 to 16 octet) class. */
#define XXH3_SHORT_MAX (16U)
/** Longest input of the 17 to 128 octet class. */
#define XXH3_MIDSIZE_SPLIT (128U)
/** Octets mixed by one mix16 step. */
#define XXH3_MIX16_SIZE (16U)
/** Octets mixed by one mix32 step of the 128-bit hash. */
#define XXH3_MIX32_SIZE (32U)
/** Rounds of mix16 before the intermediate avalanche (129 to 240). */
#define XXH3_MIDSIZE_ROUNDS (8U)
/** Rounds of mix32 before the intermediate avalanche (129 to 240). */
#define XXH3_MIDSIZE_ROUNDS128 (4U)
/** Secret offset of the rounds after the intermediate avalanche. */
#define XXH3_MIDSIZE_STARTOFFSET (3U)
/** Distance of the last medium-input secret from the secret minimum. */
#define XXH3_MIDSIZE_LASTOFFSET (17U)

/* The constants of the specification stay together, for traceability,
 * even those used by one function only (deviation DEV-08 from the advisory
 * MISRA C:2025 Rule 8.9). */
/* cppcheck-suppress-begin misra-c2012-8.9 */
/** PRIME32_1 of the specification. */
static constexpr xxh3_u64_t g_prime32_1 = XXH3_PRIME32_1;
/** PRIME32_2 of the specification. */
static constexpr xxh3_u64_t g_prime32_2 = 0x85EBCA77U;
/** PRIME32_3 of the specification. */
static constexpr xxh3_u64_t g_prime32_3 = 0xC2B2AE3DU;
/** PRIME64_1 of the specification. */
static constexpr xxh3_u64_t g_prime64_1 = 0x9E3779B185EBCA87U;
/** PRIME64_2 of the specification. */
static constexpr xxh3_u64_t g_prime64_2 = 0xC2B2AE3D27D4EB4FU;
/** PRIME64_3 of the specification. */
static constexpr xxh3_u64_t g_prime64_3 = 0x165667B19E3779F9U;
/** PRIME64_4 of the specification. */
static constexpr xxh3_u64_t g_prime64_4 = 0x85EBCA77C2B2AE63U;
/** PRIME64_5 of the specification. */
static constexpr xxh3_u64_t g_prime64_5 = 0x27D4EB2F165667C5U;
/** PRIME_MX1 of the specification. */
static constexpr xxh3_u64_t g_prime_mx1 = 0x165667919E3779F9U;
/** PRIME_MX2 of the specification. */
static constexpr xxh3_u64_t g_prime_mx2 = 0x9FB21C651E98DF25U;
/* cppcheck-suppress-end misra-c2012-8.9 */

/** The default secret, normative data of the specification. */
static constexpr xxh3_byte_t g_default_secret[XXH3_DEFAULT_SECRET_SIZE] = {
    0xB8U, 0xFEU, 0x6CU, 0x39U, 0x23U, 0xA4U, 0x4BU, 0xBEU, 0x7CU, 0x01U, 0x81U,
    0x2CU, 0xF7U, 0x21U, 0xADU, 0x1CU, 0xDEU, 0xD4U, 0x6DU, 0xE9U, 0x83U, 0x90U,
    0x97U, 0xDBU, 0x72U, 0x40U, 0xA4U, 0xA4U, 0xB7U, 0xB3U, 0x67U, 0x1FU, 0xCBU,
    0x79U, 0xE6U, 0x4EU, 0xCCU, 0xC0U, 0xE5U, 0x78U, 0x82U, 0x5AU, 0xD0U, 0x7DU,
    0xCCU, 0xFFU, 0x72U, 0x21U, 0xB8U, 0x08U, 0x46U, 0x74U, 0xF7U, 0x43U, 0x24U,
    0x8EU, 0xE0U, 0x35U, 0x90U, 0xE6U, 0x81U, 0x3AU, 0x26U, 0x4CU, 0x3CU, 0x28U,
    0x52U, 0xBBU, 0x91U, 0xC3U, 0x00U, 0xCBU, 0x88U, 0xD0U, 0x65U, 0x8BU, 0x1BU,
    0x53U, 0x2EU, 0xA3U, 0x71U, 0x64U, 0x48U, 0x97U, 0xA2U, 0x0DU, 0xF9U, 0x4EU,
    0x38U, 0x19U, 0xEFU, 0x46U, 0xA9U, 0xDEU, 0xACU, 0xD8U, 0xA8U, 0xFAU, 0x76U,
    0x3FU, 0xE3U, 0x9CU, 0x34U, 0x3FU, 0xF9U, 0xDCU, 0xBBU, 0xC7U, 0xC7U, 0x0BU,
    0x4FU, 0x1DU, 0x8AU, 0x51U, 0xE0U, 0x4BU, 0xCDU, 0xB4U, 0x59U, 0x31U, 0xC8U,
    0x9FU, 0x7EU, 0xC9U, 0xD9U, 0x78U, 0x73U, 0x64U, 0xEAU, 0xC5U, 0xACU, 0x83U,
    0x34U, 0xD3U, 0xEBU, 0xC3U, 0xC5U, 0x81U, 0xA0U, 0xFFU, 0xFAU, 0x13U, 0x63U,
    0xEBU, 0x17U, 0x0DU, 0xDDU, 0x51U, 0xB7U, 0xF0U, 0xDAU, 0x49U, 0xD3U, 0x16U,
    0x55U, 0x26U, 0x29U, 0xD4U, 0x68U, 0x9EU, 0x2BU, 0x16U, 0xBEU, 0x58U, 0x7DU,
    0x47U, 0xA1U, 0xFCU, 0x8FU, 0xF8U, 0xB8U, 0xD1U, 0x7AU, 0xD0U, 0x31U, 0xCEU,
    0x45U, 0xCBU, 0x3AU, 0x8FU, 0x95U, 0x16U, 0x04U, 0x28U, 0xAFU, 0xD7U, 0xFBU,
    0xCAU, 0xBBU, 0x4BU, 0x40U, 0x7EU
};

static inline xxh3_u32_t     swap32 (xxh3_u32_t value);
static inline xxh3_u64_t     swap64 (xxh3_u64_t value);
static inline xxh3_u32_t     rotl32 (xxh3_u32_t value, xxh3_u32_t distance);
static inline xxh3_u64_t     rotl64 (xxh3_u64_t value, xxh3_u32_t distance);
static inline xxh3_hash128_t mult64to128 (xxh3_u64_t lhs, xxh3_u64_t rhs);
static inline xxh3_u64_t     mul128_fold64 (xxh3_u64_t lhs, xxh3_u64_t rhs);
static inline xxh3_u64_t     avalanche_xxh64 (xxh3_u64_t hash);
static inline xxh3_u64_t     avalanche (xxh3_u64_t hash);
static inline xxh3_u64_t     rrmxmx (xxh3_u64_t hash, size_t length);
static inline xxh3_u64_t     secret_xor64 (xxh3_byte_t const * p_secret);
static inline xxh3_u64_t     secret_xor32 (xxh3_byte_t const * p_secret);
static inline xxh3_u32_t pack_tiny (xxh3_byte_t const * p_data, size_t length);
static inline xxh3_u64_t short_seed (xxh3_u64_t seed);
static xxh3_u64_t        hash_short64 (xxh3_byte_t const * p_data,
                                       size_t              length,
                                       xxh3_byte_t const * p_secret,
                                       xxh3_u64_t          seed);
static xxh3_u64_t        len_4to8_64 (xxh3_byte_t const * p_data,
                                      size_t              length,
                                      xxh3_byte_t const * p_secret,
                                      xxh3_u64_t          seed);
static xxh3_u64_t        len_9to16_64 (xxh3_byte_t const * p_data,
                                       size_t              length,
                                       xxh3_byte_t const * p_secret,
                                       xxh3_u64_t          seed);
static xxh3_hash128_t    hash_short128 (xxh3_byte_t const * p_data,
                                        size_t              length,
                                        xxh3_byte_t const * p_secret,
                                        xxh3_u64_t          seed);
static xxh3_hash128_t    len_1to3_128 (xxh3_byte_t const * p_data,
                                       size_t              length,
                                       xxh3_byte_t const * p_secret,
                                       xxh3_u64_t          seed);
static xxh3_hash128_t    len_4to8_128 (xxh3_byte_t const * p_data,
                                       size_t              length,
                                       xxh3_byte_t const * p_secret,
                                       xxh3_u64_t          seed);
static xxh3_hash128_t    len_9to16_128 (xxh3_byte_t const * p_data,
                                        size_t              length,
                                        xxh3_byte_t const * p_secret,
                                        xxh3_u64_t          seed);
static inline xxh3_u64_t mix16 (xxh3_byte_t const * p_data,
                                xxh3_byte_t const * p_secret,
                                xxh3_u64_t          seed);
static inline void       mix32 (xxh3_hash128_t *    p_acc,
                                xxh3_byte_t const * p_front,
                                xxh3_byte_t const * p_back,
                                xxh3_byte_t const * p_secret,
                                xxh3_u64_t          seed);
static xxh3_u64_t        len_17to128_64 (xxh3_byte_t const * p_data,
                                         size_t              length,
                                         xxh3_byte_t const * p_secret,
                                         xxh3_u64_t          seed);
static xxh3_u64_t        len_129to240_64 (xxh3_byte_t const * p_data,
                                          size_t              length,
                                          xxh3_byte_t const * p_secret,
                                          xxh3_u64_t          seed);
static xxh3_hash128_t    len_17to128_128 (xxh3_byte_t const * p_data,
                                          size_t              length,
                                          xxh3_byte_t const * p_secret,
                                          xxh3_u64_t          seed);
static xxh3_hash128_t    len_129to240_128 (xxh3_byte_t const * p_data,
                                           size_t              length,
                                           xxh3_byte_t const * p_secret,
                                           xxh3_u64_t          seed);
static xxh3_hash128_t    finish_medium128 (xxh3_hash128_t acc,
                                           size_t         length,
                                           xxh3_u64_t     seed);
static void              hash_long_acc (xxh3_u64_t *        p_acc,
                                        xxh3_byte_t const * p_data,
                                        size_t              length,
                                        xxh3_byte_t const * p_secret,
                                        size_t              secret_size);
static xxh3_u64_t        merge_acc (xxh3_u64_t const *  p_acc,
                                    xxh3_byte_t const * p_secret,
                                    xxh3_u64_t          start);

xxh3_byte_t const * xxh3_core_default_secret (void)
{
    return g_default_secret;
}

xxh3_u64_t xxh3_core_hash64 (xxh3_byte_t const * p_data,
                             size_t              length,
                             xxh3_byte_t const * p_secret,
                             size_t              secret_size,
                             xxh3_u64_t          seed)
{
    xxh3_u64_t hash = 0U;

    if (length <= XXH3_SHORT_MAX)
    {
        hash = hash_short64(p_data, length, p_secret, seed);
    }
    else if (length <= XXH3_MIDSIZE_SPLIT)
    {
        hash = len_17to128_64(p_data, length, p_secret, seed);
    }
    else if (length <= XXH3_SHORT_INPUT_MAX)
    {
        hash = len_129to240_64(p_data, length, p_secret, seed);
    }
    else
    {
        xxh3_u64_t acc[XXH3_ACCUMULATOR_COUNT] = { 0 };

        hash_long_acc(acc, p_data, length, p_secret, secret_size);

        /* The cast widens or keeps the length; it never truncates. */
        hash = xxh3_core_finalize64(acc, p_secret, (xxh3_u64_t)length);
    }

    return hash;
}

xxh3_hash128_t xxh3_core_hash128 (xxh3_byte_t const * p_data,
                                  size_t              length,
                                  xxh3_byte_t const * p_secret,
                                  size_t              secret_size,
                                  xxh3_u64_t          seed)
{
    xxh3_hash128_t hash;

    if (length <= XXH3_SHORT_MAX)
    {
        hash = hash_short128(p_data, length, p_secret, seed);
    }
    else if (length <= XXH3_MIDSIZE_SPLIT)
    {
        hash = len_17to128_128(p_data, length, p_secret, seed);
    }
    else if (length <= XXH3_SHORT_INPUT_MAX)
    {
        hash = len_129to240_128(p_data, length, p_secret, seed);
    }
    else
    {
        xxh3_u64_t acc[XXH3_ACCUMULATOR_COUNT] = { 0 };

        hash_long_acc(acc, p_data, length, p_secret, secret_size);

        /* The cast widens or keeps the length; it never truncates. */
        hash = xxh3_core_finalize128(
            acc, p_secret, secret_size, (xxh3_u64_t)length);
    }

    return hash;
}

void xxh3_core_derive_secret (xxh3_u64_t seed, xxh3_byte_t * p_secret)
{
    xxh3_dispatch_derive_secret(seed, g_default_secret, p_secret);
}

void xxh3_core_init_acc (xxh3_u64_t * p_acc)
{
    p_acc[0U] = g_prime32_3;
    p_acc[1U] = g_prime64_1;
    p_acc[2U] = g_prime64_2;
    p_acc[3U] = g_prime64_3;
    p_acc[4U] = g_prime64_4;
    p_acc[5U] = g_prime32_2;
    p_acc[6U] = g_prime64_5;
    p_acc[7U] = g_prime32_1;
}

xxh3_u64_t xxh3_core_finalize64 (xxh3_u64_t const *  p_acc,
                                 xxh3_byte_t const * p_secret,
                                 xxh3_u64_t          total_length)
{
    return merge_acc(p_acc,
                     &p_secret[XXH3_SECRET_MERGEACCS_START],
                     total_length * g_prime64_1);
}

xxh3_hash128_t xxh3_core_finalize128 (xxh3_u64_t const *  p_acc,
                                      xxh3_byte_t const * p_secret,
                                      size_t              secret_size,
                                      xxh3_u64_t          total_length)
{
    size_t const high_offset =
        (secret_size - XXH3_STRIPE_SIZE) - XXH3_SECRET_MERGEACCS_START;
    xxh3_hash128_t hash = { 0U, 0U };

    hash.low = xxh3_core_finalize64(p_acc, p_secret, total_length);
    hash.high =
        merge_acc(p_acc, &p_secret[high_offset], ~(total_length * g_prime64_2));

    return hash;
}

/**
 * @brief Reverse the order of the four octets of a 32-bit value.
 *
 * @param[in] value Value.
 *
 * @return The byte-swapped value.
 */
static inline xxh3_u32_t swap32 (xxh3_u32_t value)
{
    xxh3_u32_t const octet_mask = 0xFFU;

    return (value << 24U) | ((value & (octet_mask << 8U)) << 8U)
           | ((value >> 8U) & (octet_mask << 8U)) | (value >> 24U);
}

/**
 * @brief Reverse the order of the eight octets of a 64-bit value.
 *
 * @param[in] value Value.
 *
 * @return The byte-swapped value.
 */
static inline xxh3_u64_t swap64 (xxh3_u64_t value)
{
    /* The narrowing casts select a 32-bit half; widening is lossless. */
    return (((xxh3_u64_t)swap32((xxh3_u32_t)value)) << 32U)
           | ((xxh3_u64_t)swap32((xxh3_u32_t)(value >> 32U)));
}

/**
 * @brief Rotate a 32-bit value left.
 *
 * @param[in] value    Value.
 * @param[in] distance Rotation distance; reduced modulo 32.
 *
 * @return The rotated value.
 */
static inline xxh3_u32_t rotl32 (xxh3_u32_t value, xxh3_u32_t distance)
{
    /* Masking keeps both shift distances below 32 (CERT INT34-C). */
    return (value << (distance & 31U)) | (value >> ((32U - distance) & 31U));
}

/**
 * @brief Rotate a 64-bit value left.
 *
 * @param[in] value    Value.
 * @param[in] distance Rotation distance; reduced modulo 64.
 *
 * @return The rotated value.
 */
static inline xxh3_u64_t rotl64 (xxh3_u64_t value, xxh3_u32_t distance)
{
    /* Masking keeps both shift distances below 64 (CERT INT34-C). */
    return (value << (distance & 63U)) | (value >> ((64U - distance) & 63U));
}

/**
 * @brief Multiply two 64-bit values into a 128-bit product.
 *
 * @details Uses the optional 128-bit bit-precise integer when the
 * implementation provides it, otherwise 32-bit limbs. Both paths give the
 * same result; XXH3_FORCE_LIMB_MULTIPLICATION selects the second one for
 * testing.
 *
 * @param[in] lhs Left operand.
 * @param[in] rhs Right operand.
 *
 * @return The exact product.
 */
static inline xxh3_hash128_t mult64to128 (xxh3_u64_t lhs, xxh3_u64_t rhs)
{
    xxh3_hash128_t product = { 0U, 0U };

#if (BITINT_MAXWIDTH >= 128) && !defined(XXH3_FORCE_LIMB_MULTIPLICATION)
    /* Widening both operands makes the product exact. */
    unsigned _BitInt(128) const wide =
        (unsigned _BitInt(128))lhs * (unsigned _BitInt(128))rhs;

    /* Each narrowing cast selects one 64-bit half of the product. */
    product.low  = (xxh3_u64_t)wide;
    product.high = (xxh3_u64_t)(wide >> 64U);
#else
    xxh3_u64_t const mask32 = 0xFFFFFFFFU;
    xxh3_u64_t const lhs_lo = lhs & mask32;
    xxh3_u64_t const lhs_hi = lhs >> 32U;
    xxh3_u64_t const rhs_lo = rhs & mask32;
    xxh3_u64_t const rhs_hi = rhs >> 32U;
    xxh3_u64_t const lo_lo  = lhs_lo * rhs_lo;
    xxh3_u64_t const hi_lo  = (lhs_hi * rhs_lo) + (lo_lo >> 32U);
    xxh3_u64_t const lo_hi  = (lhs_lo * rhs_hi) + (hi_lo & mask32);

    product.low  = (lo_hi << 32U) | (lo_lo & mask32);
    product.high = ((lhs_hi * rhs_hi) + (hi_lo >> 32U)) + (lo_hi >> 32U);
#endif

    return product;
}

/**
 * @brief Multiply two 64-bit values and fold the product to 64 bits.
 *
 * @param[in] lhs Left operand.
 * @param[in] rhs Right operand.
 *
 * @return The exclusive-or of the two halves of the 128-bit product.
 */
static inline xxh3_u64_t mul128_fold64 (xxh3_u64_t lhs, xxh3_u64_t rhs)
{
    xxh3_hash128_t const product = mult64to128(lhs, rhs);

    return product.low ^ product.high;
}

/**
 * @brief Final mix of XXH64, used by XXH3 for inputs of 0 to 3 octets.
 *
 * @param[in] hash Value to mix.
 *
 * @return The mixed value.
 */
static inline xxh3_u64_t avalanche_xxh64 (xxh3_u64_t hash)
{
    xxh3_u64_t mixed = hash;

    mixed = (mixed ^ (mixed >> 33U)) * g_prime64_2;
    mixed = (mixed ^ (mixed >> 29U)) * g_prime64_3;

    return mixed ^ (mixed >> 32U);
}

/**
 * @brief XXH3 avalanche: the final mix of most length classes.
 *
 * @param[in] hash Value to mix.
 *
 * @return The mixed value.
 */
static inline xxh3_u64_t avalanche (xxh3_u64_t hash)
{
    xxh3_u64_t const mixed = (hash ^ (hash >> 37U)) * g_prime_mx1;

    return mixed ^ (mixed >> 32U);
}

/**
 * @brief Stronger final mix of the 4 to 8 octet class.
 *
 * @param[in] hash   Value to mix.
 * @param[in] length Input length.
 *
 * @return The mixed value.
 */
static inline xxh3_u64_t rrmxmx (xxh3_u64_t hash, size_t length)
{
    xxh3_u64_t mixed = hash;

    mixed ^= rotl64(mixed, 49U) ^ rotl64(mixed, 24U);
    mixed *= g_prime_mx2;

    /* The cast widens or keeps the length; it never truncates. */
    mixed ^= (mixed >> 35U) + (xxh3_u64_t)length;
    mixed *= g_prime_mx2;

    return mixed ^ (mixed >> 28U);
}

/**
 * @brief Exclusive-or of two consecutive 64-bit secret words.
 *
 * @param[in] p_secret First of sixteen secret octets.
 *
 * @return The combined secret value.
 */
static inline xxh3_u64_t secret_xor64 (xxh3_byte_t const * p_secret)
{
    return xxh3_core_read_le64(&p_secret[0U])
           ^ xxh3_core_read_le64(&p_secret[8U]);
}

/**
 * @brief Exclusive-or of two consecutive 32-bit secret words.
 *
 * @param[in] p_secret First of eight secret octets.
 *
 * @return The combined secret value, widened to 64 bits.
 */
static inline xxh3_u64_t secret_xor32 (xxh3_byte_t const * p_secret)
{
    /* The cast widens a 32-bit value without loss. */
    return (xxh3_u64_t)(xxh3_core_read_le32(&p_secret[0U])
                        ^ xxh3_core_read_le32(&p_secret[4U]));
}

/**
 * @brief Pack an input of 1 to 3 octets and its length into 32 bits.
 *
 * @param[in] p_data Input octets.
 * @param[in] length Input length, from 1 to 3.
 *
 * @return The packed value.
 */
static inline xxh3_u32_t pack_tiny (xxh3_byte_t const * p_data, size_t length)
{
    /* Octet casts keep eight bits; the length cast keeps its value (<4). */
    xxh3_u32_t const first  = (xxh3_u32_t)(xxh3_octet_t)p_data[0U];
    xxh3_u32_t const middle = (xxh3_u32_t)(xxh3_octet_t)p_data[length / 2U];
    xxh3_u32_t const last   = (xxh3_u32_t)(xxh3_octet_t)p_data[length - 1U];
    xxh3_u32_t const size   = (xxh3_u32_t)length;

    return ((last | (size << 8U)) | (first << 16U)) | (middle << 24U);
}

/**
 * @brief Seed transformation of the 4 to 8 octet class.
 *
 * @param[in] seed Seed value.
 *
 * @return The seed with its byte-swapped low half added to the high half.
 */
static inline xxh3_u64_t short_seed (xxh3_u64_t seed)
{
    /* The narrowing cast selects the low 32 bits; widening is lossless. */
    return seed ^ (((xxh3_u64_t)swap32((xxh3_u32_t)seed)) << 32U);
}

/**
 * @brief XXH3-64 of an input of 0 to 16 octets.
 *
 * @param[in] p_data   Input; may be NULL only when @p length is 0.
 * @param[in] length   Input length, at most 16.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t hash_short64 (xxh3_byte_t const * p_data,
                                size_t              length,
                                xxh3_byte_t const * p_secret,
                                xxh3_u64_t          seed)
{
    xxh3_u64_t hash = 0U;

    if (0U == length)
    {
        hash = avalanche_xxh64(seed ^ secret_xor64(&p_secret[56U]));
    }
    else if (length <= XXH3_TINY_MAX)
    {
        /* The cast widens a 32-bit value without loss. */
        xxh3_u64_t const packed = (xxh3_u64_t)pack_tiny(p_data, length);

        hash = avalanche_xxh64(packed ^ (secret_xor32(p_secret) + seed));
    }
    else if (length <= XXH3_SMALL_MAX)
    {
        hash = len_4to8_64(p_data, length, p_secret, seed);
    }
    else
    {
        hash = len_9to16_64(p_data, length, p_secret, seed);
    }

    return hash;
}

/**
 * @brief XXH3-64 of an input of 4 to 8 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 4 to 8.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t len_4to8_64 (xxh3_byte_t const * p_data,
                               size_t              length,
                               xxh3_byte_t const * p_secret,
                               xxh3_u64_t          seed)
{
    /* Both casts widen a 32-bit value without loss. */
    xxh3_u64_t const first = (xxh3_u64_t)xxh3_core_read_le32(&p_data[0U]);
    xxh3_u64_t const last =
        (xxh3_u64_t)xxh3_core_read_le32(&p_data[length - 4U]);
    xxh3_u64_t const keyed = (last | (first << 32U))
                             ^ (secret_xor64(&p_secret[8U]) - short_seed(seed));

    return rrmxmx(keyed, length);
}

/**
 * @brief XXH3-64 of an input of 9 to 16 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 9 to 16.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t len_9to16_64 (xxh3_byte_t const * p_data,
                                size_t              length,
                                xxh3_byte_t const * p_secret,
                                xxh3_u64_t          seed)
{
    xxh3_u64_t const first = xxh3_core_read_le64(&p_data[0U])
                             ^ (secret_xor64(&p_secret[24U]) + seed);
    xxh3_u64_t const last = xxh3_core_read_le64(&p_data[length - 8U])
                            ^ (secret_xor64(&p_secret[40U]) - seed);

    /* The cast widens or keeps the length; it never truncates. */
    return avalanche((((xxh3_u64_t)length + swap64(first)) + last)
                     + mul128_fold64(first, last));
}

/**
 * @brief XXH3-128 of an input of 0 to 16 octets.
 *
 * @param[in] p_data   Input; may be NULL only when @p length is 0.
 * @param[in] length   Input length, at most 16.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t hash_short128 (xxh3_byte_t const * p_data,
                                     size_t              length,
                                     xxh3_byte_t const * p_secret,
                                     xxh3_u64_t          seed)
{
    xxh3_hash128_t hash = { 0U, 0U };

    if (0U == length)
    {
        hash.low  = avalanche_xxh64(seed ^ secret_xor64(&p_secret[64U]));
        hash.high = avalanche_xxh64(seed ^ secret_xor64(&p_secret[80U]));
    }
    else if (length <= XXH3_TINY_MAX)
    {
        hash = len_1to3_128(p_data, length, p_secret, seed);
    }
    else if (length <= XXH3_SMALL_MAX)
    {
        hash = len_4to8_128(p_data, length, p_secret, seed);
    }
    else
    {
        hash = len_9to16_128(p_data, length, p_secret, seed);
    }

    return hash;
}

/**
 * @brief XXH3-128 of an input of 1 to 3 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 1 to 3.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t len_1to3_128 (xxh3_byte_t const * p_data,
                                    size_t              length,
                                    xxh3_byte_t const * p_secret,
                                    xxh3_u64_t          seed)
{
    xxh3_u32_t const packed   = pack_tiny(p_data, length);
    xxh3_u32_t const reversed = rotl32(swap32(packed), 13U);
    xxh3_u64_t const low_key  = secret_xor32(&p_secret[0U]) + seed;
    xxh3_u64_t const high_key = secret_xor32(&p_secret[8U]) - seed;
    xxh3_hash128_t   hash     = { 0U, 0U };

    /* Both casts widen a 32-bit value without loss. */
    hash.low  = avalanche_xxh64((xxh3_u64_t)packed ^ low_key);
    hash.high = avalanche_xxh64((xxh3_u64_t)reversed ^ high_key);

    return hash;
}

/**
 * @brief XXH3-128 of an input of 4 to 8 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 4 to 8.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t len_4to8_128 (xxh3_byte_t const * p_data,
                                    size_t              length,
                                    xxh3_byte_t const * p_secret,
                                    xxh3_u64_t          seed)
{
    /* Both casts widen a 32-bit value without loss; the length is < 9. */
    xxh3_u64_t const first = (xxh3_u64_t)xxh3_core_read_le32(&p_data[0U]);
    xxh3_u64_t const last =
        (xxh3_u64_t)xxh3_core_read_le32(&p_data[length - 4U]);
    xxh3_u64_t const keyed =
        (first | (last << 32U))
        ^ (secret_xor64(&p_secret[16U]) + short_seed(seed));
    xxh3_hash128_t product =
        mult64to128(keyed, g_prime64_1 + ((xxh3_u64_t)length << 2U));

    product.high += product.low << 1U;
    product.low ^= product.high >> 3U;
    product.low = (product.low ^ (product.low >> 35U)) * g_prime_mx2;
    product.low ^= product.low >> 28U;
    product.high = avalanche(product.high);

    return product;
}

/**
 * @brief XXH3-128 of an input of 9 to 16 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 9 to 16.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t len_9to16_128 (xxh3_byte_t const * p_data,
                                     size_t              length,
                                     xxh3_byte_t const * p_secret,
                                     xxh3_u64_t          seed)
{
    xxh3_u64_t const first = xxh3_core_read_le64(&p_data[0U]);
    xxh3_u64_t const last  = xxh3_core_read_le64(&p_data[length - 8U]);
    xxh3_u64_t const mixed_first =
        (first ^ last) ^ (secret_xor64(&p_secret[32U]) - seed);
    xxh3_u64_t const mixed_last = last ^ (secret_xor64(&p_secret[48U]) + seed);
    xxh3_hash128_t   product    = mult64to128(mixed_first, g_prime64_1);

    /* The cast widens or keeps the length; it never truncates. */
    product.low += ((xxh3_u64_t)length - 1U) << 54U;

    /* The cast selects the low 32 bits; widening back is lossless. */
    product.high +=
        mixed_last + ((xxh3_u64_t)(xxh3_u32_t)mixed_last * (g_prime32_2 - 1U));
    product.low ^= swap64(product.high);

    xxh3_hash128_t hash = mult64to128(product.low, g_prime64_2);

    hash.high += product.high * g_prime64_2;
    hash.low  = avalanche(hash.low);
    hash.high = avalanche(hash.high);

    return hash;
}

/**
 * @brief Mix sixteen input octets with sixteen secret octets.
 *
 * @param[in] p_data   Sixteen input octets.
 * @param[in] p_secret Sixteen secret octets.
 * @param[in] seed     Seed value.
 *
 * @return The folded product of the keyed halves.
 */
static inline xxh3_u64_t mix16 (xxh3_byte_t const * p_data,
                                xxh3_byte_t const * p_secret,
                                xxh3_u64_t          seed)
{
    xxh3_u64_t const low = xxh3_core_read_le64(&p_data[0U])
                           ^ (xxh3_core_read_le64(&p_secret[0U]) + seed);
    xxh3_u64_t const high = xxh3_core_read_le64(&p_data[8U])
                            ^ (xxh3_core_read_le64(&p_secret[8U]) - seed);

    return mul128_fold64(low, high);
}

/**
 * @brief Mix two blocks of sixteen octets into a 128-bit accumulator.
 *
 * @param[in,out] p_acc    Accumulator.
 * @param[in]     p_front  First block.
 * @param[in]     p_back   Second block.
 * @param[in]     p_secret Thirty-two secret octets.
 * @param[in]     seed     Seed value.
 */
static inline void mix32 (xxh3_hash128_t *    p_acc,
                          xxh3_byte_t const * p_front,
                          xxh3_byte_t const * p_back,
                          xxh3_byte_t const * p_secret,
                          xxh3_u64_t          seed)
{
    p_acc->low += mix16(p_front, &p_secret[0U], seed);
    p_acc->low ^=
        xxh3_core_read_le64(&p_back[0U]) + xxh3_core_read_le64(&p_back[8U]);
    p_acc->high += mix16(p_back, &p_secret[16U], seed);
    p_acc->high ^=
        xxh3_core_read_le64(&p_front[0U]) + xxh3_core_read_le64(&p_front[8U]);
}

/**
 * @brief XXH3-64 of an input of 17 to 128 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 17 to 128.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t len_17to128_64 (xxh3_byte_t const * p_data,
                                  size_t              length,
                                  xxh3_byte_t const * p_secret,
                                  xxh3_u64_t          seed)
{
    size_t const pair_count = ((length - 1U) / XXH3_MIX32_SIZE) + 1U;

    /* The cast widens or keeps the length; it never truncates. */
    xxh3_u64_t acc = (xxh3_u64_t)length * g_prime64_1;

    /* Pairs are mixed from the innermost one outwards, as specified. */
    for (size_t step = 0U; step < pair_count; step++)
    {
        size_t const pair   = (pair_count - 1U) - step;
        size_t const front  = pair * XXH3_MIX16_SIZE;
        size_t const back   = length - ((pair + 1U) * XXH3_MIX16_SIZE);
        size_t const secret = pair * XXH3_MIX32_SIZE;

        acc += mix16(&p_data[front], &p_secret[secret], seed);
        acc += mix16(&p_data[back], &p_secret[secret + XXH3_MIX16_SIZE], seed);
    }

    return avalanche(acc);
}

/**
 * @brief XXH3-64 of an input of 129 to 240 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 129 to 240.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t len_129to240_64 (xxh3_byte_t const * p_data,
                                   size_t              length,
                                   xxh3_byte_t const * p_secret,
                                   xxh3_u64_t          seed)
{
    size_t const round_count = length / XXH3_MIX16_SIZE;
    size_t const last_secret = XXH3_MIN_SECRET_SIZE - XXH3_MIDSIZE_LASTOFFSET;

    /* The cast widens or keeps the length; it never truncates. */
    xxh3_u64_t acc = (xxh3_u64_t)length * g_prime64_1;

    for (size_t step = 0U; step < XXH3_MIDSIZE_ROUNDS; step++)
    {
        size_t const offset = step * XXH3_MIX16_SIZE;

        acc += mix16(&p_data[offset], &p_secret[offset], seed);
    }

    acc = avalanche(acc);

    for (size_t step = XXH3_MIDSIZE_ROUNDS; step < round_count; step++)
    {
        size_t const offset = step * XXH3_MIX16_SIZE;
        size_t const secret = ((step - XXH3_MIDSIZE_ROUNDS) * XXH3_MIX16_SIZE)
                              + XXH3_MIDSIZE_STARTOFFSET;

        acc += mix16(&p_data[offset], &p_secret[secret], seed);
    }

    acc +=
        mix16(&p_data[length - XXH3_MIX16_SIZE], &p_secret[last_secret], seed);

    return avalanche(acc);
}

/**
 * @brief XXH3-128 of an input of 17 to 128 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 17 to 128.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t len_17to128_128 (xxh3_byte_t const * p_data,
                                       size_t              length,
                                       xxh3_byte_t const * p_secret,
                                       xxh3_u64_t          seed)
{
    size_t const   pair_count = ((length - 1U) / XXH3_MIX32_SIZE) + 1U;
    xxh3_hash128_t acc        = { 0U, 0U };

    /* The cast widens or keeps the length; it never truncates. */
    acc.low = (xxh3_u64_t)length * g_prime64_1;

    /* The order matters here: additions and exclusive-ors alternate. */
    for (size_t step = 0U; step < pair_count; step++)
    {
        size_t const pair  = (pair_count - 1U) - step;
        size_t const front = pair * XXH3_MIX16_SIZE;
        size_t const back  = length - ((pair + 1U) * XXH3_MIX16_SIZE);

        mix32(&acc,
              &p_data[front],
              &p_data[back],
              &p_secret[pair * XXH3_MIX32_SIZE],
              seed);
    }

    return finish_medium128(acc, length, seed);
}

/**
 * @brief XXH3-128 of an input of 129 to 240 octets.
 *
 * @param[in] p_data   Input octets.
 * @param[in] length   Input length, from 129 to 240.
 * @param[in] p_secret Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] seed     Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t len_129to240_128 (xxh3_byte_t const * p_data,
                                        size_t              length,
                                        xxh3_byte_t const * p_secret,
                                        xxh3_u64_t          seed)
{
    size_t const round_count = length / XXH3_MIX32_SIZE;
    size_t const last_secret =
        (XXH3_MIN_SECRET_SIZE - XXH3_MIDSIZE_LASTOFFSET) - XXH3_MIX16_SIZE;
    xxh3_hash128_t acc = { 0U, 0U };

    /* The cast widens or keeps the length; it never truncates. */
    acc.low = (xxh3_u64_t)length * g_prime64_1;

    for (size_t step = 0U; step < XXH3_MIDSIZE_ROUNDS128; step++)
    {
        size_t const offset = step * XXH3_MIX32_SIZE;

        mix32(&acc,
              &p_data[offset],
              &p_data[offset + XXH3_MIX16_SIZE],
              &p_secret[offset],
              seed);
    }

    acc.low  = avalanche(acc.low);
    acc.high = avalanche(acc.high);

    for (size_t step = XXH3_MIDSIZE_ROUNDS128; step < round_count; step++)
    {
        size_t const offset = step * XXH3_MIX32_SIZE;
        size_t const secret =
            ((step - XXH3_MIDSIZE_ROUNDS128) * XXH3_MIX32_SIZE)
            + XXH3_MIDSIZE_STARTOFFSET;

        mix32(&acc,
              &p_data[offset],
              &p_data[offset + XXH3_MIX16_SIZE],
              &p_secret[secret],
              seed);
    }

    mix32(&acc,
          &p_data[length - XXH3_MIX16_SIZE],
          &p_data[length - XXH3_MIX32_SIZE],
          &p_secret[last_secret],
          0U - seed);

    return finish_medium128(acc, length, seed);
}

/**
 * @brief Final step of the 128-bit hash of 17 to 240 octets.
 *
 * @param[in] acc    Accumulator after all mix32 steps.
 * @param[in] length Input length.
 * @param[in] seed   Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t finish_medium128 (xxh3_hash128_t acc,
                                        size_t         length,
                                        xxh3_u64_t     seed)
{
    xxh3_hash128_t hash = { 0U, 0U };

    /* The cast widens or keeps the length; it never truncates. */
    xxh3_u64_t const high = ((acc.low * g_prime64_1) + (acc.high * g_prime64_4))
                            + (((xxh3_u64_t)length - seed) * g_prime64_2);

    hash.low  = avalanche(acc.low + acc.high);
    hash.high = 0U - avalanche(high);

    return hash;
}

/**
 * @brief Run the stripe loop of a long input.
 *
 * @param[out] p_acc       #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in]  p_data      Input octets.
 * @param[in]  length      Input length, more than #XXH3_SHORT_INPUT_MAX.
 * @param[in]  p_secret    Secret of @p secret_size octets.
 * @param[in]  secret_size At least #XXH3_MIN_SECRET_SIZE.
 */
static void hash_long_acc (xxh3_u64_t *        p_acc,
                           xxh3_byte_t const * p_data,
                           size_t              length,
                           xxh3_byte_t const * p_secret,
                           size_t              secret_size)
{
    /* Every stripe but the last is regular; the last one may overlap. */
    size_t const stripe_count = (length - 1U) / XXH3_STRIPE_SIZE;
    size_t       stripe_index = 0U;

    xxh3_core_init_acc(p_acc);
    xxh3_dispatch_accumulate(xxh3_backend_active(),
                             p_acc,
                             &stripe_index,
                             p_data,
                             stripe_count,
                             p_secret,
                             secret_size,
                             &p_data[length - XXH3_STRIPE_SIZE]);
}

/**
 * @brief Merge the eight accumulators into 64 bits.
 *
 * @param[in] p_acc    #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in] p_secret Sixty-four secret octets.
 * @param[in] start    Initial value of the result.
 *
 * @return The merged value.
 */
static xxh3_u64_t merge_acc (xxh3_u64_t const *  p_acc,
                             xxh3_byte_t const * p_secret,
                             xxh3_u64_t          start)
{
    xxh3_u64_t result = start;

    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane += 2U)
    {
        size_t const offset = lane * XXH3_LANE_SIZE;

        result += mul128_fold64(
            p_acc[lane] ^ xxh3_core_read_le64(&p_secret[offset]),
            p_acc[lane + 1U]
                ^ xxh3_core_read_le64(&p_secret[offset + XXH3_LANE_SIZE]));
    }

    return avalanche(result);
}

/*** end of file ***/

