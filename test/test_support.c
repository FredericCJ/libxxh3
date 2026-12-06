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
 * @brief Helpers shared by the test programs.
 *
 * @details Deviation DEV-07: host test code; it uses stdio, stdlib and
 * string functions and has file-scope counters.
 */

#include "test_support.h"

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"

/** Name of the variable listing the backends a run must exercise. */
#define TEST_REQUIRE_VARIABLE "XXH3_TEST_REQUIRE_BACKENDS"

/** Replacement for a zero seed of the generator. */
#define TEST_DEFAULT_SEED (0xCAD54A26BFBA39E5U)

/** Unsigned integer of exactly 8 bits, to keep one octet. */
typedef unsigned _BitInt(8) test_octet_t;

/** Number of checks made so far. */
static size_t g_checks = 0U;

/** Number of failed checks so far. */
static size_t g_failures = 0U;

/** Selection order of the library, for test_preferred_backend(). */
static xxh3_backend_t const g_preference[] = {
    XXH3_BACKEND_AVX512, XXH3_BACKEND_AVX2, XXH3_BACKEND_SSE2,
    XXH3_BACKEND_SVE2,   XXH3_BACKEND_NEON, XXH3_BACKEND_RVV
};

/** Every backend, for name lookups. */
static xxh3_backend_t const g_backends[] = {
    XXH3_BACKEND_SCALAR, XXH3_BACKEND_SSE2, XXH3_BACKEND_AVX2,
    XXH3_BACKEND_AVX512, XXH3_BACKEND_NEON, XXH3_BACKEND_SVE2,
    XXH3_BACKEND_RVV
};

static void report (char const * p_context, size_t item);

void test_random_init (test_random_t * p_random, xxh3_u64_t seed)
{
    p_random->state = (0U == seed) ? TEST_DEFAULT_SEED : seed;
}

xxh3_u64_t test_random_next (test_random_t * p_random)
{
    xxh3_u64_t value = p_random->state;

    value ^= value << 13U;
    value ^= value >> 7U;
    value ^= value << 17U;
    p_random->state = value;

    return value;
}

size_t test_random_below (test_random_t * p_random, size_t bound)
{
    /* The remainder is below bound, so it fits in size_t. */
    return (size_t)(test_random_next(p_random) % (xxh3_u64_t)bound);
}

void test_random_fill (test_random_t * p_random,
                       xxh3_byte_t *   p_buffer,
                       size_t          size)
{
    for (size_t index = 0U; index < size; index++)
    {
        /* The octet cast keeps the eight low-order bits. */
        p_buffer[index] = (xxh3_byte_t)(test_octet_t)test_random_next(p_random);
    }
}

void test_golden_input (xxh3_byte_t * p_input)
{
    for (size_t index = 0U; index < TEST_GOLDEN_INPUT_SIZE; index++)
    {
        size_t const value = ((index * 131U) + ((index / 8U) * 17U)) + 0x5AU;

        /* The octet cast reduces the value modulo 256. */
        p_input[index] = (xxh3_byte_t)(test_octet_t)value;
    }
}

void test_golden_secret (xxh3_byte_t * p_secret)
{
    for (size_t index = 0U; index < TEST_GOLDEN_SECRET_BUFFER_SIZE; index++)
    {
        size_t const value = ((index * 193U) + ((index / 4U) * 29U)) + 0x37U;

        /* The octet cast reduces the value modulo 256. */
        p_secret[index] = (xxh3_byte_t)(test_octet_t)value;
    }
}

bool test_check (bool b_passed, char const * p_context, size_t item)
{
    g_checks++;

    if (!b_passed)
    {
        report(p_context, item);
    }

    return b_passed;
}

bool test_check_u64 (xxh3_u64_t   actual,
                     xxh3_u64_t   expected,
                     char const * p_context,
                     size_t       item)
{
    bool const b_passed = test_check((expected == actual), p_context, item);

    if (!b_passed)
    {
        /* The casts are lossless: unsigned long long has 64 bits or more. */
        (void)fprintf(stderr,
                      "  actual   %016llX\n  expected %016llX\n",
                      (unsigned long long)actual,
                      (unsigned long long)expected);
    }

    return b_passed;
}

