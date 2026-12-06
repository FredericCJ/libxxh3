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
 * @details Provides a deterministic pseudo-random generator, the input and
 * secret patterns of the golden vectors, check counters that report every
 * failure, and the backend expectations of a test run.
 *
 * A test run may name backends that must be exercised in the environment
 * variable XXH3_TEST_REQUIRE_BACKENDS, as a comma-separated list of names
 * returned by xxh3_backend_name(), for example "sse2,avx2". A listed
 * backend that the processor lacks makes the tests fail instead of skip.
 *
 * Deviation DEV-07: test programs use the hosted standard library.
 */

#ifndef TEST_SUPPORT_H
#define TEST_SUPPORT_H

#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"

/* The C++ consumer tests use this C module too. */
#ifdef __cplusplus
extern "C"
{
#endif

/** Exit status that makes CTest report a test as skipped. */
#define TEST_EXIT_SKIP (77)

/** Size of the input pattern buffer of the golden vectors. */
#define TEST_GOLDEN_INPUT_SIZE (4104U)

/** Size of the secret pattern buffer of the golden vectors. */
#define TEST_GOLDEN_SECRET_BUFFER_SIZE (265U)

/** Offset of the secret in its buffer; it makes the secret misaligned. */
#define TEST_GOLDEN_SECRET_OFFSET (3U)

/** State of the xorshift64 pseudo-random generator. */
typedef struct
{
    xxh3_u64_t state; /**< Generator state; never zero. */
} test_random_t;

/**
 * @brief Seed a generator.
 *
 * @param[out] p_random Generator.
 * @param[in]  seed     Seed; zero is replaced by a fixed nonzero value.
 */
void test_random_init (test_random_t * p_random, xxh3_u64_t seed);

/**
 * @brief Draw the next 64-bit value.
 *
 * @param[in,out] p_random Generator.
 *
 * @return The value.
 */
xxh3_u64_t test_random_next (test_random_t * p_random);

/**
 * @brief Draw a value below a bound.
 *
 * @param[in,out] p_random Generator.
 * @param[in]     bound    Exclusive upper bound, at least 1.
 *
 * @return A value in [0, @p bound).
 */
size_t test_random_below (test_random_t * p_random, size_t bound);

/**
 * @brief Fill a buffer with pseudo-random octets.
 *
 * @param[in,out] p_random Generator.
 * @param[out]    p_buffer Buffer.
 * @param[in]     size     Number of octets.
 */
void test_random_fill (test_random_t * p_random,
                       xxh3_byte_t *   p_buffer,
                       size_t          size);

/**
 * @brief Fill the input buffer of the golden vectors.
 *
 * @param[out] p_input #TEST_GOLDEN_INPUT_SIZE octets.
 */
void test_golden_input (xxh3_byte_t * p_input);

/**
 * @brief Fill the secret buffer of the golden vectors.
 *
 * @param[out] p_secret #TEST_GOLDEN_SECRET_BUFFER_SIZE octets.
 */
void test_golden_secret (xxh3_byte_t * p_secret);

/**
 * @brief Count a check and report it if it failed.
 *
 * @param[in] b_passed  Outcome of the check.
 * @param[in] p_context What was checked.
 * @param[in] item      Index of the case, printed with the context.
 *
 * @return @p b_passed.
 */
bool test_check (bool b_passed, char const * p_context, size_t item);

/**
 * @brief Check a 64-bit value; report both values on mismatch.
 *
 * @param[in] actual    Computed value.
 * @param[in] expected  Expected value.
 * @param[in] p_context What was checked.
 * @param[in] item      Index of the case.
 *
 * @return true when the values are equal.
 */
bool test_check_u64 (xxh3_u64_t   actual,
                     xxh3_u64_t   expected,
                     char const * p_context,
                     size_t       item);

/**
 * @brief Check a 128-bit hash; report both values on mismatch.
 *
 * @param[in] actual    Computed hash.
 * @param[in] expected  Expected hash.
 * @param[in] p_context What was checked.
 * @param[in] item      Index of the case.
 *
 * @return true when the hashes are equal.
 */
bool test_check_hash128 (xxh3_hash128_t actual,
                         xxh3_hash128_t expected,
                         char const *   p_context,
                         size_t         item);

/**
 * @brief Check a status code; report both codes on mismatch.
 *
 * @param[in] actual    Returned status.
 * @param[in] expected  Expected status.
 * @param[in] p_context What was checked.
 * @param[in] item      Index of the case.
 *
 * @return true when the codes are equal.
 */
bool test_check_status (xxh3_status_t actual,
                        xxh3_status_t expected,
                        char const *  p_context,
                        size_t        item);

/**
 * @brief Print the summary of a test program.
 *
 * @param[in] p_program Name of the program.
 *
 * @return EXIT_SUCCESS when every check passed, else EXIT_FAILURE.
 */
int test_finish (char const * p_program);

/**
 * @brief Find a backend from its name.
 *
 * @param[in]  p_name    Name, as returned by xxh3_backend_name().
 * @param[out] p_backend Receives the backend when the name is known.
 *
 * @return true when the name is known.
 */
bool test_backend_from_name (char const * p_name, xxh3_backend_t * p_backend);

/**
 * @brief Count the backends that the library defines.
 *
 * @return The number of values of xxh3_backend_t.
 */
size_t test_backend_count (void);

/**
 * @brief Get a backend by its position in the declaration order.
 *
 * @param[in] index Position, below test_backend_count().
 *
 * @return The backend at @p index, or the scalar backend when @p index is
 *         out of range.
 */
xxh3_backend_t test_backend_at (size_t index);

/**
 * @brief Tell whether the test run requires a backend.
 *
 * @param[in] backend Backend.
 *
 * @return true when XXH3_TEST_REQUIRE_BACKENDS lists @p backend.
 */
bool test_backend_is_required (xxh3_backend_t backend);

/**
 * @brief The backend that the documented selection order picks.
 *
 * @details An independent copy of the policy: AVX-512, AVX2, SSE2, SVE2,
 * NEON, RVV, then the scalar kernel.
 *
 * @return The first available backend in that order.
 */
xxh3_backend_t test_preferred_backend (void);

#ifdef __cplusplus
}
#endif

#endif /* TEST_SUPPORT_H */

/*** end of file ***/

