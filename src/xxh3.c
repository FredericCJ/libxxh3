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
 * @brief One-shot XXH3-64 and XXH3-128 hashing.
 *
 * @details Strictly conforming ISO C23. Every function validates its
 * arguments (CERT EXP34-C), then selects the secret and seed that the
 * variant requires and calls the algorithm core. Results are written only
 * after validation succeeds.
 */

#include "libxxh3/xxh3.h"

#include <stddef.h>

#include "xxh3_core.h"

static xxh3_status_t  input_status (void const * p_data,
                                    size_t       length,
                                    void const * p_output);
static xxh3_status_t  secret_input_status (void const * p_data,
                                           size_t       length,
                                           void const * p_secret,
                                           size_t       secret_size,
                                           void const * p_output);
static xxh3_u64_t     seeded64 (xxh3_byte_t const * p_data,
                                size_t              length,
                                xxh3_u64_t          seed);
static xxh3_hash128_t seeded128 (xxh3_byte_t const * p_data,
                                 size_t              length,
                                 xxh3_u64_t          seed);
static void           write_be64 (xxh3_byte_t * p_bytes, xxh3_u64_t value);
static xxh3_u64_t     read_be64 (xxh3_byte_t const * p_bytes);

static_assert(XXH3_CANONICAL128_SIZE == (2U * XXH3_CANONICAL64_SIZE),
              "a 128-bit canonical form holds two 64-bit forms");

xxh3_status_t xxh3_hash64 (void const * p_data,
                           size_t       length,
                           xxh3_u64_t * p_hash)
{
    xxh3_status_t const status = input_status(p_data, length, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = xxh3_core_hash64(xxh3_core_as_bytes(p_data),
                                   length,
                                   xxh3_core_default_secret(),
                                   XXH3_DEFAULT_SECRET_SIZE,
                                   0U);
    }

    return status;
}

xxh3_status_t xxh3_hash64_seeded (void const * p_data,
                                  size_t       length,
                                  xxh3_u64_t   seed,
                                  xxh3_u64_t * p_hash)
{
    xxh3_status_t const status = input_status(p_data, length, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = seeded64(xxh3_core_as_bytes(p_data), length, seed);
    }

    return status;
}

xxh3_status_t xxh3_hash64_secret (void const * p_data,
                                  size_t       length,
                                  void const * p_secret,
                                  size_t       secret_size,
                                  xxh3_u64_t * p_hash)
{
    xxh3_status_t const status =
        secret_input_status(p_data, length, p_secret, secret_size, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = xxh3_core_hash64(xxh3_core_as_bytes(p_data),
                                   length,
                                   xxh3_core_as_bytes(p_secret),
                                   secret_size,
                                   0U);
    }

    return status;
}

xxh3_status_t xxh3_hash64_secret_seeded (void const * p_data,
                                         size_t       length,
                                         void const * p_secret,
                                         size_t       secret_size,
                                         xxh3_u64_t   seed,
                                         xxh3_u64_t * p_hash)
{
    xxh3_status_t const status =
        secret_input_status(p_data, length, p_secret, secret_size, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        /* Short inputs use the seed, long inputs the custom secret. */
        if (length <= XXH3_SHORT_INPUT_MAX)
        {
            *p_hash = seeded64(xxh3_core_as_bytes(p_data), length, seed);
        }
        else
        {
            *p_hash = xxh3_core_hash64(xxh3_core_as_bytes(p_data),
                                       length,
                                       xxh3_core_as_bytes(p_secret),
                                       secret_size,
                                       0U);
        }
    }

    return status;
}

xxh3_status_t xxh3_hash128 (void const *     p_data,
                            size_t           length,
                            xxh3_hash128_t * p_hash)
{
    xxh3_status_t const status = input_status(p_data, length, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = xxh3_core_hash128(xxh3_core_as_bytes(p_data),
                                    length,
                                    xxh3_core_default_secret(),
                                    XXH3_DEFAULT_SECRET_SIZE,
                                    0U);
    }

    return status;
}

xxh3_status_t xxh3_hash128_seeded (void const *     p_data,
                                   size_t           length,
                                   xxh3_u64_t       seed,
                                   xxh3_hash128_t * p_hash)
{
    xxh3_status_t const status = input_status(p_data, length, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = seeded128(xxh3_core_as_bytes(p_data), length, seed);
    }

    return status;
}