bool test_check_hash128 (xxh3_hash128_t actual,
                         xxh3_hash128_t expected,
                         char const *   p_context,
                         size_t         item)
{
    bool const b_passed = test_check(
        ((expected.low == actual.low) && (expected.high == actual.high)),
        p_context,
        item);

    if (!b_passed)
    {
        /* The casts are lossless: unsigned long long has 64 bits or more. */
        (void)fprintf(stderr,
                      "  actual   %016llX%016llX\n"
                      "  expected %016llX%016llX\n",
                      (unsigned long long)actual.high,
                      (unsigned long long)actual.low,
                      (unsigned long long)expected.high,
                      (unsigned long long)expected.low);
    }

    return b_passed;
}

bool test_check_status (xxh3_status_t actual,
                        xxh3_status_t expected,
                        char const *  p_context,
                        size_t        item)
{
    bool const b_passed = test_check((expected == actual), p_context, item);

    if (!b_passed)
    {
        (void)fprintf(stderr,
                      "  actual   %s\n  expected %s\n",
                      xxh3_status_name(actual),
                      xxh3_status_name(expected));
    }

    return b_passed;
}

int test_finish (char const * p_program)
{
    int status = EXIT_FAILURE;

    if (0U == g_failures)
    {
        (void)printf("PASS: %s: %zu checks\n", p_program, g_checks);
        status = EXIT_SUCCESS;
    }
    else
    {
        (void)printf("FAIL: %s: %zu of %zu checks failed\n",
                     p_program,
                     g_failures,
                     g_checks);
    }

    return status;
}

size_t test_backend_count (void)
{
    return sizeof(g_backends) / sizeof(g_backends[0U]);
}

xxh3_backend_t test_backend_at (size_t index)
{
    xxh3_backend_t backend = XXH3_BACKEND_SCALAR;

    if (index < test_backend_count())
    {
        backend = g_backends[index];
    }

    return backend;
}

bool test_backend_from_name (char const * p_name, xxh3_backend_t * p_backend)
{
    size_t const count   = sizeof(g_backends) / sizeof(g_backends[0U]);
    bool         b_found = false;

    for (size_t index = 0U; (index < count) && (!b_found); index++)
    {
        if (0 == strcmp(p_name, xxh3_backend_name(g_backends[index])))
        {
            *p_backend = g_backends[index];
            b_found    = true;
        }
    }

    return b_found;
}

bool test_backend_is_required (xxh3_backend_t backend)
{
    /* The test programs are single-threaded (DEV-07). */
    /* NOLINTNEXTLINE(concurrency-mt-unsafe) */
    char const * p_list     = getenv(TEST_REQUIRE_VARIABLE);
    char const * p_name     = xxh3_backend_name(backend);
    size_t const name_size  = strlen(p_name);
    bool         b_required = false;

    if (NULL != p_list)
    {
        size_t const list_size = strlen(p_list);
        size_t       start     = 0U;

        /* Compare each comma-separated item with the backend name. */
        while ((start <= list_size) && (!b_required))
        {
            size_t end = start;

            while ((end < list_size) && (',' != p_list[end]))
            {
                end++;
            }

            b_required = ((end - start) == name_size)
                         && (0 == strncmp(&p_list[start], p_name, name_size));
            start = end + 1U;
        }
    }

    return b_required;
}

xxh3_backend_t test_preferred_backend (void)
{
    size_t const   count     = sizeof(g_preference) / sizeof(g_preference[0U]);
    xxh3_backend_t preferred = XXH3_BACKEND_SCALAR;
    bool           b_found   = false;

    for (size_t index = 0U; (index < count) && (!b_found); index++)
    {
        if (xxh3_backend_is_available(g_preference[index]))
        {
            preferred = g_preference[index];
            b_found   = true;
        }
    }

    return preferred;
}

/**
 * @brief Count and print a failed check.
 *
 * @param[in] p_context What was checked.
 * @param[in] item      Index of the case.
 */
static void report (char const * p_context, size_t item)
{
    g_failures++;
    (void)fprintf(stderr, "FAIL: %s (case %zu)\n", p_context, item);
}

/*** end of file ***/

