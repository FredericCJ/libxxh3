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
 * @brief Contract test of the public interface.
 *
 * @details Usage: api_main
 *
 * Checks every documented status code, the precedence of pointer errors
 * over secret errors, that outputs are written only on success, that a
 * null input is accepted exactly when its length is zero, that streams
 * reject use before initialization and every kind of corruption that
 * could lead to an out-of-bounds access, that a failed initialization
 * leaves a stream unchanged, and the names and version queries.
 *
 * Deviation DEV-07: host program; it builds invalid enumeration values
 * and corrupts stream members on purpose.
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"
#include "test_support.h"

/** Value written to outputs before a call that must not modify them. */
#define API_SENTINEL (0xA5A5A5A5A5A5A5A5U)

/** Size of the test input; long enough for the long-input algorithm. */
#define API_INPUT_SIZE (1000U)

/** A secret one octet too short. */
#define API_SHORT_SECRET (XXH3_MIN_SECRET_SIZE - 1U)

static void check_one_shot64 (xxh3_byte_t const * p_input,
                              xxh3_byte_t const * p_secret);
static void check_one_shot128 (xxh3_byte_t const * p_input,
                               xxh3_byte_t const * p_secret);
static void check_null_input (xxh3_byte_t const * p_secret);
static void check_helpers (void);
static void check_stream_arguments (xxh3_byte_t const * p_input,
                                    xxh3_byte_t const * p_secret);
static void check_stream_state (xxh3_byte_t const * p_input);
static void check_corruption (xxh3_stream_t const * p_valid, size_t item);
static void check_names (void);
static bool streams_equal (xxh3_stream_t const * p_left,
                           xxh3_stream_t const * p_right);

/**
 * @brief Check the status codes and the output guarantees of every
 *        function of the interface.
 *
 * @return EXIT_SUCCESS when every check passes, else EXIT_FAILURE.
 */
int main (void)
{
    xxh3_byte_t   input[API_INPUT_SIZE]            = { 0 };
    xxh3_byte_t   secret[XXH3_DEFAULT_SECRET_SIZE] = { 0 };
    test_random_t random                           = { 0 };

    test_random_init(&random, 1U);
    test_random_fill(&random, input, sizeof(input));
    test_random_fill(&random, secret, sizeof(secret));

    check_one_shot64(input, secret);
    check_one_shot128(input, secret);
    check_null_input(secret);
    check_helpers();
    check_stream_arguments(input, secret);
    check_stream_state(input);
    check_names();

    return test_finish("api");
}

/**
 * @brief Argument errors of the 64-bit one-shot functions.
 *
 * @param[in] p_input  #API_INPUT_SIZE input octets.
 * @param[in] p_secret #XXH3_DEFAULT_SECRET_SIZE secret octets.
 */
