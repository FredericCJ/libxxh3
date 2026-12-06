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
 * @brief One-shot XXH3-64 and XXH3-128 hashing (public interface).
 *
 * @details This module computes the 64-bit and 128-bit XXH3 hashes defined
 * by the xxHash format specification, version 0.2.0 (Yann Collet and
 * Adrien Wu; see the References section of the main page). Each width has
 * four variants:
 * - default: the built-in secret and a zero seed;
 * - seeded: the built-in secret and a 64-bit seed;
 * - secret: a caller-supplied secret of at least #XXH3_MIN_SECRET_SIZE
 *   octets;
 * - secret and seed: the seed for inputs of at most #XXH3_SHORT_INPUT_MAX
 *   octets and the secret for longer inputs.
 *
 * Every function validates its arguments and reports the outcome through
 * #xxh3_status_t. Output objects are written only on success. The library
 * has no global mutable state and never allocates memory, so every function
 * is reentrant. Calls may run concurrently from several threads when no
 * object that one of them writes is used by another: in particular, a
 * stream must not be initialized or updated while another call uses it
 * (see @ref xxh3_api).
 *
 * Lengths count octets. One octet is stored in each #xxh3_byte_t object;
 * when CHAR_BIT exceeds 8, only the eight low-order bits of each object
 * are used. Input data and secrets need no particular alignment, and they
 * may overlap each other.
 *
 * The headers also compile as C++17 or later, for C++ consumers: the
 * declarations get C language linkage, and the two bit-precise integer
 * types, which C++ lacks, become std::uint32_t and std::uint64_t. The
 * C view is unchanged.
 *
 * WARNING: XXH3 is a fast non-cryptographic hash. Do not use it where an
 * adversary chooses the input, nor as a message authentication code, nor
 * to store passwords.
 */

#ifndef LIBXXH3_XXH3_H
#define LIBXXH3_XXH3_H

#ifdef __cplusplus
#if __cplusplus < 201703L
#error "libxxh3 needs C++17 or later"
#endif
#include <cstdint>
#endif

#include <stddef.h>

/* Generated in the build tree, so found through the include path. */
#include "libxxh3/xxh3_version.h"

