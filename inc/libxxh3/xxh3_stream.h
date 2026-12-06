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
 * @brief Streaming XXH3-64 and XXH3-128 hashing (public interface).
 *
 * @details A stream hashes input that arrives in pieces. Its result equals
 * the one-shot hash of the concatenated pieces, whatever the split. The
 * stream object has a fixed size and may live in automatic, static or
 * caller-allocated storage; the library never allocates memory.
 *
 * Typical use:
 * -# initialize with one of the xxh3_stream_init functions;
 * -# call xxh3_stream_update() for each piece of input;
 * -# read the hash with xxh3_stream_digest64() or xxh3_stream_digest128().
 *
 * Digests do not modify the stream: more input may follow, and both widths
 * may be read from the same stream. A stream may be copied by assignment to
 * fork the computation.
 *
 * WARNING: A stream initialized with a custom secret keeps a pointer to
 * that secret instead of a copy. The secret must remain readable and
 * unchanged for as long as the stream or any copy of it is used.
 */

#ifndef LIBXXH3_XXH3_STREAM_H
#define LIBXXH3_XXH3_STREAM_H

#include <stddef.h>

#include "xxh3.h"

#ifdef __cplusplus
extern "C"
{
#endif

/**
 * @defgroup xxh3_streaming Streaming
 * @ingroup xxh3_api
 * @brief Hash input that arrives in pieces, with the same results as the
 *        one-shot functions.
 *
 * @details From example/example_main.c, which the tests build and run:
 * @snippet example_main.c stream
 * @{
 */

/**
 * @brief State of a streaming hash computation.
 *
 * @details The type is complete so that streams can be stack-allocated.
 * Its members are private to the library: initialize the object with an
 * xxh3_stream_init function and never access its members directly. The
 * layout is part of the ABI and only changes with the major version.
 */
typedef struct
{
    xxh3_u64_t          acc[XXH3_ACCUMULATOR_COUNT]; /**< Accumulators. */
    xxh3_u64_t          total_length;   /**< Octets hashed, modulo 2^64. */
    xxh3_u64_t          seed;           /**< Seed of the computation. */
    xxh3_u64_t          marker;         /**< Set by initialization. */
    xxh3_byte_t const * p_secret;       /**< Borrowed secret, or NULL. */
    size_t              secret_size;    /**< Size of the long secret. */
    size_t              stripe_index;   /**< Stripe index within a block. */
    size_t              short_length;   /**< Octets in short_data. */
    size_t              pending_length; /**< Octets in pending_stripe. */
    bool                b_long_mode;    /**< Input exceeded short limit. */
    bool                b_short_secret; /**< Short input uses p_secret. */
    xxh3_byte_t derived_secret[XXH3_DEFAULT_SECRET_SIZE]; /**< From seed. */
    xxh3_byte_t short_data[XXH3_SHORT_INPUT_MAX];  /**< Buffered input. */
    xxh3_byte_t previous_stripe[XXH3_STRIPE_SIZE]; /**< Last consumed. */
    xxh3_byte_t pending_stripe[XXH3_STRIPE_SIZE];  /**< Not consumed. */
} xxh3_stream_t;

/**
 * @brief Initialize a stream for the default hash.
 *
 * @param[out] p_stream Stream to initialize.
 *
 * @retval XXH3_STATUS_OK           The stream is ready for input.
 * @retval XXH3_STATUS_NULL_POINTER @p p_stream is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_init (xxh3_stream_t * p_stream);

/**
 * @brief Initialize a stream for the seeded hash.
 *
 * @param[out] p_stream Stream to initialize.
 * @param[in]  seed     Seed value.
 *
 * @retval XXH3_STATUS_OK           The stream is ready for input.
 * @retval XXH3_STATUS_NULL_POINTER @p p_stream is NULL.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_init_seeded (xxh3_stream_t * p_stream,
                                                     xxh3_u64_t      seed);

/**
 * @brief Initialize a stream for hashing with a custom secret.
 *
 * @param[out] p_stream    Stream to initialize.
 * @param[in]  p_secret    Secret octets, borrowed by the stream.
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 *
 * @retval XXH3_STATUS_OK               The stream is ready for input.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_stream or @p p_secret is NULL.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_init_secret (xxh3_stream_t * p_stream,
                                                     void const *    p_secret,
                                                     size_t secret_size);

/**
 * @brief Initialize a stream for hashing with a secret and a seed.
 *
 * @details The result matches xxh3_hash64_secret_seeded() and
 * xxh3_hash128_secret_seeded().
 *
 * @param[out] p_stream    Stream to initialize.
 * @param[in]  p_secret    Secret octets, borrowed by the stream.
 * @param[in]  secret_size Number of secret octets, at least
 *                         #XXH3_MIN_SECRET_SIZE.
 * @param[in]  seed        Seed value.
 *
 * @retval XXH3_STATUS_OK               The stream is ready for input.
 * @retval XXH3_STATUS_NULL_POINTER     @p p_stream or @p p_secret is NULL.
 * @retval XXH3_STATUS_SECRET_TOO_SHORT @p secret_size is too small.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_init_secret_seeded (
    xxh3_stream_t * p_stream,
    void const *    p_secret,
    size_t          secret_size,
    xxh3_u64_t      seed);

/**
 * @brief Append input to a stream.
 *
 * @param[in,out] p_stream Initialized stream.
 * @param[in]     p_data   Input octets; may be NULL only when @p length is
 *                         0. They must not overlap the stream object.
 * @param[in]     length   Number of input octets; 0 is accepted.
 *
 * @retval XXH3_STATUS_OK            The input was absorbed.
 * @retval XXH3_STATUS_NULL_POINTER  @p p_stream is NULL, or @p p_data is
 *                                   NULL while @p length is not 0.
 * @retval XXH3_STATUS_INVALID_STATE @p p_stream is not initialized.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_update (xxh3_stream_t * p_stream,
                                                void const *    p_data,
                                                size_t          length);

/**
 * @brief Read the XXH3-64 hash of the input absorbed so far.
 *
 * @param[in]  p_stream Initialized stream; it is not modified.
 * @param[out] p_hash   Receives the hash.
 *
 * @retval XXH3_STATUS_OK            The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER  @p p_stream or @p p_hash is NULL.
 * @retval XXH3_STATUS_INVALID_STATE @p p_stream is not initialized.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_digest64 (
    xxh3_stream_t const * p_stream, xxh3_u64_t * p_hash);

/**
 * @brief Read the XXH3-128 hash of the input absorbed so far.
 *
 * @param[in]  p_stream Initialized stream; it is not modified.
 * @param[out] p_hash   Receives the hash.
 *
 * @retval XXH3_STATUS_OK            The hash was written to @p p_hash.
 * @retval XXH3_STATUS_NULL_POINTER  @p p_stream or @p p_hash is NULL.
 * @retval XXH3_STATUS_INVALID_STATE @p p_stream is not initialized.
 */
[[nodiscard]] xxh3_status_t xxh3_stream_digest128 (
    xxh3_stream_t const * p_stream, xxh3_hash128_t * p_hash);

/** @} */

#ifdef __cplusplus
}
#endif

#endif /* LIBXXH3_XXH3_STREAM_H */

/*** end of file ***/