xxh3_status_t xxh3_hash128_secret (void const *     p_data,
                                   size_t           length,
                                   void const *     p_secret,
                                   size_t           secret_size,
                                   xxh3_hash128_t * p_hash)
{
    xxh3_status_t const status =
        secret_input_status(p_data, length, p_secret, secret_size, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        *p_hash = xxh3_core_hash128(xxh3_core_as_bytes(p_data),
                                    length,
                                    xxh3_core_as_bytes(p_secret),
                                    secret_size,
                                    0U);
    }

    return status;
}

xxh3_status_t xxh3_hash128_secret_seeded (void const *     p_data,
                                          size_t           length,
                                          void const *     p_secret,
                                          size_t           secret_size,
                                          xxh3_u64_t       seed,
                                          xxh3_hash128_t * p_hash)
{
    xxh3_status_t const status =
        secret_input_status(p_data, length, p_secret, secret_size, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        /* Short inputs use the seed, long inputs the custom secret. */
        if (length <= XXH3_SHORT_INPUT_MAX)
        {
            *p_hash = seeded128(xxh3_core_as_bytes(p_data), length, seed);
        }
        else
        {
            *p_hash = xxh3_core_hash128(xxh3_core_as_bytes(p_data),
                                        length,
                                        xxh3_core_as_bytes(p_secret),
                                        secret_size,
                                        0U);
        }
    }

    return status;
}

xxh3_status_t xxh3_derive_secret (xxh3_u64_t seed, xxh3_secret_t * p_secret)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_secret)
    {
        xxh3_core_derive_secret(seed, p_secret->bytes);
        status = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t xxh3_canonical64_from_hash (xxh3_u64_t           hash,
                                          xxh3_canonical64_t * p_canonical)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_canonical)
    {
        write_be64(p_canonical->bytes, hash);
        status = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t xxh3_canonical64_to_hash (xxh3_canonical64_t const * p_canonical,
                                        xxh3_u64_t *               p_hash)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if ((NULL != p_canonical) && (NULL != p_hash))
    {
        *p_hash = read_be64(p_canonical->bytes);
        status  = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t xxh3_canonical128_from_hash (xxh3_hash128_t        hash,
                                           xxh3_canonical128_t * p_canonical)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_canonical)
    {
        /* The high half comes first, as in the reference library. */
        write_be64(&p_canonical->bytes[0U], hash.high);
        write_be64(&p_canonical->bytes[XXH3_CANONICAL64_SIZE], hash.low);
        status = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t xxh3_canonical128_to_hash (
    xxh3_canonical128_t const * p_canonical, xxh3_hash128_t * p_hash)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if ((NULL != p_canonical) && (NULL != p_hash))
    {
        p_hash->high = read_be64(&p_canonical->bytes[0U]);
        p_hash->low  = read_be64(&p_canonical->bytes[XXH3_CANONICAL64_SIZE]);
        status       = XXH3_STATUS_OK;
    }

    return status;
}

char const * xxh3_status_name (xxh3_status_t status)
{
    /* Names of the status codes, indexed by value. */
    static char const * const g_status_names[] = {
        "ok", "null pointer", "secret too short", "invalid state"
    };

    /* The cast turns the last, non-negative enumerator into a count. */
    static_assert((sizeof(g_status_names) / sizeof(g_status_names[0U]))
                      == ((size_t)XXH3_STATUS_INVALID_STATE + 1U),
                  "every status code has a name");

    size_t const count  = sizeof(g_status_names) / sizeof(g_status_names[0U]);
    char const * p_name = "unknown status";

    /* An invalid negative value converts to a huge index (MISRA 10.5). */
    size_t const index = (size_t)status;

    if (index < count)
    {
        p_name = g_status_names[index];
    }

    return p_name;
}

xxh3_u32_t xxh3_version_number (void)
{
    return XXH3_VERSION_NUMBER;
}

char const * xxh3_version_string (void)
{
    return XXH3_VERSION_STRING;
}

/**
 * @brief Validate the input and output pointers of a hash function.
 *
 * @param[in] p_data   Input octets, or NULL.
 * @param[in] length   Number of input octets.
 * @param[in] p_output Output object, or NULL.
 *
 * @retval XXH3_STATUS_OK           Both pointers are usable.
 * @retval XXH3_STATUS_NULL_POINTER @p p_output is NULL, or @p p_data is
 *                                  NULL while @p length is not 0.
 */
static xxh3_status_t input_status (void const * p_data,
                                   size_t       length,
                                   void const * p_output)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if ((NULL == p_output) || ((NULL == p_data) && (0U != length)))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }

    return status;
}

