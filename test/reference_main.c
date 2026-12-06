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
 * @brief Differential test against the xxHash library.
 *
 * @details Usage: reference_main [BACKEND]
 *
 * Compares every variant of both widths with xxHash, which shares no code
 * with this library. The build makes the oracle from pinned sources
 * (cmake/Xxh3Oracle.cmake) and names it in XXH3_ORACLE_IDENTITY, which the
 * test prints; it checks that the oracle reports the pinned version:
 * - every length from 0 to 4096 octets, with secret sizes cycling through
 *   the block-boundary sizes and seeds 0, all ones and random;
 * - 256 random lengths up to 1 MiB;
 * - streaming in random chunks of 1 to 4096 octets, comparing the digests
 *   after every update;
 * - secrets that overlap the input at odd offsets;
 * - 1024 derived secrets.
 * The canonical forms are compared byte for byte. The backend argument
 * works as in regression_main.c.
 *
 * Deviation DEV-07: host program; it uses stdio, the heap and xxHash.
 */

/**
 * Ask xxhash.h for its advanced declarations, such as the secret-and-seed
 * variants and XXH3_generateSecret_fromSeed().
 */
#define XXH_STATIC_LINKING_ONLY
#include <xxhash.h>

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"
#include "test_support.h"

/** Longest input of the random-length cases. */
#define REFERENCE_MAX_LENGTH (1048576U)

/** Room for the misalignment of input and secret. */
#define REFERENCE_SLACK (32U)

/** Size of the secret buffer: the largest secret plus slack. */
#define REFERENCE_KEY_SIZE (1024U + REFERENCE_SLACK)

/** Longest chunk of the streaming cases. */
#define REFERENCE_MAX_CHUNK (4096U)

/** Number of hash variants per width. */
#define REFERENCE_MODES (4U)

/** Largest length of the exhaustive length sweep. */
#define REFERENCE_SWEEP_MAX (4096U)

/** Number of random lengths up to REFERENCE_MAX_LENGTH. */
#define REFERENCE_RANDOM_CASES (256U)

/** Number of random seeds whose derived secrets are compared. */
#define REFERENCE_DERIVED_CASES (1024U)

/** Parameters of one comparison. */
typedef struct
{
    xxh3_byte_t const * p_data;      /**< Input. */
    size_t              length;      /**< Input length. */
    xxh3_byte_t const * p_secret;    /**< Secret. */
    size_t              secret_size; /**< Secret size. */
    xxh3_u64_t          seed;        /**< Seed. */
} reference_case_t;

/** Secret sizes around the block boundaries. */
static size_t const g_secret_sizes[] = { 136U, 137U, 143U, 144U, 191U,
                                         192U, 193U, 257U, 1024U };

static bool check_selection (int argc, char * argv[], int * p_status);
static void check_pair (xxh3_u64_t               hash64,
                        xxh3_hash128_t           hash128,
                        XXH64_hash_t             reference64,
                        XXH128_hash_t            reference128,
                        reference_case_t const * p_case);
static void compare_one_shot (reference_case_t const * p_case,
                              unsigned int             mode);
static bool reset_streams (reference_case_t const * p_case,
                           unsigned int             mode,
                           xxh3_stream_t *          p_stream,
                           XXH3_state_t *           p_state64,
                           XXH3_state_t *           p_state128);
static void compare_stream (reference_case_t const * p_case,
                            unsigned int             mode,
                            test_random_t *          p_random);
static void compare_case (reference_case_t const * p_case,
                          bool                     b_stream,
                          test_random_t *          p_random);
static void compare_secrets (test_random_t * p_random);

/**
 * @brief Compare the results of libxxh3 with those of libxxhash.
 *
 * @param[in] argc Argument count.
 * @param[in] argv Arguments: none for the automatic selection, or the
 *                 name of the backend that must be active.
 *
 * @return EXIT_SUCCESS when every result matches, TEST_EXIT_SKIP when the
 *         named backend cannot run and is not required, else
 *         EXIT_FAILURE.
 */
