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
 * @brief Direct test of every compiled kernel against an oracle.
 *
 * @details Usage: kernel_main
 *
 * Each kernel that the processor can run is called directly, bypassing
 * the dispatcher, on pseudo-random cases: arbitrary accumulators and
 * starting stripe positions, secret sizes from 136 to 513 octets, input
 * and secret at every misalignment, zero to 129 stripes (crossing several
 * scrambles), with or without a last stripe. Results are compared with a
 * straightforward transcription of the specification. Secret derivation
 * is checked between guard octets.
 *
 * Kernels the processor lacks are skipped, except those the run requires
 * (see test_support.h); a required backend that is not available fails
 * the test.
 *
 * Deviation DEV-07: host program; white-box access to private headers.
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "scalar_xxh3.h"
#include "test_support.h"
#include "xxh3_core.h"

#ifdef XXH3_HAVE_SSE2
#include "x86/sse2_xxh3.h"
#endif
#ifdef XXH3_HAVE_AVX2
#include "x86/avx2_xxh3.h"
#endif
#ifdef XXH3_HAVE_AVX512
#include "x86/avx512_xxh3.h"
#endif
#ifdef XXH3_HAVE_NEON
#include "arm/neon_xxh3.h"
#endif
#ifdef XXH3_HAVE_SVE2
#include "arm/sve2_xxh3.h"
#endif
#ifdef XXH3_HAVE_RVV
#include "riscv/rvv_xxh3.h"
#endif

/** Number of pseudo-random cases per kernel. */
#define KERNEL_CASES (12000U)

/** Largest number of regular stripes in a case, plus one. */
#define KERNEL_STRIPE_BOUND (130U)

/** Number of possible misalignments of a buffer. */
#define KERNEL_SHIFTS (64U)

/** Largest secret size of a case. */
#define KERNEL_SECRET_MAX (513U)

/** Size of the input buffer: every stripe at every misalignment. */
#define KERNEL_DATA_SIZE                                                       \
    ((KERNEL_STRIPE_BOUND * XXH3_STRIPE_SIZE) + KERNEL_SHIFTS)

/** Size of the secret buffer: the largest secret at every misalignment. */
#define KERNEL_KEY_SIZE (KERNEL_SECRET_MAX + KERNEL_SHIFTS)

/** Seed of the case generator; every kernel sees the same cases. */
#define KERNEL_SEED (0xCAD54A26BFBA39E5U)

/** Guard octet before a derived secret. */
#define KERNEL_GUARD_BEFORE (0x55U)

/** Guard octet after a derived secret. */
#define KERNEL_GUARD_AFTER (0xAAU)

/** Signature of the accumulation functions. */
typedef void accumulate_fn_t (xxh3_u64_t *        p_acc,
                              size_t *            p_stripe_index,
                              xxh3_byte_t const * p_data,
                              size_t              stripe_count,
                              xxh3_byte_t const * p_secret,
                              size_t              secret_size,
                              xxh3_byte_t const * p_last_stripe);

/** Signature of the secret derivation functions. */
typedef void derive_fn_t (xxh3_u64_t          seed,
                          xxh3_byte_t const * p_base,
                          xxh3_byte_t *       p_secret);

/** A kernel under test. */
typedef struct
{
    xxh3_backend_t    backend;      /**< Backend of the kernel. */
    accumulate_fn_t * p_accumulate; /**< Accumulation function. */
    derive_fn_t *     p_derive;     /**< Secret derivation function. */
} kernel_t;

/** Every kernel compiled into the library. */
static kernel_t const g_kernels[] = {
    { XXH3_BACKEND_SCALAR, scalar_xxh3_accumulate, scalar_xxh3_derive_secret },
#ifdef XXH3_HAVE_SSE2
    { XXH3_BACKEND_SSE2, sse2_xxh3_accumulate, sse2_xxh3_derive_secret },
#endif
#ifdef XXH3_HAVE_AVX2
    { XXH3_BACKEND_AVX2, avx2_xxh3_accumulate, avx2_xxh3_derive_secret },
#endif
#ifdef XXH3_HAVE_AVX512
    { XXH3_BACKEND_AVX512, avx512_xxh3_accumulate, avx512_xxh3_derive_secret },
#endif
#ifdef XXH3_HAVE_NEON
    { XXH3_BACKEND_NEON, neon_xxh3_accumulate, neon_xxh3_derive_secret },
#endif
#ifdef XXH3_HAVE_SVE2
    { XXH3_BACKEND_SVE2, sve2_xxh3_accumulate, sve2_xxh3_derive_secret },
#endif
#ifdef XXH3_HAVE_RVV
    { XXH3_BACKEND_RVV, rvv_xxh3_accumulate, rvv_xxh3_derive_secret },
#endif
};

