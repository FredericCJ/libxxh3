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
 * @brief Regression test of the public interface against golden vectors.
 *
 * @details Usage: regression_main [BACKEND]
 *
 * Without argument, the program checks that the library selected the
 * preferred available backend. With a backend name, it checks that a
 * library built with XXH3_TEST_FORCE_BACKEND uses that backend, and exits
 * with #TEST_EXIT_SKIP when the processor lacks it (unless the run
 * requires it, see test_support.h).
 *
 * For every golden vector it then checks:
 * - both widths in one call, from the pattern buffer, and from heap copies
 *   of the exact input and secret sizes, so that sanitizers and Valgrind
 *   catch any read past either buffer;
 * - streaming with ten chunk sizes around the stripe and short-input
 *   limits, and with a first piece of 1, 17 or 64 octets that is still
 *   buffered when the stream switches to the long-input algorithm,
 *   comparing every intermediate digest with the one-shot hash of the same
 *   prefix, and the digests of a copied stream.
 * It finally checks canonical forms and secret derivation.
 *
 * Deviation DEV-07: host program; it uses stdio, stdlib and the heap.
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "golden_vectors.h"
#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"
#include "test_support.h"

/** Outcome of the backend check. */
typedef enum
{
    SELECTION_RUN,  /**< Run the checks. */
    SELECTION_SKIP, /**< The backend is not available here. */
    SELECTION_FAIL  /**< Wrong backend or bad usage. */
} selection_t;

/** Chunk sizes of the streaming checks. */
static size_t const g_chunk_sizes[] = { 1U,   3U,   63U,  64U,   65U,
                                        239U, 240U, 241U, 1024U, 4096U };

/** Sizes of a first update followed by chunks of #REGRESSION_LONG_CHUNK. */
static size_t const g_first_sizes[] = { 1U, 17U, 64U };

/** Chunk size that follows a first update of g_first_sizes. */
#define REGRESSION_LONG_CHUNK (4096U)

static selection_t check_selection (int argc, char * argv[]);
static bool        hash_one_shot (golden_vector_t const * p_vector,
                                  size_t                  length,
                                  xxh3_byte_t const *     p_data,
                                  xxh3_byte_t const *     p_secret,
                                  xxh3_u64_t *            p_hash64,
                                  xxh3_hash128_t *        p_hash128);
static bool        init_stream (xxh3_stream_t *         p_stream,
                                golden_vector_t const * p_vector,
                                xxh3_byte_t const *     p_secret);
static void        check_one_shot (size_t              index,
                                   xxh3_byte_t const * p_input,
                                   xxh3_byte_t const * p_secret);
static void        check_exact_extent (size_t              index,
                                       xxh3_byte_t const * p_input,
                                       xxh3_byte_t const * p_secret);
static void        check_digests (xxh3_stream_t const * p_stream,
                                  xxh3_u64_t            hash64,
                                  xxh3_hash128_t        hash128,
                                  size_t                index);
static void        check_streaming (size_t              index,
                                    size_t              first_size,
                                    size_t              chunk_size,
                                    xxh3_byte_t const * p_input,
                                    xxh3_byte_t const * p_secret);
static void        check_canonical (void);
static void        check_derived_secret (xxh3_byte_t const * p_input);

/**
 * @brief Check the golden vectors in one call, from exact-size copies and
 *        streamed in chunks of several sizes.
 *
 * @param[in] argc Argument count.
 * @param[in] argv Arguments: none for the automatic selection, or the
 *                 name of the backend that must be active.
 *
 * @return EXIT_SUCCESS when every vector matches, TEST_EXIT_SKIP when the
 *         named backend cannot run and is not required, else
 *         EXIT_FAILURE.
 */