int main (int argc, char * argv[])
{
    int status = EXIT_FAILURE;

    if (check_selection(argc, argv, &status))
    {
        size_t const sizes =
            sizeof(g_secret_sizes) / sizeof(g_secret_sizes[0U]);
        xxh3_byte_t * p_data = malloc(REFERENCE_MAX_LENGTH + REFERENCE_SLACK);
        xxh3_byte_t   key[REFERENCE_KEY_SIZE] = { 0 };
        test_random_t random                  = { 0 };

        test_random_init(&random, 0U);

        if (test_check(NULL != p_data, "allocation", 0U))
        {
            test_random_fill(
                &random, p_data, REFERENCE_MAX_LENGTH + REFERENCE_SLACK);
            test_random_fill(&random, key, sizeof(key));

            for (size_t length = 0U; length <= REFERENCE_SWEEP_MAX; length++)
            {
                /* Seeds cycle through zero, all ones and random values. */
                xxh3_u64_t const drawn       = test_random_next(&random);
                xxh3_u64_t const seeds[3U]   = { 0U, ~(xxh3_u64_t)0U, drawn };
                reference_case_t const cases = {
                    &p_data[length % REFERENCE_SLACK],
                    length,
                    &key[(length * 3U) % REFERENCE_SLACK],
                    g_secret_sizes[length % sizes],
                    seeds[length % 3U]
                };

                compare_case(&cases, (0U == (length % 7U)), &random);
            }

            for (size_t item = 0U; item < REFERENCE_RANDOM_CASES; item++)
            {
                size_t const length =
                    1U + test_random_below(&random, REFERENCE_MAX_LENGTH);
                xxh3_u64_t const       seed  = test_random_next(&random) | 1U;
                reference_case_t const cases = {
                    &p_data[item % REFERENCE_SLACK],
                    length,
                    &key[item % REFERENCE_SLACK],
                    g_secret_sizes[item % sizes],
                    seed
                };

                compare_case(&cases, (0U == (item % 8U)), &random);
            }

            /* The secret may overlap the input, even at odd offsets. */
            for (size_t item = 0U; item < REFERENCE_SLACK; item++)
            {
                xxh3_u64_t const       seed  = test_random_next(&random) | 1U;
                reference_case_t const cases = {
                    &p_data[item], 4096U, &p_data[item + 3U], 193U, seed
                };

                compare_case(&cases, true, &random);
            }

            compare_secrets(&random);
        }

        free(p_data);
        /* A pinned oracle must be the release that the build names. */
        if (0U != XXH3_ORACLE_VERSION)
        {
            (void)test_check(XXH3_ORACLE_VERSION == XXH_versionNumber(),
                             "oracle version",
                             0U);
        }

        (void)printf("oracle: %s (XXH_versionNumber %u)\nbackend %s\n",
                     XXH3_ORACLE_IDENTITY,
                     XXH_versionNumber(),
                     xxh3_backend_name(xxh3_backend_active()));
        status = test_finish("reference");
    }

    return status;
}

/**
 * @brief Check the backend named on the command line, if any.
 *
 * @param[in]  argc     Argument count of main().
 * @param[in]  argv     Arguments of main().
 * @param[out] p_status Exit status when the comparisons must not run.
 *
 * @return true when the comparisons must run.
 */
static bool check_selection (int argc, char * argv[], int * p_status)
{
    xxh3_backend_t expected = XXH3_BACKEND_SCALAR;
    bool           b_named  = false;
    bool           b_run    = false;

    if (2 == argc)
    {
        b_named = test_backend_from_name(argv[1], &expected);
    }

    if (1 == argc)
    {
        b_run = true;
    }
    else if (!b_named)
    {
        (void)fprintf(stderr, "usage: reference_main [BACKEND]\n");
    }
    else if (xxh3_backend_is_available(expected))
    {
        b_run = (xxh3_backend_active() == expected);

        if (!b_run)
        {
            (void)printf("FAIL: active backend %s, expected %s\n",
                         xxh3_backend_name(xxh3_backend_active()),
                         argv[1]);
        }
    }
    else if (!test_backend_is_required(expected))
    {
        (void)printf("SKIP: backend %s is not available\n", argv[1]);
        *p_status = TEST_EXIT_SKIP;
    }
    else
    {
        (void)printf("FAIL: required backend %s is not available\n", argv[1]);
    }

    return b_run;
}

/**
 * @brief Compare hashes and canonical forms with the reference results.
 *
 * @param[in] hash64       64-bit hash of this library.
 * @param[in] hash128      128-bit hash of this library.
 * @param[in] reference64  64-bit hash of libxxhash.
 * @param[in] reference128 128-bit hash of libxxhash.
 * @param[in] p_case       Case, reported on failure.
 */
