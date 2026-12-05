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
 * @brief AVX2 kernel of the long-input algorithm (private).
 *
 * @details Two 256-bit vectors hold the eight accumulators and stay in
 * registers for the whole call. Each lane computes, modulo 2^64,
 * acc += swap(data) + low32(data ^ key) * high32(data ^ key).
 *
 * Deviation DEV-02: this file uses compiler intrinsics and copies octets
 * into vector objects with memcpy(); it is compiled with -mavx2 only.
 */

#include "avx2_xxh3.h"

#include <immintrin.h>
#include <limits.h>
#include <stddef.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__)
#if (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#error "The AVX2 kernel requires a little-endian target."
#endif
#else
#error "The AVX2 kernel requires a compiler that reports byte order."
#endif

/** Octets in one vector. */
#define AVX2_VECTOR_SIZE (32U)

#if CHAR_BIT != 8
#error "the SIMD kernels need 8-bit bytes"
#endif

static_assert(8U == sizeof(xxh3_u64_t), "a 64-bit lane has no padding");
static_assert(AVX2_VECTOR_SIZE == sizeof(__m256i), "vector size");
static_assert(0U == (XXH3_DEFAULT_SECRET_SIZE % AVX2_VECTOR_SIZE),
              "the secret is a whole number of vectors");

static __m256i avx2_load_vector (void const * p_source);
static void    avx2_store_vector (void * p_destination, __m256i value);
static __m256i avx2_accumulate_vector (__m256i             acc,
                                       xxh3_byte_t const * p_data,
                                       xxh3_byte_t const * p_secret);
static __m256i avx2_scramble_vector (__m256i acc, xxh3_byte_t const * p_secret);

void avx2_xxh3_accumulate (xxh3_u64_t *        p_acc,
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
    __m256i      acc0            = avx2_load_vector(&p_acc[0U]);
    __m256i      acc1            = avx2_load_vector(&p_acc[4U]);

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

            acc0 = avx2_accumulate_vector(acc0, &p_in[0U], &p_key[0U]);
            acc1 = avx2_accumulate_vector(acc1, &p_in[32U], &p_key[32U]);
        }

        stripe += batch;
        position += batch;

        if (block_stripes == position)
        {
            xxh3_byte_t const * p_key = &p_secret[scramble_offset];

            acc0     = avx2_scramble_vector(acc0, &p_key[0U]);
            acc1     = avx2_scramble_vector(acc1, &p_key[32U]);
            position = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        xxh3_byte_t const * p_key =
            &p_secret[scramble_offset - XXH3_SECRET_LASTACC_START];

        acc0 = avx2_accumulate_vector(acc0, &p_last_stripe[0U], &p_key[0U]);
        acc1 = avx2_accumulate_vector(acc1, &p_last_stripe[32U], &p_key[32U]);
    }

    avx2_store_vector(&p_acc[0U], acc0);
    avx2_store_vector(&p_acc[4U], acc1);
    *p_stripe_index = position;
}

void avx2_xxh3_derive_secret (xxh3_u64_t          seed,
                              xxh3_byte_t const * p_base,
                              xxh3_byte_t *       p_secret)
{
    /* Even 64-bit words get the seed added, odd ones subtracted. */
    xxh3_u64_t const seed_lanes[AVX2_VECTOR_SIZE / XXH3_LANE_SIZE] = {
        seed, 0U - seed, seed, 0U - seed
    };
    __m256i const seed_vector = avx2_load_vector(seed_lanes);

    for (size_t offset = 0U; offset < XXH3_DEFAULT_SECRET_SIZE;
         offset += AVX2_VECTOR_SIZE)
    {
        avx2_store_vector(
            &p_secret[offset],
            _mm256_add_epi64(avx2_load_vector(&p_base[offset]), seed_vector));
    }
}

/**
 * @brief Load thirty-two octets into a vector, without alignment needs.
 *
 * @param[in] p_source Thirty-two octets.
 *
 * @return The vector.
 */
static __m256i avx2_load_vector (void const * p_source)
{
    __m256i value = _mm256_setzero_si256();

    (void)memcpy(&value, p_source, sizeof(value));

    return value;
}

/**
 * @brief Store a vector into thirty-two octets, without alignment needs.
 *
 * @param[out] p_destination Thirty-two octets.
 * @param[in]  value         Vector to store.
 */
static void avx2_store_vector (void * p_destination, __m256i value)
{
    (void)memcpy(p_destination, &value, sizeof(value));
}

/**
 * @brief Accumulate four lanes of one stripe.
 *
 * @param[in] acc      Four accumulators.
 * @param[in] p_data   Thirty-two input octets.
 * @param[in] p_secret Thirty-two secret octets.
 *
 * @return The updated accumulators.
 */
static __m256i avx2_accumulate_vector (__m256i             acc,
                                       xxh3_byte_t const * p_data,
                                       xxh3_byte_t const * p_secret)
{
    __m256i const data  = avx2_load_vector(p_data);
    __m256i const keyed = _mm256_xor_si256(data, avx2_load_vector(p_secret));
    __m256i const product =
        _mm256_mul_epu32(keyed, _mm256_srli_epi64(keyed, 32));

    /* Swapping 64-bit words in each 128-bit half pairs the neighbours. */
    __m256i const swapped = _mm256_shuffle_epi32(data, _MM_SHUFFLE(1, 0, 3, 2));

    return _mm256_add_epi64(_mm256_add_epi64(acc, swapped), product);
}

/**
 * @brief Scramble four accumulators at the end of a block.
 *
 * @param[in] acc      Four accumulators.
 * @param[in] p_secret Thirty-two secret octets.
 *
 * @return The scrambled accumulators.
 */
static __m256i avx2_scramble_vector (__m256i acc, xxh3_byte_t const * p_secret)
{
    __m256i const prime = _mm256_set1_epi64x(XXH3_PRIME32_1);
    __m256i const mixed =
        _mm256_xor_si256(_mm256_xor_si256(acc, _mm256_srli_epi64(acc, 47)),
                         avx2_load_vector(p_secret));

    /* A 64 by 32-bit product from two 32 by 32-bit products. */
    __m256i const low  = _mm256_mul_epu32(mixed, prime);
    __m256i const high = _mm256_mul_epu32(_mm256_srli_epi64(mixed, 32), prime);

    return _mm256_add_epi64(low, _mm256_slli_epi64(high, 32));
}

/*** end of file ***/