int main (int argc, char * argv[])
{
    int               status    = EXIT_FAILURE;
    selection_t const selection = check_selection(argc, argv);

    if (SELECTION_SKIP == selection)
    {
        status = TEST_EXIT_SKIP;
    }
    else if (SELECTION_RUN == selection)
    {
        size_t const count  = golden_vector_count();
        size_t const chunks = sizeof(g_chunk_sizes) / sizeof(g_chunk_sizes[0U]);
        size_t const firsts = sizeof(g_first_sizes) / sizeof(g_first_sizes[0U]);
        xxh3_byte_t  input[TEST_GOLDEN_INPUT_SIZE]          = { 0 };
        xxh3_byte_t  secret[TEST_GOLDEN_SECRET_BUFFER_SIZE] = { 0 };
        xxh3_byte_t const * p_key = &secret[TEST_GOLDEN_SECRET_OFFSET];

        test_golden_input(input);
        test_golden_secret(secret);

        for (size_t index = 0U; index < count; index++)
        {
            check_one_shot(index, input, p_key);
            check_exact_extent(index, input, p_key);

            for (size_t chunk = 0U; chunk < chunks; chunk++)
            {
                check_streaming(index,
                                g_chunk_sizes[chunk],
                                g_chunk_sizes[chunk],
                                input,
                                p_key);
            }

            for (size_t first = 0U; first < firsts; first++)
            {
                check_streaming(index,
                                g_first_sizes[first],
                                REGRESSION_LONG_CHUNK,
                                input,
                                p_key);
            }
        }

        check_canonical();
        check_derived_secret(input);
        status = test_finish("regression");
    }
    else
    {
        /* The failure was reported by check_selection(). */
    }

    return status;
}

/**
 * @brief Check the backend that the library selected.
 *
 * @param[in] argc Argument count of main().
 * @param[in] argv Arguments of main().
 *
 * @return Whether to run, skip or fail.
 */
static selection_t check_selection (int argc, char * argv[])
{
    selection_t          selection = SELECTION_FAIL;
    xxh3_backend_t const active    = xxh3_backend_active();
    xxh3_backend_t       expected  = XXH3_BACKEND_SCALAR;
    bool                 b_known   = false;

    if (1 == argc)
    {
        /* The preferred backend is available by construction. */
        expected = test_preferred_backend();
        b_known  = true;
    }
    else if (2 == argc)
    {
        b_known = test_backend_from_name(argv[1], &expected);
    }
    else
    {
        b_known = false;
    }

    if (!b_known)
    {
        (void)fprintf(stderr, "usage: regression_main [BACKEND]\n");
    }
    else if (!xxh3_backend_is_available(expected))
    {
        if (test_backend_is_required(expected))
        {
            (void)printf("FAIL: required backend %s is not available\n",
                         xxh3_backend_name(expected));
        }
        else
        {
            (void)printf("SKIP: backend %s is not available\n",
                         xxh3_backend_name(expected));
            selection = SELECTION_SKIP;
        }
    }
    else if (expected != active)
    {
        (void)printf("FAIL: active backend %s, expected %s\n",
                     xxh3_backend_name(active),
                     xxh3_backend_name(expected));
    }
    else
    {
        (void)printf("backend: %s\n", xxh3_backend_name(active));
        selection = SELECTION_RUN;
    }

    return selection;
}

/**
 * @brief Hash a prefix of a vector's input with the vector's variant.
 *
 * @param[in]  p_vector  Vector giving the variant, secret and seed.
 * @param[in]  length    Number of input octets to hash.
 * @param[in]  p_data    Input, or NULL when @p length is 0.
 * @param[in]  p_secret  Secret of the variants that use one.
 * @param[out] p_hash64  Receives the 64-bit hash.
 * @param[out] p_hash128 Receives the 128-bit hash.
 *
 * @return true when both calls succeeded.
 */
