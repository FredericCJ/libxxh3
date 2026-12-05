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
 * @brief AArch64 Advanced SIMD (NEON) kernel of the long-input algorithm
 *        (private).
 *
 * @details Four 128-bit vectors hold the eight accumulators and stay in
 * registers for the whole call. Each lane computes, modulo 2^64,
 * acc += swap(data) + low32(data ^ key) * high32(data ^ key), the product
 * being a widening vmull_u32.
 *
 * Octets are moved with byte loads and stores, which need no alignment.
 * The accumulators are read and written through character pointers, which
 * may access any object (MISRA C:2025 Rule 11.3 exception).
 *
 * Deviation DEV-02: this file uses compiler intrinsics; it is compiled
 * with -march=armv8-a+simd only.
 */

#include "neon_xxh3.h"

#include <arm_neon.h>
#include <limits.h>
#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__)
#if (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#error "The NEON kernel requires a little-endian target."
#endif
#else
#error "The NEON kernel requires a compiler that reports byte order."
#endif

/** Octets in one vector. */
#define NEON_VECTOR_SIZE (16U)

#if CHAR_BIT != 8
#error "the SIMD kernels need 8-bit bytes"
#endif

static_assert(8U == sizeof(xxh3_u64_t), "a 64-bit lane has no padding");
static_assert(NEON_VECTOR_SIZE == sizeof(uint64x2_t), "vector size");
static_assert(0U == (XXH3_DEFAULT_SECRET_SIZE % NEON_VECTOR_SIZE),
              "the secret is a whole number of vectors");

static uint64x2_t neon_load_vector (xxh3_byte_t const * p_source);
static void neon_store_vector (xxh3_byte_t * p_destination, uint64x2_t value);
static uint64x2_t neon_load_acc (xxh3_u64_t const * p_acc);
static void       neon_store_acc (xxh3_u64_t * p_acc, uint64x2_t value);
static uint64x2_t neon_accumulate_vector (uint64x2_t          acc,
                                          xxh3_byte_t const * p_data,
                                          xxh3_byte_t const * p_secret);
static uint64x2_t neon_scramble_vector (uint64x2_t          acc,
                                        xxh3_byte_t const * p_secret);