static void check_one_shot64 (xxh3_byte_t const * p_input,
                              xxh3_byte_t const * p_secret)
{
    xxh3_u64_t hash = API_SENTINEL;

    (void)test_check_status(xxh3_hash64(p_input, 1U, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "hash64 out",
                            0U);
    (void)test_check_status(xxh3_hash64(NULL, 1U, &hash),
                            XXH3_STATUS_NULL_POINTER,
                            "hash64 in",
                            0U);
    (void)test_check_status(xxh3_hash64_seeded(NULL, 1U, 1U, &hash),
                            XXH3_STATUS_NULL_POINTER,
                            "seeded64 in",
                            0U);
    (void)test_check_status(xxh3_hash64_seeded(p_input, 1U, 1U, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "seeded64 out",
                            0U);
    (void)test_check_status(
        xxh3_hash64_secret(p_input, 1U, NULL, XXH3_MIN_SECRET_SIZE, &hash),
        XXH3_STATUS_NULL_POINTER,
        "secret64 secret",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret(p_input, 1U, p_secret, API_SHORT_SECRET, &hash),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "secret64 size",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret(p_input, 1U, p_secret, API_SHORT_SECRET, NULL),
        XXH3_STATUS_NULL_POINTER,
        "secret64 precedence",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret_seeded(
            p_input, 1U, p_secret, API_SHORT_SECRET, 1U, &hash),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "combined64 size short",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret_seeded(
            NULL, 1U, p_secret, XXH3_MIN_SECRET_SIZE, 1U, &hash),
        XXH3_STATUS_NULL_POINTER,
        "combined64 in",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret_seeded(
            p_input, 1U, NULL, XXH3_MIN_SECRET_SIZE, 1U, &hash),
        XXH3_STATUS_NULL_POINTER,
        "combined64 secret",
        0U);
    (void)test_check_u64(hash, API_SENTINEL, "hash64 untouched", 0U);

    /* The minimum secret size is accepted, for short and long input. */
    (void)test_check_status(
        xxh3_hash64_secret(p_input, 1U, p_secret, XXH3_MIN_SECRET_SIZE, &hash),
        XXH3_STATUS_OK,
        "secret64 minimum",
        0U);
    (void)test_check_status(
        xxh3_hash64_secret_seeded(
            p_input, API_INPUT_SIZE, p_secret, XXH3_MIN_SECRET_SIZE, 1U, &hash),
        XXH3_STATUS_OK,
        "combined64 minimum",
        0U);
}

/**
 * @brief Argument errors of the 128-bit one-shot functions.
 *
 * @param[in] p_input  #API_INPUT_SIZE input octets.
 * @param[in] p_secret #XXH3_DEFAULT_SECRET_SIZE secret octets.
 */
static void check_one_shot128 (xxh3_byte_t const * p_input,
                               xxh3_byte_t const * p_secret)
{
    xxh3_hash128_t       hash     = { API_SENTINEL, API_SENTINEL };
    xxh3_hash128_t const sentinel = { API_SENTINEL, API_SENTINEL };

    (void)test_check_status(xxh3_hash128(p_input, 1U, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "hash128 out",
                            0U);
    (void)test_check_status(xxh3_hash128(NULL, 1U, &hash),
                            XXH3_STATUS_NULL_POINTER,
                            "hash128 in",
                            0U);
    (void)test_check_status(xxh3_hash128_seeded(NULL, 1U, 1U, &hash),
                            XXH3_STATUS_NULL_POINTER,
                            "seeded128 in",
                            0U);
    (void)test_check_status(xxh3_hash128_seeded(p_input, 1U, 1U, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "seeded128 out",
                            0U);
    (void)test_check_status(
        xxh3_hash128_secret(p_input, 1U, NULL, XXH3_MIN_SECRET_SIZE, &hash),
        XXH3_STATUS_NULL_POINTER,
        "secret128 secret",
        0U);
    (void)test_check_status(
        xxh3_hash128_secret(p_input, 1U, p_secret, API_SHORT_SECRET, &hash),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "secret128 size",
        0U);
    (void)test_check_status(
        xxh3_hash128_secret(p_input, 1U, p_secret, API_SHORT_SECRET, NULL),
        XXH3_STATUS_NULL_POINTER,
        "secret128 precedence",
        0U);
    (void)test_check_status(
        xxh3_hash128_secret_seeded(
            p_input, 1U, p_secret, API_SHORT_SECRET, 1U, &hash),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "combined128 size short",
        0U);
    (void)test_check_status(
        xxh3_hash128_secret_seeded(
            p_input, 1U, p_secret, XXH3_MIN_SECRET_SIZE, 1U, NULL),
        XXH3_STATUS_NULL_POINTER,
        "combined128 out",
        0U);
    (void)test_check_hash128(hash, sentinel, "hash128 untouched", 0U);

    (void)test_check_status(
        xxh3_hash128_secret_seeded(
            p_input, API_INPUT_SIZE, p_secret, XXH3_MIN_SECRET_SIZE, 1U, &hash),
        XXH3_STATUS_OK,
        "combined128 minimum",
        0U);
}

/**
 * @brief A null input is valid with length 0 and hashes the empty input.
 *
 * @param[in] p_secret #XXH3_DEFAULT_SECRET_SIZE secret octets.
 */
static void check_null_input (xxh3_byte_t const * p_secret)
{
    xxh3_byte_t const empty[1U]   = { 0 };
    xxh3_u64_t        from_null   = 0U;
    xxh3_u64_t        from_buffer = 1U;
    xxh3_hash128_t    null128     = { 0U, 0U };
    xxh3_hash128_t    buffer128   = { 1U, 1U };

    (void)test_check_status(
        xxh3_hash64(NULL, 0U, &from_null), XXH3_STATUS_OK, "hash64 empty", 0U);
    (void)test_check_status(xxh3_hash64(empty, 0U, &from_buffer),
                            XXH3_STATUS_OK,
                            "hash64 empty buffer",
                            0U);
    (void)test_check_u64(from_null, from_buffer, "hash64 empty equal", 0U);

    (void)test_check_status(
        xxh3_hash128_secret_seeded(
            NULL, 0U, p_secret, XXH3_MIN_SECRET_SIZE, 7U, &null128),
        XXH3_STATUS_OK,
        "combined128 empty",
        0U);
    (void)test_check_status(xxh3_hash128_seeded(empty, 0U, 7U, &buffer128),
                            XXH3_STATUS_OK,
                            "seeded128 empty buffer",
                            0U);
    (void)test_check_hash128(null128, buffer128, "combined128 empty", 0U);
}

/**
 * @brief Argument errors of secret derivation and canonical forms.
 */
static void check_helpers (void)
{
    xxh3_canonical64_t   form64   = { { 0 } };
    xxh3_canonical128_t  form128  = { { 0 } };
    xxh3_u64_t           hash64   = API_SENTINEL;
    xxh3_hash128_t       hash128  = { API_SENTINEL, API_SENTINEL };
    xxh3_hash128_t const sentinel = { API_SENTINEL, API_SENTINEL };

    (void)test_check_status(
        xxh3_derive_secret(1U, NULL), XXH3_STATUS_NULL_POINTER, "derive", 0U);
    (void)test_check_status(xxh3_canonical64_from_hash(1U, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical64 out",
                            0U);
    (void)test_check_status(xxh3_canonical64_to_hash(NULL, &hash64),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical64 in",
                            0U);
    (void)test_check_status(xxh3_canonical64_to_hash(&form64, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical64 back",
                            0U);
    (void)test_check_status(xxh3_canonical128_from_hash(sentinel, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical128 out",
                            0U);
    (void)test_check_status(xxh3_canonical128_to_hash(NULL, &hash128),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical128 in",
                            0U);
    (void)test_check_status(xxh3_canonical128_to_hash(&form128, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "canonical128 back",
                            0U);
    (void)test_check_u64(hash64, API_SENTINEL, "canonical64 untouched", 0U);
    (void)test_check_hash128(hash128, sentinel, "canonical128 untouched", 0U);
}

/**
 * @brief Argument errors of the stream functions.
 *
 * @param[in] p_input  #API_INPUT_SIZE input octets.
 * @param[in] p_secret #XXH3_DEFAULT_SECRET_SIZE secret octets.
 */
static void check_stream_arguments (xxh3_byte_t const * p_input,
                                    xxh3_byte_t const * p_secret)
{
    xxh3_stream_t  stream;
    xxh3_stream_t  before;
    xxh3_u64_t     hash64  = API_SENTINEL;
    xxh3_hash128_t hash128 = { API_SENTINEL, API_SENTINEL };

    (void)test_check_status(
        xxh3_stream_init(NULL), XXH3_STATUS_NULL_POINTER, "init", 0U);
    (void)test_check_status(xxh3_stream_init_seeded(NULL, 1U),
                            XXH3_STATUS_NULL_POINTER,
                            "init seeded",
                            0U);
    (void)test_check_status(
        xxh3_stream_init_secret(NULL, p_secret, XXH3_MIN_SECRET_SIZE),
        XXH3_STATUS_NULL_POINTER,
        "init secret stream",
        0U);
    (void)test_check_status(
        xxh3_stream_init_secret_seeded(NULL, p_secret, API_SHORT_SECRET, 1U),
        XXH3_STATUS_NULL_POINTER,
        "init combined precedence",
        0U);

    /* A failed initialization leaves a valid stream unchanged. */
    (void)test_check_status(xxh3_stream_init_seeded(&stream, 5U),
                            XXH3_STATUS_OK,
                            "init seeded",
                            1U);
    (void)test_check_status(xxh3_stream_update(&stream, p_input, 300U),
                            XXH3_STATUS_OK,
                            "update",
                            1U);
    before = stream;
    (void)test_check_status(
        xxh3_stream_init_secret(&stream, NULL, XXH3_MIN_SECRET_SIZE),
        XXH3_STATUS_NULL_POINTER,
        "init secret null",
        1U);
    (void)test_check_status(
        xxh3_stream_init_secret(&stream, p_secret, API_SHORT_SECRET),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "init secret short",
        1U);
    (void)test_check_status(
        xxh3_stream_init_secret_seeded(&stream, p_secret, API_SHORT_SECRET, 1U),
        XXH3_STATUS_SECRET_TOO_SHORT,
        "init combined short",
        1U);
    (void)test_check(streams_equal(&before, &stream), "stream unchanged", 1U);

    (void)test_check_status(xxh3_stream_update(NULL, p_input, 1U),
                            XXH3_STATUS_NULL_POINTER,
                            "update stream",
                            2U);
    (void)test_check_status(xxh3_stream_update(&stream, NULL, 1U),
                            XXH3_STATUS_NULL_POINTER,
                            "update data",
                            2U);
    (void)test_check_status(xxh3_stream_update(&stream, NULL, 0U),
                            XXH3_STATUS_OK,
                            "update empty",
                            2U);
    (void)test_check(streams_equal(&before, &stream),
                     "stream unchanged by empty update",
                     2U);

    (void)test_check_status(xxh3_stream_digest64(NULL, &hash64),
                            XXH3_STATUS_NULL_POINTER,
                            "digest64 stream",
                            3U);
    (void)test_check_status(xxh3_stream_digest64(&stream, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "digest64 out",
                            3U);
    (void)test_check_status(xxh3_stream_digest128(NULL, &hash128),
                            XXH3_STATUS_NULL_POINTER,
                            "digest128 stream",
                            3U);
    (void)test_check_status(xxh3_stream_digest128(&stream, NULL),
                            XXH3_STATUS_NULL_POINTER,
                            "digest128 out",
                            3U);
    (void)test_check_u64(hash64, API_SENTINEL, "digest64 untouched", 3U);
}

/**
 * @brief Uninitialized and corrupted streams are rejected.
 *
 * @param[in] p_input #API_INPUT_SIZE input octets.
 */
static void check_stream_state (xxh3_byte_t const * p_input)
{
    xxh3_stream_t  stream;
    xxh3_stream_t  valid;
    xxh3_u64_t     hash64  = API_SENTINEL;
    xxh3_hash128_t hash128 = { API_SENTINEL, API_SENTINEL };

    /* A zero-filled object has never been initialized. */
    (void)memset(&stream, 0, sizeof(stream));
    (void)test_check_status(xxh3_stream_update(&stream, p_input, 1U),
                            XXH3_STATUS_INVALID_STATE,
                            "update zeroed",
                            0U);
    (void)test_check_status(xxh3_stream_update(&stream, NULL, 0U),
                            XXH3_STATUS_INVALID_STATE,
                            "empty zeroed",
                            0U);
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash64),
                            XXH3_STATUS_INVALID_STATE,
                            "digest64 zeroed",
                            0U);
    (void)test_check_status(xxh3_stream_digest128(&stream, &hash128),
                            XXH3_STATUS_INVALID_STATE,
                            "digest128 zeroed",
                            0U);
    (void)test_check_u64(hash64, API_SENTINEL, "digest64 untouched", 0U);

    /* Corruptions of a short-mode and of a long-mode stream. */
    (void)test_check_status(
        xxh3_stream_init(&valid), XXH3_STATUS_OK, "init", 1U);
    (void)test_check_status(xxh3_stream_update(&valid, p_input, 100U),
                            XXH3_STATUS_OK,
                            "short update",
                            1U);
    check_corruption(&valid, 10U);
    (void)test_check_status(xxh3_stream_update(&valid, p_input, 500U),
                            XXH3_STATUS_OK,
                            "long update",
                            2U);
    check_corruption(&valid, 20U);
}

/**
 * @brief Corrupt one member at a time and expect rejection.
 *
 * @param[in] p_valid A valid stream.
 * @param[in] item    Base case number.
 */
static void check_corruption (xxh3_stream_t const * p_valid, size_t item)
{
    xxh3_stream_t stream = *p_valid;
    xxh3_u64_t    hash   = 0U;

    (void)test_check_status(
        xxh3_stream_digest64(&stream, &hash), XXH3_STATUS_OK, "valid", item);

    stream = *p_valid;
    stream.marker ^= 1U;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "marker",
                            item + 1U);

    stream             = *p_valid;
    stream.secret_size = API_SHORT_SECRET;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "secret size",
                            item + 2U);

    stream              = *p_valid;
    stream.short_length = XXH3_SHORT_INPUT_MAX + 1U;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "short length",
                            item + 3U);

    stream                = *p_valid;
    stream.pending_length = XXH3_STRIPE_SIZE + 1U;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "pending length",
                            item + 4U);

    stream              = *p_valid;
    stream.stripe_index = (XXH3_DEFAULT_SECRET_SIZE - XXH3_STRIPE_SIZE) / 8U;
    (void)test_check_status(xxh3_stream_update(&stream, &hash, 1U),
                            XXH3_STATUS_INVALID_STATE,
                            "stripe index",
                            item + 5U);

    stream                = *p_valid;
    stream.b_short_secret = true;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "short secret",
                            item + 6U);

    /* Mode flip: a short stream with no pending octet claims long mode,
     * a long stream claims short mode with pending octets. */
    stream             = *p_valid;
    stream.b_long_mode = !stream.b_long_mode;
    (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                            XXH3_STATUS_INVALID_STATE,
                            "mode",
                            item + 7U);

    stream = *p_valid;
    stream.total_length += 1U;
    if (!stream.b_long_mode)
    {
        (void)test_check_status(xxh3_stream_digest64(&stream, &hash),
                                XXH3_STATUS_INVALID_STATE,
                                "total length",
                                item + 8U);
    }
}

/**
 * @brief Status and backend names, and the version queries.
 */
static void check_names (void)
{
    /* Invalid enumeration values on purpose (DEV-07). */
    /* NOLINTNEXTLINE(clang-analyzer-optin.core.EnumCastOutOfRange) */
    xxh3_status_t const bad_status = (xxh3_status_t)99;
    /* NOLINTNEXTLINE(clang-analyzer-optin.core.EnumCastOutOfRange) */
    xxh3_backend_t const bad_backend = (xxh3_backend_t)-1;

    (void)test_check(0 == strcmp(xxh3_status_name(XXH3_STATUS_OK), "ok"),
                     "status name ok",
                     0U);
    (void)test_check(0
                         == strcmp(xxh3_status_name(XXH3_STATUS_INVALID_STATE),
                                   "invalid state"),
                     "status name last",
                     0U);
    (void)test_check(
        0 == strcmp(xxh3_status_name(bad_status), "unknown status"),
        "status name invalid",
        0U);
    (void)test_check(0 == strcmp(xxh3_backend_name(XXH3_BACKEND_RVV), "rvv"),
                     "backend name last",
                     0U);
    (void)test_check(0 == strcmp(xxh3_backend_name(bad_backend), "unknown"),
                     "backend name invalid",
                     0U);
    (void)test_check(
        xxh3_backend_is_available(XXH3_BACKEND_SCALAR), "scalar available", 0U);
    (void)test_check(
        !xxh3_backend_is_available(bad_backend), "invalid unavailable", 0U);
    (void)test_check(xxh3_backend_is_available(xxh3_backend_active()),
                     "active available",
                     0U);
    (void)test_check(
        XXH3_VERSION_NUMBER == xxh3_version_number(), "version", 0U);
    (void)test_check(0 == strcmp(xxh3_version_string(), XXH3_VERSION_STRING),
                     "version string",
                     0U);
}

/**
 * @brief Compare two streams member by member.
 *
 * @details Padding octets have unspecified values (CERT EXP42-C), so the
 * objects are not compared as a whole. Arrays of integers have no padding.
 *
 * @param[in] p_left  First stream.
 * @param[in] p_right Second stream.
 *
 * @return true when every member is equal.
 */
static bool streams_equal (xxh3_stream_t const * p_left,
                           xxh3_stream_t const * p_right)
{
    bool const b_scalars_equal =
        (p_left->total_length == p_right->total_length)
        && (p_left->seed == p_right->seed)
        && (p_left->marker == p_right->marker)
        && (p_left->p_secret == p_right->p_secret)
        && (p_left->secret_size == p_right->secret_size)
        && (p_left->stripe_index == p_right->stripe_index)
        && (p_left->short_length == p_right->short_length)
        && (p_left->pending_length == p_right->pending_length)
        && (p_left->b_long_mode == p_right->b_long_mode)
        && (p_left->b_short_secret == p_right->b_short_secret);
    bool const b_arrays_equal =
        (0 == memcmp(p_left->acc, p_right->acc, sizeof(p_left->acc)))
        && (0
            == memcmp(p_left->derived_secret,
                      p_right->derived_secret,
                      sizeof(p_left->derived_secret)))
        && (0
            == memcmp(p_left->short_data,
                      p_right->short_data,
                      sizeof(p_left->short_data)))
        && (0
            == memcmp(p_left->previous_stripe,
                      p_right->previous_stripe,
                      sizeof(p_left->previous_stripe)))
        && (0
            == memcmp(p_left->pending_stripe,
                      p_right->pending_stripe,
                      sizeof(p_left->pending_stripe)));

    return b_scalars_equal && b_arrays_equal;
}

/*** end of file ***/