static bool hash_one_shot (golden_vector_t const * p_vector,
                           size_t                  length,
                           xxh3_byte_t const *     p_data,
                           xxh3_byte_t const *     p_secret,
                           xxh3_u64_t *            p_hash64,
                           xxh3_hash128_t *        p_hash128)
{
    size_t const     size      = p_vector->secret_size;
    xxh3_u64_t const seed      = p_vector->seed;
    xxh3_status_t    status64  = XXH3_STATUS_INVALID_STATE;
    xxh3_status_t    status128 = XXH3_STATUS_INVALID_STATE;

    /* clang-format off */
    switch (p_vector->mode)
    {
        case GOLDEN_MODE_DEFAULT:
            status64  = xxh3_hash64(p_data, length, p_hash64);
            status128 = xxh3_hash128(p_data, length, p_hash128);
        break;
        case GOLDEN_MODE_SEEDED:
            status64  = xxh3_hash64_seeded(p_data, length, seed, p_hash64);
            status128 = xxh3_hash128_seeded(p_data, length, seed, p_hash128);
        break;
        case GOLDEN_MODE_SECRET:
            status64  = xxh3_hash64_secret(
                p_data, length, p_secret, size, p_hash64);
            status128 = xxh3_hash128_secret(
                p_data, length, p_secret, size, p_hash128);
        break;
        case GOLDEN_MODE_COMBINED:
            status64  = xxh3_hash64_secret_seeded(
                p_data, length, p_secret, size, seed, p_hash64);
            status128 = xxh3_hash128_secret_seeded(
                p_data, length, p_secret, size, seed, p_hash128);
        break;
        default:
            /* An unknown variant leaves both statuses failed. */
        break;
    }
    /* clang-format on */

    return (XXH3_STATUS_OK == status64) && (XXH3_STATUS_OK == status128);
}

/**
 * @brief Initialize a stream for a vector's variant.
 *
 * @param[out] p_stream Stream.
 * @param[in]  p_vector Vector giving the variant, secret and seed.
 * @param[in]  p_secret Secret of the variants that use one.
 *
 * @return true when the initialization succeeded.
 */
static bool init_stream (xxh3_stream_t *         p_stream,
                         golden_vector_t const * p_vector,
                         xxh3_byte_t const *     p_secret)
{
    size_t const     size   = p_vector->secret_size;
    xxh3_u64_t const seed   = p_vector->seed;
    xxh3_status_t    status = XXH3_STATUS_INVALID_STATE;

    /* clang-format off */
    switch (p_vector->mode)
    {
        case GOLDEN_MODE_DEFAULT:
            status = xxh3_stream_init(p_stream);
        break;
        case GOLDEN_MODE_SEEDED:
            status = xxh3_stream_init_seeded(p_stream, seed);
        break;
        case GOLDEN_MODE_SECRET:
            status = xxh3_stream_init_secret(p_stream, p_secret, size);
        break;
        case GOLDEN_MODE_COMBINED:
            status = xxh3_stream_init_secret_seeded(
                p_stream, p_secret, size, seed);
        break;
        default:
            /* An unknown variant leaves the status failed. */
        break;
    }
    /* clang-format on */

    return (XXH3_STATUS_OK == status);
}

/**
 * @brief Check one vector in one call per width.
 *
 * @param[in] index    Vector index.
 * @param[in] p_input  Input pattern.
 * @param[in] p_secret Secret pattern at its offset.
 */
static void check_one_shot (size_t              index,
                            xxh3_byte_t const * p_input,
                            xxh3_byte_t const * p_secret)
{
    golden_vector_t const * p_vector = golden_vector_get(index);
    xxh3_byte_t const *     p_data   = NULL;
    xxh3_u64_t              hash64   = 0U;
    xxh3_hash128_t          hash128  = { 0U, 0U };

    /* An empty input is passed as a null pointer, which is allowed. */
    if (0U != p_vector->length)
    {
        p_data = &p_input[p_vector->data_offset];
    }

    if (test_check(hash_one_shot(p_vector,
                                 p_vector->length,
                                 p_data,
                                 p_secret,
                                 &hash64,
                                 &hash128),
                   "one-shot status",
                   index))
    {
        (void)test_check_u64(hash64, p_vector->hash64, "one-shot 64", index);
        (void)test_check_hash128(
            hash128, p_vector->hash128, "one-shot 128", index);
    }
}

/**
 * @brief Check one vector with input and secret of exact heap extents.
 *
 * @param[in] index    Vector index.
 * @param[in] p_input  Input pattern.
 * @param[in] p_secret Secret pattern at its offset.
 */
