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
 * @details The core implements the parts of XXH3 that never use SIMD:
 * short and medium inputs, accumulator initialization and merging, and the
 * final avalanches. Stripe accumulation and secret derivation go through
 * xxh3_dispatch.h. The core is strictly conforming ISO C23.
 *
 * Names of constants follow the xxHash format specification v0.2.0, so
 * that each one can be found in that document.
 */

#ifndef XXH3_CORE_H
#define XXH3_CORE_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

/** Octets of secret consumed per stripe (specification name). */
#define XXH3_SECRET_CONSUME_RATE (8U)
/** Distance from the scramble secret to the last-stripe secret. */
#define XXH3_SECRET_LASTACC_START (7U)
/** Offset of the secret used to merge the accumulators. */
#define XXH3_SECRET_MERGEACCS_START (11U)
/** Size of one 64-bit lane of a stripe. */
#define XXH3_LANE_SIZE (8U)
/** Multiplier of the scramble step, PRIME32_1 of the specification. */
#define XXH3_PRIME32_1 (0x9E3779B1U)

/**
 * @brief Unsigned integer of exactly 8 bits.
 *
 * @details Converting an xxh3_byte_t to this type keeps the eight
 * low-order bits, which is one octet even when CHAR_BIT exceeds 8.
 */
typedef unsigned _BitInt(8) xxh3_octet_t;

/**
 * @brief Read a 32-bit little-endian value.
 *
 * @param[in] p_bytes First of four octets.
 *
 * @return The value; independent of the host byte order.
 */
static inline xxh3_u32_t xxh3_core_read_le32 (xxh3_byte_t const * p_bytes)
{
    /* Each cast keeps one octet, then widens it without sign extension. */
    return ((xxh3_u32_t)(xxh3_octet_t)p_bytes[0U])
           | (((xxh3_u32_t)(xxh3_octet_t)p_bytes[1U]) << 8U)
           | (((xxh3_u32_t)(xxh3_octet_t)p_bytes[2U]) << 16U)
           | (((xxh3_u32_t)(xxh3_octet_t)p_bytes[3U]) << 24U);
}

/**
 * @brief Read a 64-bit little-endian value.
 *
 * @param[in] p_bytes First of eight octets.
 *
 * @return The value; independent of the host byte order.
 */
static inline xxh3_u64_t xxh3_core_read_le64 (xxh3_byte_t const * p_bytes)
{
    /* Both casts widen a 32-bit value without loss. */
    return ((xxh3_u64_t)xxh3_core_read_le32(&p_bytes[0U]))
           | (((xxh3_u64_t)xxh3_core_read_le32(&p_bytes[4U])) << 32U);
}

/**
 * @brief Write a 64-bit value as eight little-endian octets.
 *
 * @param[out] p_bytes First of eight octets.
 * @param[in]  value   Value to write.
 */
static inline void xxh3_core_write_le64 (xxh3_byte_t * p_bytes,
                                         xxh3_u64_t    value)
{
    for (size_t index = 0U; index < XXH3_LANE_SIZE; index++)
    {
        /* The octet cast keeps the eight bits selected by the shift. */
        p_bytes[index] = (xxh3_byte_t)(xxh3_octet_t)(value >> (8U * index));
    }
}

/**
 * @brief Number of stripes between two scrambles for a secret size.
 *
 * @param[in] secret_size Secret size, at least #XXH3_MIN_SECRET_SIZE.
 *
 * @return The number of stripes in one block.
 */
static inline size_t xxh3_core_stripes_per_block (size_t secret_size)
{
    return (secret_size - XXH3_STRIPE_SIZE) / XXH3_SECRET_CONSUME_RATE;
}

/**
 * @brief View a caller's buffer as octets.
 *
 * @details Deviation DEV-04 (MISRA C:2025 Rule 11.5): the public interface
 * takes untyped buffers, and C23 6.5 lets a character type access any
 * object, so the conversion cannot cause an aliasing or alignment fault.
 *
 * @param[in] p_buffer Buffer, or NULL.
 *
 * @return The same address as a pointer to octets.
 */
static inline xxh3_byte_t const * xxh3_core_as_bytes (void const * p_buffer)
{
    /* DEV-04: character access to an object of any type is defined. */
    /* cppcheck-suppress misra-c2012-11.5 */
    return (xxh3_byte_t const *)p_buffer;
}