static void check_pair (xxh3_u64_t               hash64,
                        xxh3_hash128_t           hash128,
                        XXH64_hash_t             reference64,
                        XXH128_hash_t            reference128,
                        reference_case_t const * p_case)
{
    xxh3_hash128_t const expected = { reference128.low64, reference128.high64 };
    xxh3_canonical64_t   form64   = { { 0 } };
    xxh3_canonical128_t  form128  = { { 0 } };
    XXH64_canonical_t    canonical64;
    XXH128_canonical_t   canonical128;

    (void)test_check_u64(hash64, reference64, "hash64", p_case->length);
    (void)test_check_hash128(hash128, expected, "hash128", p_case->length);

    XXH64_canonicalFromHash(&canonical64, reference64);
    XXH128_canonicalFromHash(&canonical128, reference128);
    (void)xxh3_canonical64_from_hash(hash64, &form64);
    (void)xxh3_canonical128_from_hash(hash128, &form128);
    (void)test_check(
        (0 == memcmp(form64.bytes, canonical64.digest, sizeof(form64.bytes)))
            && (0
                == memcmp(
                    form128.bytes, canonical128.digest, sizeof(form128.bytes))),
        "canonical forms",
        p_case->length);
}

/**
 * @brief Compare one variant in one call.
 *
 * @param[in] p_case Case.
 * @param[in] mode   0 default, 1 seeded, 2 secret, 3 secret and seed.
 */
static void compare_one_shot (reference_case_t const * p_case,
                              unsigned int             mode)
{
    void const * const p_data = p_case->p_data;
    size_t const       length = p_case->length;
    void const * const p_key  = p_case->p_secret;
    size_t const       size   = p_case->secret_size;
    /* Both seed types hold every 64-bit value, so the cast is exact. */
    XXH64_hash_t const seed        = (XXH64_hash_t)p_case->seed;
    xxh3_u64_t         hash64      = 0U;
    xxh3_hash128_t     hash128     = { 0U, 0U };
    XXH64_hash_t       reference64 = 0U;
    XXH128_hash_t      reference128;

    /* clang-format off */
    switch (mode)
    {
        case 0U:
            (void)xxh3_hash64(p_data, length, &hash64);
            (void)xxh3_hash128(p_data, length, &hash128);
            reference64  = XXH3_64bits(p_data, length);
            reference128 = XXH3_128bits(p_data, length);
        break;
        case 1U:
            (void)xxh3_hash64_seeded(p_data, length, seed, &hash64);
            (void)xxh3_hash128_seeded(p_data, length, seed, &hash128);
            reference64  = XXH3_64bits_withSeed(p_data, length, seed);
            reference128 = XXH3_128bits_withSeed(p_data, length, seed);
        break;
        case 2U:
            (void)xxh3_hash64_secret(p_data, length, p_key, size, &hash64);
            (void)xxh3_hash128_secret(p_data, length, p_key, size, &hash128);
            reference64  = XXH3_64bits_withSecret(p_data, length, p_key, size);
            reference128 = XXH3_128bits_withSecret(
                p_data, length, p_key, size);
        break;
        default:
            (void)xxh3_hash64_secret_seeded(
                p_data, length, p_key, size, seed, &hash64);
            (void)xxh3_hash128_secret_seeded(
                p_data, length, p_key, size, seed, &hash128);
            reference64  = XXH3_64bits_withSecretandSeed(
                p_data, length, p_key, size, seed);
            reference128 = XXH3_128bits_withSecretandSeed(
                p_data, length, p_key, size, seed);
        break;
    }
    /* clang-format on */

    check_pair(hash64, hash128, reference64, reference128, p_case);
}

/**
 * @brief Initialize this library's stream and both reference states.
 *
 * @param[in]  p_case     Case.
 * @param[in]  mode       Variant, as for compare_one_shot().
 * @param[out] p_stream   Stream of this library.
 * @param[out] p_state64  64-bit reference state.
 * @param[out] p_state128 128-bit reference state.
 *
 * @return true when every initialization succeeded.
 */
static bool reset_streams (reference_case_t const * p_case,
                           unsigned int             mode,
                           xxh3_stream_t *          p_stream,
                           XXH3_state_t *           p_state64,
                           XXH3_state_t *           p_state128)
{
    void const * const p_key = p_case->p_secret;
    size_t const       size  = p_case->secret_size;
    /* Both seed types hold every 64-bit value, so the cast is exact. */
    XXH64_hash_t const seed     = (XXH64_hash_t)p_case->seed;
    xxh3_status_t      status   = XXH3_STATUS_INVALID_STATE;
    XXH_errorcode      error64  = XXH_ERROR;
    XXH_errorcode      error128 = XXH_ERROR;

    /* clang-format off */
    switch (mode)
    {
        case 0U:
            status   = xxh3_stream_init(p_stream);
            error64  = XXH3_64bits_reset(p_state64);
            error128 = XXH3_128bits_reset(p_state128);
        break;
        case 1U:
            status   = xxh3_stream_init_seeded(p_stream, seed);
            error64  = XXH3_64bits_reset_withSeed(p_state64, seed);
            error128 = XXH3_128bits_reset_withSeed(p_state128, seed);
        break;
        case 2U:
            status   = xxh3_stream_init_secret(p_stream, p_key, size);
            error64  = XXH3_64bits_reset_withSecret(p_state64, p_key, size);
            error128 = XXH3_128bits_reset_withSecret(
                p_state128, p_key, size);
        break;
        default:
            status   = xxh3_stream_init_secret_seeded(
                p_stream, p_key, size, seed);
            error64  = XXH3_64bits_reset_withSecretandSeed(
                p_state64, p_key, size, seed);
            error128 = XXH3_128bits_reset_withSecretandSeed(
                p_state128, p_key, size, seed);
        break;
    }
    /* clang-format on */

    return (XXH3_STATUS_OK == status) && (XXH_OK == error64)
           && (XXH_OK == error128);
}