static void check_exact_extent (size_t              index,
                                xxh3_byte_t const * p_input,
                                xxh3_byte_t const * p_secret)
{
    golden_vector_t const * p_vector = golden_vector_get(index);
    xxh3_byte_t *           p_data   = NULL;
    xxh3_byte_t *           p_key    = NULL;
    xxh3_u64_t              hash64   = 0U;
    xxh3_hash128_t          hash128  = { 0U, 0U };

    if (0U != p_vector->length)
    {
        p_data = malloc(p_vector->length);
    }
    if (0U != p_vector->secret_size)
    {
        p_key = malloc(p_vector->secret_size);
    }

    if (test_check(((NULL != p_data) || (0U == p_vector->length))
                       && ((NULL != p_key) || (0U == p_vector->secret_size)),
                   "allocation",
                   index))
    {
        if (NULL != p_data)
        {
            (void)memcpy(
                p_data, &p_input[p_vector->data_offset], p_vector->length);
        }
        if (NULL != p_key)
        {
            (void)memcpy(p_key, p_secret, p_vector->secret_size);
        }

        (void)test_check(
            hash_one_shot(
                p_vector, p_vector->length, p_data, p_key, &hash64, &hash128),
            "exact extent status",
            index);
        (void)test_check_u64(
            hash64, p_vector->hash64, "exact extent 64", index);
        (void)test_check_hash128(
            hash128, p_vector->hash128, "exact extent 128", index);
    }

    free(p_data);
    free(p_key);
}

/**
 * @brief Check both digests of a stream.
 *
 * @param[in] p_stream Stream.
 * @param[in] hash64   Expected 64-bit hash.
 * @param[in] hash128  Expected 128-bit hash.
 * @param[in] index    Vector index.
 */
static void check_digests (xxh3_stream_t const * p_stream,
                           xxh3_u64_t            hash64,
                           xxh3_hash128_t        hash128,
                           size_t                index)
{
    xxh3_u64_t     digest64  = 0U;
    xxh3_hash128_t digest128 = { 0U, 0U };

    (void)test_check_status(xxh3_stream_digest64(p_stream, &digest64),
                            XXH3_STATUS_OK,
                            "digest64 status",
                            index);
    (void)test_check_status(xxh3_stream_digest128(p_stream, &digest128),
                            XXH3_STATUS_OK,
                            "digest128 status",
                            index);
    (void)test_check_u64(digest64, hash64, "stream 64", index);
    (void)test_check_hash128(digest128, hash128, "stream 128", index);
}

/**
 * @brief Check one vector by streaming it in chunks.
 *
 * @param[in] index      Vector index.
 * @param[in] first_size Octets of the first update, at most.
 * @param[in] chunk_size Octets of each later update, except possibly the
 *                       last.
 * @param[in] p_input    Input pattern.
 * @param[in] p_secret   Secret pattern at its offset.
 */
static void check_streaming (size_t              index,
                             size_t              first_size,
                             size_t              chunk_size,
                             xxh3_byte_t const * p_input,
                             xxh3_byte_t const * p_secret)
{
    golden_vector_t const * p_vector = golden_vector_get(index);
    xxh3_byte_t const *     p_data   = &p_input[p_vector->data_offset];
    xxh3_stream_t           stream;

    if (test_check(
            init_stream(&stream, p_vector, p_secret), "stream init", index))
    {
        size_t offset = 0U;

        while (offset < p_vector->length)
        {
            size_t const   left      = p_vector->length - offset;
            size_t const   size      = (0U == offset) ? first_size : chunk_size;
            size_t const   amount    = (left < size) ? left : size;
            xxh3_u64_t     prefix64  = 0U;
            xxh3_hash128_t prefix128 = { 0U, 0U };

            /* An empty update must be accepted and change nothing. */
            (void)test_check_status(xxh3_stream_update(&stream, NULL, 0U),
                                    XXH3_STATUS_OK,
                                    "empty update",
                                    index);
            (void)test_check_status(
                xxh3_stream_update(&stream, &p_data[offset], amount),
                XXH3_STATUS_OK,
                "update",
                index);
            offset += amount;

            /* Digests do not end the stream: compare with the prefix. */
            (void)hash_one_shot(
                p_vector, offset, p_data, p_secret, &prefix64, &prefix128);
            check_digests(&stream, prefix64, prefix128, index);
        }

        check_digests(&stream, p_vector->hash64, p_vector->hash128, index);

        /* A copy continues the same computation. */
        xxh3_stream_t const copy = stream;
        check_digests(&copy, p_vector->hash64, p_vector->hash128, index);
    }
}