/** Every backend value, to check the required ones. */
static xxh3_backend_t const g_backends[] = {
    XXH3_BACKEND_SCALAR, XXH3_BACKEND_SSE2, XXH3_BACKEND_AVX2,
    XXH3_BACKEND_AVX512, XXH3_BACKEND_NEON, XXH3_BACKEND_SVE2,
    XXH3_BACKEND_RVV
};

static void oracle_stripe (xxh3_u64_t *        p_acc,
                           xxh3_byte_t const * p_stripe,
                           xxh3_byte_t const * p_secret);
static void oracle_accumulate (xxh3_u64_t *        p_acc,
                               size_t *            p_position,
                               xxh3_byte_t const * p_data,
                               size_t              stripe_count,
                               xxh3_byte_t const * p_secret,
                               size_t              secret_size,
                               xxh3_byte_t const * p_last);
static void check_case (kernel_t const *    p_kernel,
                        test_random_t *     p_random,
                        xxh3_byte_t const * p_data,
                        xxh3_byte_t const * p_key,
                        size_t              item);
static void check_kernel (kernel_t const *    p_kernel,
                          xxh3_byte_t const * p_data,
                          xxh3_byte_t const * p_key);

/**
 * @brief Compare every compiled kernel with the scalar oracle; skip the
 *        kernels that cannot run here unless they are required.
 *
 * @return EXIT_SUCCESS when every check passes, else EXIT_FAILURE.
 */
int main (void)
{
    size_t const  kernel_count  = sizeof(g_kernels) / sizeof(g_kernels[0U]);
    size_t const  backend_count = sizeof(g_backends) / sizeof(g_backends[0U]);
    test_random_t random        = { 0 };
    xxh3_byte_t   data[KERNEL_DATA_SIZE] = { 0 };
    xxh3_byte_t   key[KERNEL_KEY_SIZE]   = { 0 };

    test_random_init(&random, KERNEL_SEED);
    test_random_fill(&random, data, sizeof(data));
    test_random_fill(&random, key, sizeof(key));

    for (size_t index = 0U; index < backend_count; index++)
    {
        xxh3_backend_t const backend = g_backends[index];

        if (test_backend_is_required(backend))
        {
            (void)test_check(xxh3_backend_is_available(backend),
                             xxh3_backend_name(backend),
                             index);
        }
    }

    for (size_t index = 0U; index < kernel_count; index++)
    {
        kernel_t const * p_kernel = &g_kernels[index];
        char const *     p_name   = xxh3_backend_name(p_kernel->backend);

        if (xxh3_backend_is_available(p_kernel->backend))
        {
            check_kernel(p_kernel, data, key);
            (void)printf("ran: %s\n", p_name);
        }
        else
        {
            (void)printf("skipped (not available): %s\n", p_name);
        }
    }

    return test_finish("kernel");
}

/**
 * @brief Accumulate one stripe, as the specification states it.
 *
 * @param[in,out] p_acc    Eight accumulators.
 * @param[in]     p_stripe Sixty-four input octets.
 * @param[in]     p_secret Sixty-four secret octets.
 */
static void oracle_stripe (xxh3_u64_t *        p_acc,
                           xxh3_byte_t const * p_stripe,
                           xxh3_byte_t const * p_secret)
{
    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        size_t const     neighbour = lane ^ 1U;
        xxh3_u64_t const value =
            xxh3_core_read_le64(&p_stripe[lane * XXH3_LANE_SIZE]);
        xxh3_u64_t const keyed =
            value ^ xxh3_core_read_le64(&p_secret[lane * XXH3_LANE_SIZE]);

        p_acc[lane] +=
            xxh3_core_read_le64(&p_stripe[neighbour * XXH3_LANE_SIZE])
            + ((keyed & 0xFFFFFFFFU) * (keyed >> 32U));
    }
}

/**
 * @brief Reference accumulation with scrambles and the last stripe.
 *
 * @param[in,out] p_acc        Eight accumulators.
 * @param[in,out] p_position   Stripe position in the block.
 * @param[in]     p_data       Regular stripes.
 * @param[in]     stripe_count Number of regular stripes.
 * @param[in]     p_secret     Secret.
 * @param[in]     secret_size  Secret size.
 * @param[in]     p_last       Last stripe, or NULL.
 */
static void oracle_accumulate (xxh3_u64_t *        p_acc,
                               size_t *            p_position,
                               xxh3_byte_t const * p_data,
                               size_t              stripe_count,
                               xxh3_byte_t const * p_secret,
                               size_t              secret_size,
                               xxh3_byte_t const * p_last)
{
    size_t const block = (secret_size - XXH3_STRIPE_SIZE) / 8U;
    size_t const end   = secret_size - XXH3_STRIPE_SIZE;

    for (size_t stripe = 0U; stripe < stripe_count; stripe++)
    {
        oracle_stripe(p_acc,
                      &p_data[stripe * XXH3_STRIPE_SIZE],
                      &p_secret[*p_position * 8U]);
        *p_position += 1U;

        if (block == *p_position)
        {
            for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
            {
                xxh3_u64_t const acc = p_acc[lane];
                xxh3_u64_t const key =
                    xxh3_core_read_le64(&p_secret[end + (lane * 8U)]);

                p_acc[lane] = (acc ^ (acc >> 47U) ^ key) * 0x9E3779B1U;
            }

            *p_position = 0U;
        }
    }

    if (NULL != p_last)
    {
        oracle_stripe(p_acc, p_last, &p_secret[end - 7U]);
    }
}