/**
 * @brief Validate a caller-supplied secret.
 *
 * @param[in] p_secret    Secret octets, or NULL.
 * @param[in] secret_size Number of secret octets.
 *
 * @retval XXH3_STATUS_OK               The secret can be used.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_secret is NULL.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
static inline xxh3_status_t xxh3_core_check_secret (void const * p_secret,
                                                    size_t       secret_size)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if (NULL == p_secret)
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else if (secret_size < XXH3_MIN_SECRET_SIZE)
    {
        status = XXH3_STATUS_SECRET_TOO_SHORT;
    }
    else
    {
        /* The secret is usable. */
    }

    return status;
}

/**
 * @brief Access the built-in secret.
 *
 * @return The #XXH3_DEFAULT_SECRET_SIZE octets of the default secret.
 */
xxh3_byte_t const * xxh3_core_default_secret (void);

/**
 * @brief Hash a buffer to 64 bits with a given secret and seed.
 *
 * @details Inputs of at most #XXH3_SHORT_INPUT_MAX octets use @p p_secret
 * and @p seed. Longer inputs use @p p_secret only; a seeded caller must
 * pass a derived secret instead.
 *
 * @param[in] p_data      Input; may be NULL only when @p length is 0.
 * @param[in] length      Number of input octets.
 * @param[in] p_secret    Secret of @p secret_size octets.
 * @param[in] secret_size At least #XXH3_MIN_SECRET_SIZE.
 * @param[in] seed        Seed for short inputs.
 *
 * @return The 64-bit hash.
 */
xxh3_u64_t xxh3_core_hash64 (xxh3_byte_t const * p_data,
                             size_t              length,
                             xxh3_byte_t const * p_secret,
                             size_t              secret_size,
                             xxh3_u64_t          seed);

/**
 * @brief Hash a buffer to 128 bits with a given secret and seed.
 *
 * @details Same contract as xxh3_core_hash64().
 *
 * @param[in] p_data      Input; may be NULL only when @p length is 0.
 * @param[in] length      Number of input octets.
 * @param[in] p_secret    Secret of @p secret_size octets.
 * @param[in] secret_size At least #XXH3_MIN_SECRET_SIZE.
 * @param[in] seed        Seed for short inputs.
 *
 * @return The 128-bit hash.
 */
xxh3_hash128_t xxh3_core_hash128 (xxh3_byte_t const * p_data,
                                  size_t              length,
                                  xxh3_byte_t const * p_secret,
                                  size_t              secret_size,
                                  xxh3_u64_t          seed);

/**
 * @brief Derive the secret of a seed from the built-in secret.
 *
 * @param[in]  seed     Seed value.
 * @param[out] p_secret Receives #XXH3_DEFAULT_SECRET_SIZE octets.
 */
void xxh3_core_derive_secret (xxh3_u64_t seed, xxh3_byte_t * p_secret);

/**
 * @brief Set the accumulators to their initial values.
 *
 * @param[out] p_acc #XXH3_ACCUMULATOR_COUNT accumulators.
 */
void xxh3_core_init_acc (xxh3_u64_t * p_acc);

/**
 * @brief Merge the accumulators into a 64-bit hash.
 *
 * @param[in] p_acc        #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in] p_secret     Secret of at least #XXH3_MIN_SECRET_SIZE octets.
 * @param[in] total_length Number of octets hashed, modulo 2^64.
 *
 * @return The 64-bit hash of a long input.
 */
xxh3_u64_t xxh3_core_finalize64 (xxh3_u64_t const *  p_acc,
                                 xxh3_byte_t const * p_secret,
                                 xxh3_u64_t          total_length);

/**
 * @brief Merge the accumulators into a 128-bit hash.
 *
 * @param[in] p_acc        #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in] p_secret     Secret of @p secret_size octets.
 * @param[in] secret_size  At least #XXH3_MIN_SECRET_SIZE.
 * @param[in] total_length Number of octets hashed, modulo 2^64.
 *
 * @return The 128-bit hash of a long input.
 */
xxh3_hash128_t xxh3_core_finalize128 (xxh3_u64_t const *  p_acc,
                                      xxh3_byte_t const * p_secret,
                                      size_t              secret_size,
                                      xxh3_u64_t          total_length);

#endif /* XXH3_CORE_H */

/*** end of file ***/

