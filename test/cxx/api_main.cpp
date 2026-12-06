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
 * @brief Contract of the public interface through its C++ view.
 *
 * @details A C++17 consumer: it includes the public headers as C++, where
 * xxh3_u64_t is std::uint64_t, and links the library that a C23 compiler
 * built, where it is unsigned _BitInt(64). Seeds, hashes and statuses
 * therefore cross the language boundary by value in both directions.
 *
 * For every golden vector, which the C test support module holds, it
 * checks both widths in one call and by streaming in two pieces. It then
 * checks properties that need no vector: a seeded hash of a long input
 * equals the hash with the secret derived from that seed, canonical forms
 * round trip, a copied stream goes on independently, and null pointers
 * are reported. It ends with the names and the version of the library.
 *
 * Deviation DEV-07: host program; it uses the hosted standard library.
 */

#include <libxxh3/xxh3.h>
#include <libxxh3/xxh3_backend.h>
#include <libxxh3/xxh3_stream.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <string_view>
#include <type_traits>

#include "golden_vectors.h"
#include "test_support.h"

// The C++ view: exact-width integers, and objects that C++ may copy.
static_assert(std::is_same_v<xxh3_u32_t, std::uint32_t>);
static_assert(std::is_same_v<xxh3_u64_t, std::uint64_t>);
static_assert(std::is_standard_layout_v<xxh3_stream_t>);
static_assert(std::is_trivially_copyable_v<xxh3_stream_t>);
static_assert(std::is_trivially_copyable_v<xxh3_hash128_t>);
static_assert(std::is_trivially_copyable_v<xxh3_secret_t>);