#ifdef __cplusplus
extern "C"
{
#endif

/**
 * @defgroup xxh3_api Public interface
 * @brief The functions, types and macros of libxxh3, for C and C++
 *        consumers.
 *
 * @details Every function follows the same contract:
 * - **Pointers.** A NULL pointer argument is reported as
 *   #XXH3_STATUS_NULL_POINTER, except input data of length 0, which may
 *   be NULL.
 * - **Failure.** A failed call writes nothing: its output objects, and the
 *   stream that it would modify, keep their contents. test/api_main.c
 *   checks each failing call with sentinel values.
 * - **Memory.** Nothing is allocated. No state is kept between calls,
 *   except in the stream objects that the caller owns.
 * - **Lifetime.** A stream initialized with a custom secret borrows that
 *   secret: it must stay readable and unchanged while the stream, or a
 *   copy of it, is in use. Every other pointer is used only during the
 *   call.
 * - **Concurrency.** Calls on different objects may run concurrently.
 *   Several digests may read one stream at once, but a stream must not be
 *   initialized or updated while another call uses it.
 * - **Versions.** The functions added after 1.0.0 give the version that
 *   added them (`Since`). Each minor version exports its functions in a
 *   node of its own in the version script, src/libxxh3.map.
 *
 * C++ consumers include the same headers. From example/cxx/example_main.cpp,
 * which the tests build and run:
 * @snippet cxx/example_main.cpp one_shot
 */

/**
 * @defgroup xxh3_types Types and sizes
 * @ingroup xxh3_api
 * @brief The integer, hash, canonical form, secret and status types, and
 *        the sizes that the XXH3 specification fixes.
 * @{
 */

/**
 * @name Algorithm sizes
 * @brief Octet counts fixed by the XXH3 specification.
 * @{
 */
/** Smallest accepted custom secret. */
#define XXH3_MIN_SECRET_SIZE (136U)
/** Size of the built-in secret and of a seed-derived secret. */
#define XXH3_DEFAULT_SECRET_SIZE (192U)
/** Longest input hashed without the stripe (long-input) algorithm. */
#define XXH3_SHORT_INPUT_MAX (240U)
/** Size of one stripe, the unit of the long-input algorithm. */
#define XXH3_STRIPE_SIZE (64U)
/** Number of 64-bit accumulators of the long-input algorithm. */
#define XXH3_ACCUMULATOR_COUNT (8U)
/** Size of the canonical representation of a 64-bit hash. */
#define XXH3_CANONICAL64_SIZE (8U)
/** Size of the canonical representation of a 128-bit hash. */
#define XXH3_CANONICAL128_SIZE (16U)
/** @} */

#ifdef __cplusplus
/*
 * C++ has no bit-precise integers. On every target that libxxh3 supports,
 * the processor ABI gives std::uint32_t and std::uint64_t the size,
 * alignment and argument passing of the C types below; the ABI test
 * (test/cxx/abi_main.cpp) checks it on each target of the CI.
 */
typedef std::uint32_t xxh3_u32_t;
typedef std::uint64_t xxh3_u64_t;
#else
/**
 * @brief Unsigned integer of exactly 32 bits.
 *
 * @details A C23 bit-precise integer: unlike the optional uint32_t, it
 * always exists. Arithmetic wraps modulo 2 to the power 32. C++
 * consumers see std::uint32_t.
 */
typedef unsigned _BitInt(32) xxh3_u32_t;

/**
 * @brief Unsigned integer of exactly 64 bits.
 *
 * @details A C23 bit-precise integer: unlike the optional uint64_t, it
 * always exists, and it is not subject to the integer promotions.
 * Arithmetic wraps modulo 2 to the power 64, which the XXH3 algorithm
 * relies on. C++ consumers see std::uint64_t.
 */
typedef unsigned _BitInt(64) xxh3_u64_t;
#endif

/** @brief Storage unit of one octet of input, secret or canonical form. */
typedef unsigned char xxh3_byte_t;

/** @brief Outcome of a library call. */
typedef enum
{
    XXH3_STATUS_OK = 0,           /**< The call succeeded. */
    XXH3_STATUS_NULL_POINTER,     /**< A required pointer was NULL. */
    XXH3_STATUS_SECRET_TOO_SHORT, /**< A custom secret was too short. */
    XXH3_STATUS_INVALID_STATE     /**< A stream was not initialized. */
} xxh3_status_t;

/** @brief A 128-bit XXH3 hash, split into two 64-bit halves. */
typedef struct
{
    xxh3_u64_t low;  /**< Low-order 64 bits. */
    xxh3_u64_t high; /**< High-order 64 bits. */
} xxh3_hash128_t;

/** @brief Canonical (big-endian) representation of a 64-bit hash. */
typedef struct
{
    xxh3_byte_t bytes[XXH3_CANONICAL64_SIZE]; /**< Most significant first. */
} xxh3_canonical64_t;

/** @brief Canonical (big-endian) representation of a 128-bit hash. */
typedef struct
{
    xxh3_byte_t bytes[XXH3_CANONICAL128_SIZE]; /**< Most significant first. */
} xxh3_canonical128_t;

/** @brief Secret derived from a seed by xxh3_derive_secret(). */
typedef struct
{
    xxh3_byte_t bytes[XXH3_DEFAULT_SECRET_SIZE]; /**< Secret octets. */
} xxh3_secret_t;

/** @} */

/**
 * @defgroup xxh3_hashing One-shot hashing
 * @ingroup xxh3_api
 * @brief Hash a whole buffer in one call: with the default parameters, a
 *        seed, a custom secret, or a secret and a seed.
 *
 * @details From example/example_main.c, which the tests build and run:
 * @snippet example_main.c one_shot
 * @{
 */

/**
 * @brief Compute the default XXH3-64 hash of a buffer.
 *
 * @param[in]  p_data Input octets; may be NULL only when @p length is 0.
 * @param[in]  length Number of input octets.
 * @param[out] p_hash Receives the hash.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_hash is NULL, or @p p_data is NULL
 *                                  while @p length is not 0.
 */
[[nodiscard]] xxh3_status_t xxh3_hash64 (void const * p_data,
                                         size_t       length,
                                         xxh3_u64_t * p_hash);

/**
 * @brief Compute the seeded XXH3-64 hash of a buffer.
 *
 * @details A zero seed gives the same result as xxh3_hash64().
 *
 * @param[in]  p_data Input octets; may be NULL only when @p length is 0.
 * @param[in]  length Number of input octets.
 * @param[in]  seed   Seed value.
 * @param[out] p_hash Receives the hash.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_hash is NULL, or @p p_data is NULL
 *                                  while @p length is not 0.
 */
[[nodiscard]] xxh3_status_t xxh3_hash64_seeded (void const * p_data,
                                                size_t       length,
                                                xxh3_u64_t   seed,
                                                xxh3_u64_t * p_hash);

/**
 * @brief Compute the XXH3-64 hash of a buffer with a custom secret.
 *
 * @param[in]  p_data      Input octets; may be NULL only when @p length is
 *                         0.
 * @param[in]  length      Number of input octets.
 * @param[in]  p_secret    Secret octets. They should look random, for
 *                         example the output of xxh3_derive_secret().
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 * @param[out] p_hash      Receives the hash.
 *
 * @retval XXH3_STATUS_OK               The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_hash or @p p_secret is NULL, or
 *                                      @p p_data is NULL while @p length is
 *                                      not 0.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_hash64_secret (void const * p_data,
                                                size_t       length,
                                                void const * p_secret,
                                                size_t       secret_size,
                                                xxh3_u64_t * p_hash);

/**
 * @brief Compute the XXH3-64 hash of a buffer with a secret and a seed.
 *
 * @details Inputs of at most #XXH3_SHORT_INPUT_MAX octets are hashed as by
 * xxh3_hash64_seeded(); longer inputs as by xxh3_hash64_secret(). The secret
 * is validated in both cases.
 *
 * @param[in]  p_data      Input octets; may be NULL only when @p length is
 *                         0.
 * @param[in]  length      Number of input octets.
 * @param[in]  p_secret    Secret octets.
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 * @param[in]  seed        Seed value.
 * @param[out] p_hash      Receives the hash.
 *
 * @retval XXH3_STATUS_OK               The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_hash or @p p_secret is NULL, or
 *                                      @p p_data is NULL while @p length is
 *                                      not 0.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_hash64_secret_seeded (void const * p_data,
                                                       size_t       length,
                                                       void const * p_secret,
                                                       size_t       secret_size,
                                                       xxh3_u64_t   seed,
                                                       xxh3_u64_t * p_hash);

/**
 * @brief Compute the default XXH3-128 hash of a buffer.
 *
 * @param[in]  p_data Input octets; may be NULL only when @p length is 0.
 * @param[in]  length Number of input octets.
 * @param[out] p_hash Receives the hash.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_hash is NULL, or @p p_data is NULL
 *                                  while @p length is not 0.
 */
[[nodiscard]] xxh3_status_t xxh3_hash128 (void const *     p_data,
                                          size_t           length,
                                          xxh3_hash128_t * p_hash);

/**
 * @brief Compute the seeded XXH3-128 hash of a buffer.
 *
 * @details A zero seed gives the same result as xxh3_hash128().
 *
 * @param[in]  p_data Input octets; may be NULL only when @p length is 0.
 * @param[in]  length Number of input octets.
 * @param[in]  seed   Seed value.
 * @param[out] p_hash Receives the hash.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_hash is NULL, or @p p_data is NULL
 *                                  while @p length is not 0.
 */
[[nodiscard]] xxh3_status_t xxh3_hash128_seeded (void const *     p_data,
                                                 size_t           length,
                                                 xxh3_u64_t       seed,
                                                 xxh3_hash128_t * p_hash);

/**
 * @brief Compute the XXH3-128 hash of a buffer with a custom secret.
 *
 * @param[in]  p_data      Input octets; may be NULL only when @p length is
 *                         0.
 * @param[in]  length      Number of input octets.
 * @param[in]  p_secret    Secret octets.
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 * @param[out] p_hash      Receives the hash.
 *
 * @retval XXH3_STATUS_OK               The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_hash or @p p_secret is NULL, or
 *                                      @p p_data is NULL while @p length is
 *                                      not 0.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_hash128_secret (void const *     p_data,
                                                 size_t           length,
                                                 void const *     p_secret,
                                                 size_t           secret_size,
                                                 xxh3_hash128_t * p_hash);

/**
 * @brief Compute the XXH3-128 hash of a buffer with a secret and a seed.
 *
 * @details Inputs of at most #XXH3_SHORT_INPUT_MAX octets are hashed as by
 * xxh3_hash128_seeded(); longer inputs as by xxh3_hash128_secret(). The
 * secret is validated in both cases.
 *
 * @param[in]  p_data      Input octets; may be NULL only when @p length is
 *                         0.
 * @param[in]  length      Number of input octets.
 * @param[in]  p_secret    Secret octets.
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 * @param[in]  seed        Seed value.
 * @param[out] p_hash      Receives the hash.
 *
 * @retval XXH3_STATUS_OK               The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_hash or @p p_secret is NULL, or
 *                                      @p p_data is NULL while @p length is
 *                                      not 0.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_hash128_secret_seeded (
    void const *     p_data,
    size_t           length,
    void const *     p_secret,
    size_t           secret_size,
    xxh3_u64_t       seed,
    xxh3_hash128_t * p_hash);

/**
 * @brief Derive the secret that the seeded variants use for long inputs.
 *
 * @details Hashing with the derived secret through xxh3_hash64_secret()
 * gives the same result as xxh3_hash64_seeded() for inputs longer than
 * #XXH3_SHORT_INPUT_MAX octets, and likewise for the 128-bit functions.
 *
 * @param[in]  seed     Seed value.
 * @param[out] p_secret Receives the derived secret.
 *
 * @retval XXH3_STATUS_OK           The secret was written to @p p_secret.
 * @retval XXH3_STATUS_NULL_POINTER @p p_secret is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_derive_secret (xxh3_u64_t      seed,
                                                xxh3_secret_t * p_secret);

/** @} */

/**
 * @defgroup xxh3_canonical Canonical forms
 * @ingroup xxh3_api
 * @brief Convert hashes to and from their big-endian octet form, the form
 *        to store or transmit, which does not depend on the processor.
 * @{
 */

/**
 * @brief Convert a 64-bit hash to its canonical big-endian form.
 *
 * @param[in]  hash        Hash value.
 * @param[out] p_canonical Receives the canonical form.
 *
 * @retval XXH3_STATUS_OK           The canonical form was written.
 * @retval XXH3_STATUS_NULL_POINTER @p p_canonical is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_canonical64_from_hash (
    xxh3_u64_t hash, xxh3_canonical64_t * p_canonical);

/**
 * @brief Convert a canonical big-endian form back to a 64-bit hash.
 *
 * @param[in]  p_canonical Canonical form.
 * @param[out] p_hash      Receives the hash value.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_canonical or @p p_hash is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_canonical64_to_hash (
    xxh3_canonical64_t const * p_canonical, xxh3_u64_t * p_hash);

/**
 * @brief Convert a 128-bit hash to its canonical big-endian form.
 *
 * @details The high half comes first, as in the xxHash reference library.
 *
 * @param[in]  hash        Hash value.
 * @param[out] p_canonical Receives the canonical form.
 *
 * @retval XXH3_STATUS_OK           The canonical form was written.
 * @retval XXH3_STATUS_NULL_POINTER @p p_canonical is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_canonical128_from_hash (
    xxh3_hash128_t hash, xxh3_canonical128_t * p_canonical);

/**
 * @brief Convert a canonical big-endian form back to a 128-bit hash.
 *
 * @param[in]  p_canonical Canonical form.
 * @param[out] p_hash      Receives the hash value.
 *
 * @retval XXH3_STATUS_OK           The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER @p p_canonical or @p p_hash is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_canonical128_to_hash (
    xxh3_canonical128_t const * p_canonical, xxh3_hash128_t * p_hash);

/** @} */

/**
 * @defgroup xxh3_version_info Status and version
 * @ingroup xxh3_api
 * @brief Describe a status code, and tell the version of the headers and of
 *        the linked library apart.
 * @{
 */

/**
 * @brief Describe a status code.
 *
 * @param[in] status Status code, possibly invalid.
 *
 * @return A static, NUL-terminated, lowercase description. Invalid codes
 *         give "unknown status".
 */
[[nodiscard]] char const * xxh3_status_name (xxh3_status_t status);

/**
 * @brief Report the version of the linked library.
 *
 * @details Compare with #XXH3_VERSION_NUMBER to detect a header and library
 * mismatch.
 *
 * @return The library version as MAJOR * 10000 + MINOR * 100 + PATCH.
 */
[[nodiscard]] xxh3_u32_t xxh3_version_number (void);

/**
 * @brief Report the full version of the linked library.
 *
 * @details Compare with #XXH3_VERSION_STRING to detect a header and library
 * mismatch, including one that #XXH3_VERSION_NUMBER cannot show: a release
 * candidate and its release have the same number.
 *
 * @return A static, NUL-terminated version, such as "1.1.0" or
 *         "1.1.0-rc.1".
 *
 * @since 1.1.0
 */
[[nodiscard]] char const * xxh3_version_string (void);

/** @} */

#ifdef __cplusplus
}
#endif

#endif /* LIBXXH3_XXH3_H */

/*** end of file ***/

