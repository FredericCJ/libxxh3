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
 * @brief C++ usage example: one-shot and streaming hashing.
 *
 * @details Usage: example_main
 *
 * The C++17 counterpart of example/example_main.c. It hashes the five
 * octets of the ASCII word "hello" in one call and in two streamed pieces,
 * prints both hashes in canonical (big-endian) form, and checks them
 * against the values published for this input. It exits with EXIT_SUCCESS
 * only when every result matches.
 *
 * The functions of the library have C linkage and report failures through
 * xxh3_status_t; this program turns a failed status into an exception.
 */

#include <libxxh3/xxh3.h>
#include <libxxh3/xxh3_backend.h>
#include <libxxh3/xxh3_stream.h>

#include <algorithm>
#include <array>
#include <cstddef>
#include <cstdlib>
#include <exception>
#include <iomanip>
#include <iostream>
#include <iterator>
#include <sstream>
#include <stdexcept>
#include <string>

namespace
{

/** Number of octets passed to the first streaming update. */
constexpr std::size_t g_first_piece = 2U;

/**
 * The ASCII octets of "hello", written as numbers so that the result does
 * not depend on the execution character set.
 */
constexpr std::array<xxh3_byte_t, 5U> g_message{
    0x68U, 0x65U, 0x6CU, 0x6CU, 0x6FU
};

/** Canonical form of the XXH3-64 hash of the message. */
constexpr std::array<xxh3_byte_t, XXH3_CANONICAL64_SIZE> g_expected64{
    0x95U, 0x55U, 0xE8U, 0x55U, 0x5CU, 0x62U, 0xDCU, 0xFDU
};

/** Canonical form of the XXH3-128 hash of the message. */
constexpr std::array<xxh3_byte_t, XXH3_CANONICAL128_SIZE> g_expected128{
    0xB5U, 0xE9U, 0xC1U, 0xADU, 0x07U, 0x1BU, 0x3EU, 0x7FU,
    0xC7U, 0x79U, 0xCFU, 0xAAU, 0x5EU, 0x52U, 0x38U, 0x18U
};

/** Both hashes of a message, in canonical form. */
struct digests_t
{
    xxh3_canonical64_t  form64;  /**< XXH3-64. */
    xxh3_canonical128_t form128; /**< XXH3-128. */
};

/**
 * @brief Throw when a call of the library failed.
 *
 * @param[in] status Status that the call returned.
 * @param[in] p_call Name of the call.
 */
void require (xxh3_status_t status, char const * p_call)
{
    if (XXH3_STATUS_OK != status)
    {
        throw std::runtime_error{ std::string{ p_call }
                                  + " failed: " + xxh3_status_name(status) };
    }
}

/**
 * @brief Hash the message in one call per width.
 *
 * @return The canonical forms of both hashes.
 */
digests_t hash_in_one_call ()
{
    // [one_shot]
    xxh3_u64_t     hash64  = 0U;
    xxh3_hash128_t hash128 = {};
    digests_t      digests = {};

    require(xxh3_hash64(g_message.data(), g_message.size(), &hash64),
            "xxh3_hash64");
    require(xxh3_hash128(g_message.data(), g_message.size(), &hash128),
            "xxh3_hash128");
    require(xxh3_canonical64_from_hash(hash64, &digests.form64),
            "xxh3_canonical64_from_hash");
    require(xxh3_canonical128_from_hash(hash128, &digests.form128),
            "xxh3_canonical128_from_hash");
    // [one_shot]

    return digests;
}

/**
 * @brief Hash the message in two streamed pieces.
 *
 * @return The canonical forms of both hashes.
 */
digests_t hash_in_pieces ()
{
    xxh3_stream_t  stream  = {};
    xxh3_u64_t     hash64  = 0U;
    xxh3_hash128_t hash128 = {};
    digests_t      digests = {};

    require(xxh3_stream_init(&stream), "xxh3_stream_init");
    require(xxh3_stream_update(&stream, g_message.data(), g_first_piece),
            "xxh3_stream_update");
    require(xxh3_stream_update(&stream,
                               std::next(g_message.data(), g_first_piece),
                               g_message.size() - g_first_piece),
            "xxh3_stream_update");
    require(xxh3_stream_digest64(&stream, &hash64), "xxh3_stream_digest64");
    require(xxh3_stream_digest128(&stream, &hash128), "xxh3_stream_digest128");
    require(xxh3_canonical64_from_hash(hash64, &digests.form64),
            "xxh3_canonical64_from_hash");
    require(xxh3_canonical128_from_hash(hash128, &digests.form128),
            "xxh3_canonical128_from_hash");

    return digests;
}

/**
 * @brief Write octets in hexadecimal.
 *
 * @param[in] p_first First octet.
 * @param[in] p_last  End of the octets.
 *
 * @return Two lowercase digits per octet.
 */
std::string hex (xxh3_byte_t const * p_first, xxh3_byte_t const * p_last)
{
    std::ostringstream text;

    text << std::hex << std::setfill('0');
    std::for_each(
        p_first,
        p_last,
        [&text] (xxh3_byte_t octet)
        { text << std::setw(2) << static_cast<unsigned int>(octet); });

    return text.str();
}

/**
 * @brief Compare a 64-bit canonical form with expected octets.
 *
 * @param[in] form     Canonical form.
 * @param[in] expected Expected octets.
 *
 * @return true when they are equal.
 */
bool matches (xxh3_canonical64_t const &                             form,
              std::array<xxh3_byte_t, XXH3_CANONICAL64_SIZE> const & expected)
{
    return std::equal(
        std::begin(form.bytes), std::end(form.bytes), expected.begin());
}

/**
 * @brief Compare a 128-bit canonical form with expected octets.
 *
 * @param[in] form     Canonical form.
 * @param[in] expected Expected octets.
 *
 * @return true when they are equal.
 */
bool matches (xxh3_canonical128_t const &                             form,
              std::array<xxh3_byte_t, XXH3_CANONICAL128_SIZE> const & expected)
{
    return std::equal(
        std::begin(form.bytes), std::end(form.bytes), expected.begin());
}

} // namespace

/**
 * @brief Hash a message in one call and in pieces, print the canonical
 *        forms and check them against the known results.
 *
 * @return EXIT_SUCCESS when every result matches, else EXIT_FAILURE.
 */
int main ()
{
    int status = EXIT_FAILURE;

    try
    {
        std::cout << "libxxh3 " << xxh3_version_string()
                  << ", backend for long inputs: "
                  << xxh3_backend_name(xxh3_backend_active()) << '\n';

        digests_t const one_shot = hash_in_one_call();
        digests_t const pieces   = hash_in_pieces();

        std::cout << "XXH3-64 : "
                  << hex(std::begin(one_shot.form64.bytes),
                         std::end(one_shot.form64.bytes))
                  << '\n'
                  << "XXH3-128: "
                  << hex(std::begin(one_shot.form128.bytes),
                         std::end(one_shot.form128.bytes))
                  << '\n';

        bool const b_match = matches(one_shot.form64, g_expected64)
                             && matches(one_shot.form128, g_expected128)
                             && matches(pieces.form64, g_expected64)
                             && matches(pieces.form128, g_expected128);

        std::cout << (b_match ? "results match" : "MISMATCH") << '\n';
        status = b_match ? EXIT_SUCCESS : EXIT_FAILURE;
    }
    catch (std::exception const & error)
    {
        std::cerr << "example: " << error.what() << '\n';
    }

    return status;
}

/*** end of file ***/