/**
 * @brief Compare a kernel with the oracle on one pseudo-random case.
 *
 * @param[in]     p_kernel Kernel.
 * @param[in,out] p_random Case generator.
 * @param[in]     p_data   Input buffer of #KERNEL_DATA_SIZE octets.
 * @param[in]     p_key    Secret buffer of #KERNEL_KEY_SIZE octets.
 * @param[in]     item     Case number.
 */
static void check_case (kernel_t const *    p_kernel,
                        test_random_t *     p_random,
                        xxh3_byte_t const * p_data,
                        xxh3_byte_t const * p_key,
                        size_t              item)
{
    size_t const secret_size =
        XXH3_MIN_SECRET_SIZE
        + test_random_below(p_random,
                            (KERNEL_SECRET_MAX - XXH3_MIN_SECRET_SIZE) + 1U);
    xxh3_byte_t const * p_secret =
        &p_key[test_random_below(p_random, KERNEL_SHIFTS)];
    size_t const stripes = test_random_below(p_random, KERNEL_STRIPE_BOUND);
    xxh3_byte_t const * p_input =
        &p_data[test_random_below(p_random, KERNEL_SHIFTS)];
    xxh3_byte_t const * p_last =
        &p_data[test_random_below(p_random, KERNEL_SHIFTS)];
    size_t expected_position =
        test_random_below(p_random, (secret_size - XXH3_STRIPE_SIZE) / 8U);
    size_t           actual_position                  = expected_position;
    xxh3_u64_t       expected[XXH3_ACCUMULATOR_COUNT] = { 0 };
    xxh3_u64_t       actual[XXH3_ACCUMULATOR_COUNT]   = { 0 };
    xxh3_u64_t const seed = test_random_next(p_random);
    xxh3_byte_t      derived[XXH3_DEFAULT_SECRET_SIZE + 2U] = { 0 };
    xxh3_byte_t      oracle[XXH3_DEFAULT_SECRET_SIZE]       = { 0 };

    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        expected[lane] = test_random_next(p_random);
        actual[lane]   = expected[lane];
    }

    /* One case in three has no last stripe; empty input is NULL. */
    p_last  = (0U == (item % 3U)) ? NULL : p_last;
    p_input = (0U == stripes) ? NULL : p_input;

    oracle_accumulate(expected,
                      &expected_position,
                      p_input,
                      stripes,
                      p_secret,
                      secret_size,
                      p_last);
    p_kernel->p_accumulate(actual,
                           &actual_position,
                           p_input,
                           stripes,
                           p_secret,
                           secret_size,
                           p_last);

    (void)test_check(actual_position == expected_position, "position", item);
    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        (void)test_check_u64(actual[lane], expected[lane], "lane", item);
    }

    for (size_t word = 0U; word < XXH3_DEFAULT_SECRET_SIZE; word += 8U)
    {
        xxh3_u64_t const base = xxh3_core_read_le64(&p_secret[word]);

        xxh3_core_write_le64(
            &oracle[word], (0U == (word & 8U)) ? (base + seed) : (base - seed));
    }

    derived[0U]                            = KERNEL_GUARD_BEFORE;
    derived[XXH3_DEFAULT_SECRET_SIZE + 1U] = KERNEL_GUARD_AFTER;
    p_kernel->p_derive(seed, p_secret, &derived[1U]);
    (void)test_check(
        (0 == memcmp(&derived[1U], oracle, sizeof(oracle)))
            && (KERNEL_GUARD_BEFORE == derived[0U])
            && (KERNEL_GUARD_AFTER == derived[XXH3_DEFAULT_SECRET_SIZE + 1U]),
        "derived secret",
        item);
}

/**
 * @brief Run every case on one kernel.
 *
 * @param[in] p_kernel Kernel.
 * @param[in] p_data   Input buffer.
 * @param[in] p_key    Secret buffer.
 */
static void check_kernel (kernel_t const *    p_kernel,
                          xxh3_byte_t const * p_data,
                          xxh3_byte_t const * p_key)
{
    test_random_t random = { 0 };

    test_random_init(&random, KERNEL_SEED);

    for (size_t item = 0U; item < KERNEL_CASES; item++)
    {
        check_case(p_kernel, &random, p_data, p_key, item);
    }
}

/*** end of file ***/