namespace
{

/** Input pattern of the golden vectors. */
using input_t = std::array<xxh3_byte_t, TEST_GOLDEN_INPUT_SIZE>;

/** Length of the long input: beyond the short-input limit. */
constexpr std::size_t g_long_length = 1024U;

/** Seed of the property checks; its high bit is set. */
constexpr xxh3_u64_t g_seed = 0x9E3779B97F4A7C15U;

static_assert(g_long_length > XXH3_SHORT_INPUT_MAX);
static_assert(g_long_length <= TEST_GOLDEN_INPUT_SIZE);
static_assert((g_seed >> 63U) == 1U);

/** A status code and its expected name. */
struct status_name_t
{
    xxh3_status_t    status; /**< Status code. */
    std::string_view name;   /**< Expected xxh3_status_name(). */
};

/** Every status code and its name. */
constexpr std::array<status_name_t, 4U> g_status_names{
    { { XXH3_STATUS_OK, "ok" },
      { XXH3_STATUS_NULL_POINTER, "null pointer" },
      { XXH3_STATUS_SECRET_TOO_SHORT, "secret too short" },
      { XXH3_STATUS_INVALID_STATE, "invalid state" } }
};

/**
 * @brief Address of an octet of the input pattern.
 *
 * @param[in] input  Input pattern.
 * @param[in] offset Offset of the octet, at most the size of the pattern.
 *
 * @return The address.
 */
xxh3_byte_t const * octet (input_t const & input, std::size_t offset)
{
    return std::next(input.data(), static_cast<std::ptrdiff_t>(offset));
}

/**
 * @brief Hash a vector's input in one call per width, with its variant.
 *
 * @param[in]  vector   Golden vector.
 * @param[in]  input    Input pattern.
 * @param[in]  p_secret Secret pattern at its offset.
 * @param[out] hash64   Receives the 64-bit hash.
 * @param[out] hash128  Receives the 128-bit hash.
 *
 * @return true when both calls succeeded.
 */
bool hash_one_shot (golden_vector_t const & vector,
                    input_t const &         input,
                    xxh3_byte_t const *     p_secret,
                    xxh3_u64_t &            hash64,
                    xxh3_hash128_t &        hash128)
{
    void const * const p_data    = octet(input, vector.data_offset);
    std::size_t const  length    = vector.length;
    std::size_t const  size      = vector.secret_size;
    xxh3_status_t      status64  = XXH3_STATUS_INVALID_STATE;
    xxh3_status_t      status128 = XXH3_STATUS_INVALID_STATE;

    switch (vector.mode)
    {
        case GOLDEN_MODE_DEFAULT:
            status64  = xxh3_hash64(p_data, length, &hash64);
            status128 = xxh3_hash128(p_data, length, &hash128);
            break;
        case GOLDEN_MODE_SEEDED:
            status64 = xxh3_hash64_seeded(p_data, length, vector.seed, &hash64);
            status128 =
                xxh3_hash128_seeded(p_data, length, vector.seed, &hash128);
            break;
        case GOLDEN_MODE_SECRET:
            status64 =
                xxh3_hash64_secret(p_data, length, p_secret, size, &hash64);
            status128 =
                xxh3_hash128_secret(p_data, length, p_secret, size, &hash128);
            break;
        case GOLDEN_MODE_COMBINED:
            status64 = xxh3_hash64_secret_seeded(
                p_data, length, p_secret, size, vector.seed, &hash64);
            status128 = xxh3_hash128_secret_seeded(
                p_data, length, p_secret, size, vector.seed, &hash128);
            break;
        default:
            // An unknown variant leaves both statuses failed.
            break;
    }

    return (XXH3_STATUS_OK == status64) && (XXH3_STATUS_OK == status128);
}

/**
 * @brief Initialize a stream for a vector's variant.
 *
 * @param[out] stream   Stream.
 * @param[in]  vector   Golden vector.
 * @param[in]  p_secret Secret pattern at its offset.
 *
 * @return true when the initialization succeeded.
 */
bool init_stream (xxh3_stream_t &         stream,
                  golden_vector_t const & vector,
                  xxh3_byte_t const *     p_secret)
{
    std::size_t const size   = vector.secret_size;
    xxh3_status_t     status = XXH3_STATUS_INVALID_STATE;

    switch (vector.mode)
    {
        case GOLDEN_MODE_DEFAULT:
            status = xxh3_stream_init(&stream);
            break;
        case GOLDEN_MODE_SEEDED:
            status = xxh3_stream_init_seeded(&stream, vector.seed);
            break;
        case GOLDEN_MODE_SECRET:
            status = xxh3_stream_init_secret(&stream, p_secret, size);
            break;
        case GOLDEN_MODE_COMBINED:
            status = xxh3_stream_init_secret_seeded(
                &stream, p_secret, size, vector.seed);
            break;
        default:
            // An unknown variant leaves the status failed.
            break;
    }

    return XXH3_STATUS_OK == status;
}

/**
 * @brief Check one golden vector in one call and by streaming.
 *
 * @param[in] index    Vector index.
 * @param[in] input    Input pattern.
 * @param[in] p_secret Secret pattern at its offset.
 */
void check_vector (std::size_t         index,
                   input_t const &     input,
                   xxh3_byte_t const * p_secret)
{
    golden_vector_t const & vector  = *golden_vector_get(index);
    xxh3_u64_t              hash64  = 0U;
    xxh3_hash128_t          hash128 = {};
    xxh3_stream_t           stream  = {};
    std::size_t const       half    = vector.length / 2U;
    void const * const      p_data  = octet(input, vector.data_offset);
    void const * const      p_rest  = octet(input, vector.data_offset + half);

    test_check(hash_one_shot(vector, input, p_secret, hash64, hash128),
               "one-shot status",
               index);
    test_check_u64(hash64, vector.hash64, "one-shot 64", index);
    test_check_hash128(hash128, vector.hash128, "one-shot 128", index);

    hash64  = 0U;
    hash128 = {};
    bool const b_streamed =
        init_stream(stream, vector, p_secret)
        && (XXH3_STATUS_OK == xxh3_stream_update(&stream, p_data, half))
        && (XXH3_STATUS_OK
            == xxh3_stream_update(&stream, p_rest, vector.length - half))
        && (XXH3_STATUS_OK == xxh3_stream_digest64(&stream, &hash64))
        && (XXH3_STATUS_OK == xxh3_stream_digest128(&stream, &hash128));
    test_check(b_streamed, "streaming status", index);
    test_check_u64(hash64, vector.hash64, "streaming 64", index);
    test_check_hash128(hash128, vector.hash128, "streaming 128", index);
}

/**
 * @brief A seeded hash of a long input uses the secret derived from the
 * seed.
 *
 * @param[in] input Input pattern.
 */
void check_derived_secret (input_t const & input)
{
    xxh3_secret_t  secret     = {};
    xxh3_u64_t     seeded     = 0U;
    xxh3_u64_t     derived    = 1U;
    xxh3_hash128_t seeded128  = {};
    xxh3_hash128_t derived128 = { 1U, 1U };

    bool const b_called =
        (XXH3_STATUS_OK == xxh3_derive_secret(g_seed, &secret))
        && (XXH3_STATUS_OK
            == xxh3_hash64_seeded(input.data(), g_long_length, g_seed, &seeded))
        && (XXH3_STATUS_OK
            == xxh3_hash64_secret(input.data(),
                                  g_long_length,
                                  std::data(secret.bytes),
                                  std::size(secret.bytes),
                                  &derived))
        && (XXH3_STATUS_OK
            == xxh3_hash128_seeded(
                input.data(), g_long_length, g_seed, &seeded128))
        && (XXH3_STATUS_OK
            == xxh3_hash128_secret(input.data(),
                                   g_long_length,
                                   std::data(secret.bytes),
                                   std::size(secret.bytes),
                                   &derived128));
    test_check(b_called, "derived secret status", 0U);
    test_check_u64(derived, seeded, "derived secret 64", 0U);
    test_check_hash128(derived128, seeded128, "derived secret 128", 0U);
}

/**
 * @brief Canonical forms are big-endian and round trip.
 */
void check_canonical ()
{
    xxh3_u64_t const     hash64  = 0x0123456789ABCDEFU;
    xxh3_hash128_t const hash128 = { 0x8899AABBCCDDEEFFU, 0x0011223344556677U };
    xxh3_canonical64_t   canonical64  = {};
    xxh3_canonical128_t  canonical128 = {};
    xxh3_u64_t           back64       = 0U;
    xxh3_hash128_t       back128      = {};

    bool const b_called =
        (XXH3_STATUS_OK == xxh3_canonical64_from_hash(hash64, &canonical64))
        && (XXH3_STATUS_OK == xxh3_canonical64_to_hash(&canonical64, &back64))
        && (XXH3_STATUS_OK
            == xxh3_canonical128_from_hash(hash128, &canonical128))
        && (XXH3_STATUS_OK
            == xxh3_canonical128_to_hash(&canonical128, &back128));
    test_check(b_called, "canonical status", 0U);
    test_check(0x01U == canonical64.bytes[0U], "canonical64 order", 0U);
    test_check(0x00U == canonical128.bytes[0U], "canonical128 order", 0U);
    test_check(0xFFU == canonical128.bytes[XXH3_CANONICAL128_SIZE - 1U],
               "canonical128 order",
               1U);
    test_check_u64(back64, hash64, "canonical64 round trip", 0U);
    test_check_hash128(back128, hash128, "canonical128 round trip", 0U);
}

/**
 * @brief A stream copied by assignment goes on independently.
 *
 * @param[in] input Input pattern.
 */
void check_stream_copy (input_t const & input)
{
    xxh3_stream_t     stream   = {};
    xxh3_u64_t        expected = 0U;
    xxh3_u64_t        original = 1U;
    xxh3_u64_t        copied   = 2U;
    std::size_t const half     = g_long_length / 2U;

    bool const b_first =
        (XXH3_STATUS_OK
         == xxh3_hash64_seeded(input.data(), g_long_length, g_seed, &expected))
        && (XXH3_STATUS_OK == xxh3_stream_init_seeded(&stream, g_seed))
        && (XXH3_STATUS_OK == xxh3_stream_update(&stream, input.data(), half));

    // The copy and the original consume the second half separately.
    xxh3_stream_t copy = stream;
    bool const    b_second =
        (XXH3_STATUS_OK
         == xxh3_stream_update(&stream, octet(input, half), half))
        && (XXH3_STATUS_OK == xxh3_stream_digest64(&stream, &original))
        && (XXH3_STATUS_OK
            == xxh3_stream_update(&copy, octet(input, half), half))
        && (XXH3_STATUS_OK == xxh3_stream_digest64(&copy, &copied));
    test_check(b_first && b_second, "stream copy status", 0U);
    test_check_u64(original, expected, "stream original", 0U);
    test_check_u64(copied, expected, "stream copy", 0U);
}

/**
 * @brief A null pointer from C++ (nullptr) is a null pointer in C.
 *
 * @param[in] input Input pattern.
 */
void check_null_pointers (input_t const & input)
{
    xxh3_u64_t          hash     = 0U;
    xxh3_u64_t          expected = 1U;
    xxh3_stream_t const stream   = {};

    test_check_status(xxh3_hash64(nullptr, 0U, &hash),
                      XXH3_STATUS_OK,
                      "empty input without data",
                      0U);
    test_check_status(xxh3_hash64(input.data(), 0U, &expected),
                      XXH3_STATUS_OK,
                      "empty input",
                      0U);
    test_check_u64(hash, expected, "empty input without data", 0U);
    test_check_status(xxh3_hash64(input.data(), 1U, nullptr),
                      XXH3_STATUS_NULL_POINTER,
                      "null output",
                      0U);
    test_check_status(
        xxh3_stream_init(nullptr), XXH3_STATUS_NULL_POINTER, "null stream", 0U);
    test_check_status(xxh3_stream_digest64(&stream, &hash),
                      XXH3_STATUS_INVALID_STATE,
                      "uninitialized stream",
                      0U);
}

/**
 * @brief The names of the statuses and backends, and the version.
 */
void check_names_and_version ()
{
    std::size_t item = 0U;

    for (status_name_t const & entry : g_status_names)
    {
        test_check(
            entry.name == xxh3_status_name(entry.status), "status name", item);
        item++;
    }
    test_check(
        xxh3_backend_is_available(XXH3_BACKEND_SCALAR), "scalar backend", 0U);
    test_check(std::string_view{ "scalar" }
                   == xxh3_backend_name(XXH3_BACKEND_SCALAR),
               "backend name",
               0U);
    test_check(
        xxh3_backend_is_available(xxh3_backend_active()), "active backend", 0U);
    test_check(XXH3_VERSION_NUMBER == xxh3_version_number(), "version", 0U);
    test_check(std::string_view{ XXH3_VERSION_STRING } == xxh3_version_string(),
               "version string",
               0U);
}

} // namespace

/**
 * @brief Run every check of the C++ view.
 *
 * @return EXIT_SUCCESS when every check passed.
 */
int main ()
{
    input_t                                                 input  = {};
    std::array<xxh3_byte_t, TEST_GOLDEN_SECRET_BUFFER_SIZE> secret = {};

    test_golden_input(input.data());
    test_golden_secret(secret.data());
    xxh3_byte_t const * const p_secret =
        std::next(secret.data(), TEST_GOLDEN_SECRET_OFFSET);

    std::size_t const count = golden_vector_count();
    for (std::size_t index = 0U; index < count; index++)
    {
        check_vector(index, input, p_secret);
    }

    check_derived_secret(input);
    check_canonical();
    check_stream_copy(input);
    check_null_pointers(input);
    check_names_and_version();

    return test_finish("cxx_api");
}

/*** end of file ***/

