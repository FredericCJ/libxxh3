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
 * @brief AVX-512F kernel of the long-input algorithm (private).
 *
 * @details One 512-bit vector holds the eight accumulators and stays in a
 * register for the whole call. Each lane computes, modulo 2^64,
 * acc += swap(data) + low32(data ^ key) * high32(data ^ key).
 *
 * Deviation DEV-02: this file uses compiler intrinsics and copies octets
 * into vector objects with memcpy(); it is compiled with -mavx512f only.
 */

#include "avx512_xxh3.h"

#include <immintrin.h>
#include <limits.h>
#include <stddef.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__)
#if (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#error "The AVX-512 kernel requires a little-endian target."
#endif
#else
#error "The AVX-512 kernel requires a compiler that reports byte order."
#endif

/** Octets in one vector: exactly one stripe. */
#define AVX512_VECTOR_SIZE (64U)

#if CHAR_BIT != 8
#error "the SIMD kernels need 8-bit bytes"
#endif

static_assert(8U == sizeof(xxh3_u64_t), "a 64-bit lane has no padding");
static_assert(AVX512_VECTOR_SIZE == sizeof(__m512i), "vector size");
static_assert(0U == (XXH3_DEFAULT_SECRET_SIZE % AVX512_VECTOR_SIZE),
              "the secret is a whole number of vectors");

static __m512i avx512_load_vector (void const * p_source);
static void    avx512_store_vector (void * p_destination, __m512i value);
static __m512i avx512_accumulate_vector (__m512i             acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret);
static __m512i avx512_scramble_vector (__m512i             acc,
                                       xxh3_byte_t const * p_secret);

void avx512_xxh3_accumulate (xxh3_u64_t *        p_acc,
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
    __m512i      acc             = avx512_load_vector(&p_acc[0U]);

    /* Each batch ends at the end of the input or of the current block. */
    while (stripe < stripe_count)
    {
        size_t const remaining = stripe_count - stripe;
        size_t const room      = block_stripes - position;
        size_t const batch     = (remaining < room) ? remaining : room;

        for (size_t step = 0U; step < batch; step++)
        {
            acc = avx512_accumulate_vector(
                acc,
                &p_data[(stripe + step) * XXH3_STRIPE_SIZE],
                &p_secret[(position + step) * XXH3_SECRET_CONSUME_RATE]);
        }

        stripe += batch;
        position += batch;

        if (block_stripes == position)
        {
            acc      = avx512_scramble_vector(acc, &p_secret[scramble_offset]);
            position = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        acc = avx512_accumulate_vector(
            acc,
            p_last_stripe,
            &p_secret[scramble_offset - XXH3_SECRET_LASTACC_START]);
    }

    avx512_store_vector(&p_acc[0U], acc);
    *p_stripe_index = position;
}

void avx512_xxh3_derive_secret (xxh3_u64_t          seed,
                                xxh3_byte_t const * p_base,
                                xxh3_byte_t *       p_secret)
{
    /* Even 64-bit words get the seed added, odd ones subtracted. */
    xxh3_u64_t const seed_lanes[AVX512_VECTOR_SIZE / XXH3_LANE_SIZE] = {
        seed, 0U - seed, seed, 0U - seed, seed, 0U - seed, seed, 0U - seed
    };
    __m512i const seed_vector = avx512_load_vector(seed_lanes);

    for (size_t offset = 0U; offset < XXH3_DEFAULT_SECRET_SIZE;
         offset += AVX512_VECTOR_SIZE)
    {
        avx512_store_vector(
            &p_secret[offset],
            _mm512_add_epi64(avx512_load_vector(&p_base[offset]), seed_vector));
    }
}

/**
 * @brief Load sixty-four octets into a vector, without alignment needs.
 *
 * @param[in] p_source Sixty-four octets.
 *
 * @return The vector.
 */
static __m512i avx512_load_vector (void const * p_source)
{
    __m512i value = _mm512_setzero_si512();

    (void)memcpy(&value, p_source, sizeof(value));

    return value;
}

/**
 * @brief Store a vector into sixty-four octets, without alignment needs.
 *
 * @param[out] p_destination Sixty-four octets.
 * @param[in]  value         Vector to store.
 */
static void avx512_store_vector (void * p_destination, __m512i value)
{
    (void)memcpy(p_destination, &value, sizeof(value));
}

/**
 * @brief Accumulate all eight lanes of one stripe.
 *
 * @param[in] acc      Eight accumulators.
 * @param[in] p_data   Sixty-four input octets.
 * @param[in] p_secret Sixty-four secret octets.
 *
 * @return The updated accumulators.
 */
static __m512i avx512_accumulate_vector (__m512i             acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret)
{
    __m512i const data  = avx512_load_vector(p_data);
    __m512i const keyed = _mm512_xor_si512(data, avx512_load_vector(p_secret));
    __m512i const product =
        _mm512_mul_epu32(keyed, _mm512_srli_epi64(keyed, 32));

    /* Swapping 64-bit words in each 128-bit lane pairs the neighbours. */
    __m512i const swapped = _mm512_shuffle_epi32(data, _MM_PERM_BADC);

    return _mm512_add_epi64(_mm512_add_epi64(acc, swapped), product);
}

/**
 * @brief Scramble the eight accumulators at the end of a block.
 *
 * @param[in] acc      Eight accumulators.
 * @param[in] p_secret Sixty-four secret octets.
 *
 * @return The scrambled accumulators.
 */
static __m512i avx512_scramble_vector (__m512i             acc,
                                       xxh3_byte_t const * p_secret)
{
    __m512i const prime = _mm512_set1_epi64(XXH3_PRIME32_1);
    __m512i const mixed =
        _mm512_xor_si512(_mm512_xor_si512(acc, _mm512_srli_epi64(acc, 47)),
                         avx512_load_vector(p_secret));

    /* A 64 by 32-bit product from two 32 by 32-bit products. */
    __m512i const low  = _mm512_mul_epu32(mixed, prime);
    __m512i const high = _mm512_mul_epu32(_mm512_srli_epi64(mixed, 32), prime);

    return _mm512_add_epi64(low, _mm512_slli_epi64(high, 32));
}

/*** end of file ***/