/**
 * @brief Compare one variant by streaming random chunks.
 *
 * @param[in]     p_case   Case.
 * @param[in]     mode     Variant, as for compare_one_shot().
 * @param[in,out] p_random Chunk size generator.
 */
static void compare_stream (reference_case_t const * p_case,
                            unsigned int             mode,
                            test_random_t *          p_random)
{
    XXH3_state_t * p_state64  = XXH3_createState();
    XXH3_state_t * p_state128 = XXH3_createState();
    xxh3_stream_t  stream;

    if (test_check((NULL != p_state64) && (NULL != p_state128)
                       && (reset_streams(
                           p_case, mode, &stream, p_state64, p_state128)),
                   "stream reset",
                   p_case->length))
    {
        size_t offset = 0U;

        while (offset < p_case->length)
        {
            size_t const left = p_case->length - offset;
            size_t const chunk =
                1U + test_random_below(p_random, REFERENCE_MAX_CHUNK);
            size_t const   amount  = (left < chunk) ? left : chunk;
            void const *   p_piece = &p_case->p_data[offset];
            xxh3_u64_t     hash64  = 0U;
            xxh3_hash128_t hash128 = { 0U, 0U };

            (void)xxh3_stream_update(&stream, p_piece, amount);
            (void)test_check(
                (XXH_OK == XXH3_64bits_update(p_state64, p_piece, amount))
                    && (XXH_OK
                        == XXH3_128bits_update(p_state128, p_piece, amount)),
                "reference update",
                p_case->length);
            offset += amount;

            (void)xxh3_stream_digest64(&stream, &hash64);
            (void)xxh3_stream_digest128(&stream, &hash128);
            check_pair(hash64,
                       hash128,
                       XXH3_64bits_digest(p_state64),
                       XXH3_128bits_digest(p_state128),
                       p_case);
        }
    }

    (void)XXH3_freeState(p_state64);
    (void)XXH3_freeState(p_state128);
}

/**
 * @brief Compare every variant of a case.
 *
 * @param[in]     p_case   Case.
 * @param[in]     b_stream Whether to compare streaming too.
 * @param[in,out] p_random Chunk size generator.
 */
static void compare_case (reference_case_t const * p_case,
                          bool                     b_stream,
                          test_random_t *          p_random)
{
    for (unsigned int mode = 0U; mode < REFERENCE_MODES; mode++)
    {
        compare_one_shot(p_case, mode);

        if (b_stream)
        {
            compare_stream(p_case, mode, p_random);
        }
    }
}

/**
 * @brief Compare derived secrets.
 *
 * @param[in,out] p_random Seed generator.
 */
static void compare_secrets (test_random_t * p_random)
{
    for (size_t item = 0U; item < REFERENCE_DERIVED_CASES; item++)
    {
        xxh3_u64_t    seed   = test_random_next(p_random);
        xxh3_secret_t secret = { { 0 } };
        xxh3_byte_t   expected[XXH3_DEFAULT_SECRET_SIZE] = { 0 };

        /* The first two seeds are the extreme values. */
        if (0U == item)
        {
            seed = 0U;
        }
        else if (1U == item)
        {
            /* The cast makes the complement 64 bits wide: all ones. */
            seed = ~(xxh3_u64_t)0U;
        }
        else
        {
            /* Keep the random seed. */
        }

        (void)xxh3_derive_secret(seed, &secret);
        /* Both seed types hold every 64-bit value, so the cast is exact. */
        XXH3_generateSecret_fromSeed(expected, (XXH64_hash_t)seed);
        (void)test_check(0 == memcmp(secret.bytes, expected, sizeof(expected)),
                         "derived secret",
                         item);
    }
}

/*** end of file ***/

