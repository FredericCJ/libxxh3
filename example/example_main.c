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
 * @brief Usage example: one-shot and streaming hashing.
 *
 * @details Usage: example_main
 *
 * Hashes the five octets of the ASCII word "hello" in one call and in two
 * streamed pieces, prints both hashes in canonical (big-endian) form, and
 * checks them against the values published for this input. The program
 * exits with EXIT_SUCCESS only when every result matches.
 *
 * Deviation DEV-07: host program; it uses stdio.
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"

/** Number of octets of the message. */
#define EXAMPLE_MESSAGE_SIZE (5U)

/** Number of octets passed to the first streaming update. */
#define EXAMPLE_FIRST_PIECE (2U)

/**
 * The ASCII octets of "hello", written as numbers so that the result
 * does not depend on the execution character set.
 */
static xxh3_byte_t const g_message[EXAMPLE_MESSAGE_SIZE] = {
    0x68U, 0x65U, 0x6CU, 0x6CU, 0x6FU
};

/** Canonical form of the XXH3-64 hash of the message. */
static xxh3_byte_t const g_expected64[XXH3_CANONICAL64_SIZE] = {
    0x95U, 0x55U, 0xE8U, 0x55U, 0x5CU, 0x62U, 0xDCU, 0xFDU
};

/** Canonical form of the XXH3-128 hash of the message. */
static xxh3_byte_t const g_expected128[XXH3_CANONICAL128_SIZE] = {
    0xB5U, 0xE9U, 0xC1U, 0xADU, 0x07U, 0x1BU, 0x3EU, 0x7FU,
    0xC7U, 0x79U, 0xCFU, 0xAAU, 0x5EU, 0x52U, 0x38U, 0x18U
};

static void print_octets (char const *        p_label,
                          xxh3_byte_t const * p_octets,
                          size_t              count);
static bool hash_in_one_call (xxh3_canonical64_t *  p_form64,
                              xxh3_canonical128_t * p_form128);
static bool hash_in_pieces (xxh3_canonical64_t *  p_form64,
                            xxh3_canonical128_t * p_form128);

/**
 * @brief Hash a message in one call and in pieces, print the canonical
 *        forms and check them against the known results.
 *
 * @return EXIT_SUCCESS when every result matches, else EXIT_FAILURE.
 */
int main (void)
{
    xxh3_canonical64_t  one_shot64  = { { 0 } };
    xxh3_canonical128_t one_shot128 = { { 0 } };
    xxh3_canonical64_t  stream64    = { { 0 } };
    xxh3_canonical128_t stream128   = { { 0 } };
    bool                b_success   = false;
    xxh3_u32_t const    version     = xxh3_version_number();

    /* The cast is lossless: unsigned int has at least 32 bits here. */
    (void)printf("libxxh3 %u, backend for long inputs: %s\n",
                 (unsigned int)version,
                 xxh3_backend_name(xxh3_backend_active()));

    if ((hash_in_one_call(&one_shot64, &one_shot128))
        && (hash_in_pieces(&stream64, &stream128)))
    {
        size_t const size64  = sizeof(one_shot64.bytes);
        size_t const size128 = sizeof(one_shot128.bytes);

        print_octets("XXH3-64 ", one_shot64.bytes, size64);
        print_octets("XXH3-128", one_shot128.bytes, size128);

        b_success =
            (0 == memcmp(one_shot64.bytes, g_expected64, size64))
            && (0 == memcmp(one_shot128.bytes, g_expected128, size128))
            && (0 == memcmp(stream64.bytes, one_shot64.bytes, size64))
            && (0 == memcmp(stream128.bytes, one_shot128.bytes, size128));
    }

    (void)printf("%s\n", b_success ? "results match" : "MISMATCH");

    return b_success ? EXIT_SUCCESS : EXIT_FAILURE;
}

/**
 * @brief Print octets in hexadecimal after a label.
 *
 * @param[in] p_label  Label.
 * @param[in] p_octets Octets.
 * @param[in] count    Number of octets.
 */
static void print_octets (char const *        p_label,
                          xxh3_byte_t const * p_octets,
                          size_t              count)
{
    (void)printf("%s: ", p_label);

    for (size_t index = 0U; index < count; index++)
    {
        /* An octet always fits the unsigned int that %02x expects. */
        (void)printf("%02x", (unsigned int)p_octets[index]);
    }

    (void)printf("\n");
}

/**
 * @brief Hash the message in one call per width.
 *
 * @param[out] p_form64  Receives the canonical 64-bit hash.
 * @param[out] p_form128 Receives the canonical 128-bit hash.
 *
 * @return true when every call succeeded.
 */
static bool hash_in_one_call (xxh3_canonical64_t *  p_form64,
                              xxh3_canonical128_t * p_form128)
{
    /* [one_shot] */
    xxh3_u64_t     hash64  = 0U;
    xxh3_hash128_t hash128 = { 0U, 0U };
    xxh3_status_t  status  = xxh3_hash64(g_message, sizeof(g_message), &hash64);

    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_hash128(g_message, sizeof(g_message), &hash128);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_canonical64_from_hash(hash64, p_form64);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_canonical128_from_hash(hash128, p_form128);
    }
    if (XXH3_STATUS_OK != status)
    {
        (void)printf("one-shot hashing failed: %s\n", xxh3_status_name(status));
    }
    /* [one_shot] */

    return (XXH3_STATUS_OK == status);
}

/**
 * @brief Hash the message in two streamed pieces.
 *
 * @param[out] p_form64  Receives the canonical 64-bit hash.
 * @param[out] p_form128 Receives the canonical 128-bit hash.
 *
 * @return true when every call succeeded.
 */
static bool hash_in_pieces (xxh3_canonical64_t *  p_form64,
                            xxh3_canonical128_t * p_form128)
{
    /* [stream] */
    xxh3_stream_t  stream;
    xxh3_u64_t     hash64  = 0U;
    xxh3_hash128_t hash128 = { 0U, 0U };
    xxh3_status_t  status  = xxh3_stream_init(&stream);

    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_stream_update(&stream, g_message, EXAMPLE_FIRST_PIECE);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_stream_update(&stream,
                                    &g_message[EXAMPLE_FIRST_PIECE],
                                    sizeof(g_message) - EXAMPLE_FIRST_PIECE);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_stream_digest64(&stream, &hash64);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_stream_digest128(&stream, &hash128);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_canonical64_from_hash(hash64, p_form64);
    }
    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_canonical128_from_hash(hash128, p_form128);
    }
    if (XXH3_STATUS_OK != status)
    {
        (void)printf("streaming failed: %s\n", xxh3_status_name(status));
    }
    /* [stream] */

    return (XXH3_STATUS_OK == status);
}

/*** end of file ***/