/**
 * @brief Check the canonical forms against a known byte sequence.
 */
static void check_canonical (void)
{
    static xxh3_byte_t const g_expected[XXH3_CANONICAL128_SIZE] = {
        0x01U, 0x23U, 0x45U, 0x67U, 0x89U, 0xABU, 0xCDU, 0xEFU,
        0xFEU, 0xDCU, 0xBAU, 0x98U, 0x76U, 0x54U, 0x32U, 0x10U
    };
    xxh3_hash128_t const hash    = { 0xFEDCBA9876543210U, 0x0123456789ABCDEFU };
    xxh3_canonical64_t   form64  = { { 0 } };
    xxh3_canonical128_t  form128 = { { 0 } };
    xxh3_u64_t           back64  = 0U;
    xxh3_hash128_t       back128 = { 0U, 0U };

    (void)test_check_status(xxh3_canonical64_from_hash(hash.high, &form64),
                            XXH3_STATUS_OK,
                            "canonical64 status",
                            0U);
    (void)test_check(
        0 == memcmp(form64.bytes, g_expected, sizeof(form64.bytes)),
        "canonical64 bytes",
        0U);
    (void)test_check_status(xxh3_canonical64_to_hash(&form64, &back64),
                            XXH3_STATUS_OK,
                            "canonical64 back status",
                            0U);
    (void)test_check_u64(back64, hash.high, "canonical64 round trip", 0U);

    (void)test_check_status(xxh3_canonical128_from_hash(hash, &form128),
                            XXH3_STATUS_OK,
                            "canonical128 status",
                            0U);
    (void)test_check(
        0 == memcmp(form128.bytes, g_expected, sizeof(form128.bytes)),
        "canonical128 bytes",
        0U);
    (void)test_check_status(xxh3_canonical128_to_hash(&form128, &back128),
                            XXH3_STATUS_OK,
                            "canonical128 back status",
                            0U);
    (void)test_check_hash128(back128, hash, "canonical128 round trip", 0U);
}

/**
 * @brief Check that derived secrets reproduce the seeded long hashes.
 *
 * @param[in] p_input Input pattern; all of it is hashed (long input).
 */
static void check_derived_secret (xxh3_byte_t const * p_input)
{
    static xxh3_u64_t const g_seeds[] = {
        0U, 1U, 0x123456789ABCDEF0U, 0xFFFFFFFFFFFFFFFFU
    };
    size_t const count = sizeof(g_seeds) / sizeof(g_seeds[0U]);

    for (size_t index = 0U; index < count; index++)
    {
        xxh3_secret_t  secret    = { { 0 } };
        xxh3_u64_t     seeded64  = 0U;
        xxh3_u64_t     keyed64   = 1U;
        xxh3_hash128_t seeded128 = { 0U, 0U };
        xxh3_hash128_t keyed128  = { 1U, 1U };

        (void)test_check_status(xxh3_derive_secret(g_seeds[index], &secret),
                                XXH3_STATUS_OK,
                                "derive status",
                                index);
        (void)xxh3_hash64_seeded(
            p_input, TEST_GOLDEN_INPUT_SIZE, g_seeds[index], &seeded64);
        (void)xxh3_hash64_secret(p_input,
                                 TEST_GOLDEN_INPUT_SIZE,
                                 secret.bytes,
                                 sizeof(secret.bytes),
                                 &keyed64);
        (void)xxh3_hash128_seeded(
            p_input, TEST_GOLDEN_INPUT_SIZE, g_seeds[index], &seeded128);
        (void)xxh3_hash128_secret(p_input,
                                  TEST_GOLDEN_INPUT_SIZE,
                                  secret.bytes,
                                  sizeof(secret.bytes),
                                  &keyed128);
        (void)test_check_u64(keyed64, seeded64, "derived secret 64", index);
        (void)test_check_hash128(
            keyed128, seeded128, "derived secret 128", index);
    }
}

/*** end of file ***/