void neon_xxh3_accumulate (xxh3_u64_t *        p_acc,
                           size_t *            p_stripe_index,
                           xxh3_byte_t const * p_data,
                           size_t              stripe_count,
                           xxh3_byte_t const * p_secret,
                           size_t              secret_size,
                           xxh3_byte_t const * p_last_stripe)
{
    size_t const block_stripes   = xxh3_core_stripes_per_block(secret_size);
    size_t const scramble_offset = secret_size - XXH3_STRIPE_SIZE;
    size_t       position        = *p_stripe_index;
    size_t       stripe          = 0U;
    uint64x2_t   acc0            = neon_load_acc(&p_acc[0U]);
    uint64x2_t   acc1            = neon_load_acc(&p_acc[2U]);
    uint64x2_t   acc2            = neon_load_acc(&p_acc[4U]);
    uint64x2_t   acc3            = neon_load_acc(&p_acc[6U]);

    /* Each batch ends at the end of the input or of the current block. */
    while (stripe < stripe_count)
    {
        size_t const remaining = stripe_count - stripe;
        size_t const room      = block_stripes - position;
        size_t const batch     = (remaining < room) ? remaining : room;

        for (size_t step = 0U; step < batch; step++)
        {
            xxh3_byte_t const * p_in =
                &p_data[(stripe + step) * XXH3_STRIPE_SIZE];
            xxh3_byte_t const * p_key =
                &p_secret[(position + step) * XXH3_SECRET_CONSUME_RATE];

            acc0 = neon_accumulate_vector(acc0, &p_in[0U], &p_key[0U]);
            acc1 = neon_accumulate_vector(acc1, &p_in[16U], &p_key[16U]);
            acc2 = neon_accumulate_vector(acc2, &p_in[32U], &p_key[32U]);
            acc3 = neon_accumulate_vector(acc3, &p_in[48U], &p_key[48U]);
        }

        stripe += batch;
        position += batch;

        if (block_stripes == position)
        {
            xxh3_byte_t const * p_key = &p_secret[scramble_offset];

            acc0     = neon_scramble_vector(acc0, &p_key[0U]);
            acc1     = neon_scramble_vector(acc1, &p_key[16U]);
            acc2     = neon_scramble_vector(acc2, &p_key[32U]);
            acc3     = neon_scramble_vector(acc3, &p_key[48U]);
            position = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        xxh3_byte_t const * p_key =
            &p_secret[scramble_offset - XXH3_SECRET_LASTACC_START];

        acc0 = neon_accumulate_vector(acc0, &p_last_stripe[0U], &p_key[0U]);
        acc1 = neon_accumulate_vector(acc1, &p_last_stripe[16U], &p_key[16U]);
        acc2 = neon_accumulate_vector(acc2, &p_last_stripe[32U], &p_key[32U]);
        acc3 = neon_accumulate_vector(acc3, &p_last_stripe[48U], &p_key[48U]);
    }

    neon_store_acc(&p_acc[0U], acc0);
    neon_store_acc(&p_acc[2U], acc1);
    neon_store_acc(&p_acc[4U], acc2);
    neon_store_acc(&p_acc[6U], acc3);
    *p_stripe_index = position;
}

void neon_xxh3_derive_secret (xxh3_u64_t          seed,
                              xxh3_byte_t const * p_base,
                              xxh3_byte_t *       p_secret)
{
    /* Even 64-bit words get the seed added, odd ones subtracted. */
    uint64x2_t const seed_vector =
        vcombine_u64(vcreate_u64(seed), vcreate_u64(0U - seed));

    for (size_t offset = 0U; offset < XXH3_DEFAULT_SECRET_SIZE;
         offset += NEON_VECTOR_SIZE)
    {
        neon_store_vector(
            &p_secret[offset],
            vaddq_u64(neon_load_vector(&p_base[offset]), seed_vector));
    }
}

/**
 * @brief Load sixteen octets into a vector, without alignment needs.
 *
 * @param[in] p_source Sixteen octets.
 *
 * @return The vector, as two little-endian 64-bit lanes.
 */
static uint64x2_t neon_load_vector (xxh3_byte_t const * p_source)
{
    return vreinterpretq_u64_u8(vld1q_u8(p_source));
}

/**
 * @brief Store a vector into sixteen octets, without alignment needs.
 *
 * @param[out] p_destination Sixteen octets.
 * @param[in]  value         Vector to store.
 */
static void neon_store_vector (xxh3_byte_t * p_destination, uint64x2_t value)
{
    vst1q_u8(p_destination, vreinterpretq_u8_u64(value));
}

/**
 * @brief Load two accumulators.
 *
 * @param[in] p_acc Two accumulators.
 *
 * @return The vector.
 */
static uint64x2_t neon_load_acc (xxh3_u64_t const * p_acc)
{
    /* Reading an object as octets is allowed by C23 6.5 (aliasing). */
    return neon_load_vector((xxh3_byte_t const *)p_acc);
}

/**
 * @brief Store two accumulators.
 *
 * @param[out] p_acc Two accumulators.
 * @param[in]  value Vector to store.
 */
static void neon_store_acc (xxh3_u64_t * p_acc, uint64x2_t value)
{
    /* Writing an object as octets is allowed by C23 6.5 (aliasing). */
    neon_store_vector((xxh3_byte_t *)p_acc, value);
}

/**
 * @brief Accumulate two lanes of one stripe.
 *
 * @param[in] acc      Two accumulators.
 * @param[in] p_data   Sixteen input octets.
 * @param[in] p_secret Sixteen secret octets.
 *
 * @return The updated accumulators.
 */
static uint64x2_t neon_accumulate_vector (uint64x2_t          acc,
                                          xxh3_byte_t const * p_data,
                                          xxh3_byte_t const * p_secret)
{
    uint64x2_t const data  = neon_load_vector(p_data);
    uint64x2_t const keyed = veorq_u64(data, neon_load_vector(p_secret));
    uint64x2_t const product =
        vmull_u32(vmovn_u64(keyed), vshrn_n_u64(keyed, 32));

    /* Swapping the two 64-bit words gives each lane its neighbour. */
    uint64x2_t const swapped = vextq_u64(data, data, 1);

    return vaddq_u64(vaddq_u64(acc, swapped), product);
}

/**
 * @brief Scramble two accumulators at the end of a block.
 *
 * @param[in] acc      Two accumulators.
 * @param[in] p_secret Sixteen secret octets.
 *
 * @return The scrambled accumulators.
 */
static uint64x2_t neon_scramble_vector (uint64x2_t          acc,
                                        xxh3_byte_t const * p_secret)
{
    uint32x2_t const prime = vdup_n_u32(XXH3_PRIME32_1);
    uint64x2_t const mixed = veorq_u64(veorq_u64(acc, vshrq_n_u64(acc, 47)),
                                       neon_load_vector(p_secret));

    /* A 64 by 32-bit product from two 32 by 32-bit products. */
    uint64x2_t const low  = vmull_u32(vmovn_u64(mixed), prime);
    uint64x2_t const high = vmull_u32(vshrn_n_u64(mixed, 32), prime);

    return vaddq_u64(low, vshlq_n_u64(high, 32));
}

/*** end of file ***/