/**
 * @brief Validate the arguments of a hash function with a custom secret.
 *
 * @details Pointer errors take precedence over a short secret.
 *
 * @param[in] p_data      Input octets, or NULL.
 * @param[in] length      Number of input octets.
 * @param[in] p_secret    Secret octets, or NULL.
 * @param[in] secret_size Number of secret octets.
 * @param[in] p_output    Output object, or NULL.
 *
 * @return The first error found, or #XXH3_STATUS_OK.
 */
static xxh3_status_t secret_input_status (void const * p_data,
                                          size_t       length,
                                          void const * p_secret,
                                          size_t       secret_size,
                                          void const * p_output)
{
    xxh3_status_t status = input_status(p_data, length, p_output);

    if (XXH3_STATUS_OK == status)
    {
        status = xxh3_core_check_secret(p_secret, secret_size);
    }

    return status;
}

/**
 * @brief Seeded XXH3-64 of validated arguments.
 *
 * @details Inputs of at most #XXH3_SHORT_INPUT_MAX octets mix the seed
 * directly; longer inputs use the secret derived from the seed. A zero
 * seed derives the built-in secret itself, so the derivation is skipped.
 *
 * @param[in] p_data Input; may be NULL only when @p length is 0.
 * @param[in] length Number of input octets.
 * @param[in] seed   Seed value.
 *
 * @return The hash.
 */
static xxh3_u64_t seeded64 (xxh3_byte_t const * p_data,
                            size_t              length,
                            xxh3_u64_t          seed)
{
    xxh3_u64_t hash = 0U;

    if ((length <= XXH3_SHORT_INPUT_MAX) || (0U == seed))
    {
        hash = xxh3_core_hash64(p_data,
                                length,
                                xxh3_core_default_secret(),
                                XXH3_DEFAULT_SECRET_SIZE,
                                seed);
    }
    else
    {
        xxh3_byte_t secret[XXH3_DEFAULT_SECRET_SIZE] = { 0 };

        xxh3_core_derive_secret(seed, secret);
        hash = xxh3_core_hash64(
            p_data, length, secret, XXH3_DEFAULT_SECRET_SIZE, 0U);
    }

    return hash;
}

/**
 * @brief Seeded XXH3-128 of validated arguments; see seeded64().
 *
 * @param[in] p_data Input; may be NULL only when @p length is 0.
 * @param[in] length Number of input octets.
 * @param[in] seed   Seed value.
 *
 * @return The hash.
 */
static xxh3_hash128_t seeded128 (xxh3_byte_t const * p_data,
                                 size_t              length,
                                 xxh3_u64_t          seed)
{
    xxh3_hash128_t hash;

    if ((length <= XXH3_SHORT_INPUT_MAX) || (0U == seed))
    {
        hash = xxh3_core_hash128(p_data,
                                 length,
                                 xxh3_core_default_secret(),
                                 XXH3_DEFAULT_SECRET_SIZE,
                                 seed);
    }
    else
    {
        xxh3_byte_t secret[XXH3_DEFAULT_SECRET_SIZE] = { 0 };

        xxh3_core_derive_secret(seed, secret);
        hash = xxh3_core_hash128(
            p_data, length, secret, XXH3_DEFAULT_SECRET_SIZE, 0U);
    }

    return hash;
}

/**
 * @brief Write a 64-bit value as eight big-endian octets.
 *
 * @param[out] p_bytes First of eight octets.
 * @param[in]  value   Value to write.
 */
static void write_be64 (xxh3_byte_t * p_bytes, xxh3_u64_t value)
{
    for (size_t index = 0U; index < XXH3_CANONICAL64_SIZE; index++)
    {
        size_t const shift = 8U * ((XXH3_CANONICAL64_SIZE - 1U) - index);

        /* The octet cast keeps the eight bits selected by the shift. */
        p_bytes[index] = (xxh3_byte_t)(xxh3_octet_t)(value >> shift);
    }
}

/**
 * @brief Read a 64-bit value from eight big-endian octets.
 *
 * @param[in] p_bytes First of eight octets.
 *
 * @return The value.
 */
static xxh3_u64_t read_be64 (xxh3_byte_t const * p_bytes)
{
    xxh3_u64_t value = 0U;

    for (size_t index = 0U; index < XXH3_CANONICAL64_SIZE; index++)
    {
        /* Each cast keeps one octet, then widens it without sign change. */
        value = (value << 8U) | (xxh3_u64_t)(xxh3_octet_t)p_bytes[index];
    }

    return value;
}

/*** end of file ***/

