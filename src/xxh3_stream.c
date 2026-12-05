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
 * @brief Streaming XXH3-64 and XXH3-128 hashing.
 *
 * @details Strictly conforming ISO C23. Input of at most
 * #XXH3_SHORT_INPUT_MAX octets is buffered and hashed by the one-shot
 * algorithm. From the first octet past that limit the stream switches to
 * long mode for good: it keeps the accumulators, the last consumed stripe
 * and between 1 and #XXH3_STRIPE_SIZE pending octets. At least one octet
 * always stays pending, so that a digest can rebuild the last stripe of
 * the input from the previous stripe and the pending octets.
 *
 * Every public function first checks the stream invariants. They bound
 * every index and copy length derived from the stream (CERT ARR38-C,
 * MISRA C:2025 Rule 21.18), so a corrupted or uninitialized stream is
 * reported instead of causing an out-of-bounds access.
 */

#include "libxxh3/xxh3_stream.h"

#include <stddef.h>
#include <string.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "xxh3_core.h"
#include "xxh3_dispatch.h"

/** Marker of an initialized stream: the ASCII codes of "XXH3STRM". */
#define XXH3_STREAM_MARKER (0x585848335354524DU)

static void                stream_reset (xxh3_stream_t *     p_stream,
                                         xxh3_byte_t const * p_secret,
                                         size_t              secret_size,
                                         xxh3_u64_t          seed,
                                         bool                b_short_secret);
static bool                stream_is_valid (xxh3_stream_t const * p_stream);
static xxh3_status_t       digest_status (xxh3_stream_t const * p_stream,
                                          void const *          p_hash);
static xxh3_byte_t const * long_secret (xxh3_stream_t const * p_stream);
static xxh3_byte_t const * short_secret (xxh3_stream_t const * p_stream);
static size_t              short_secret_size (xxh3_stream_t const * p_stream);
static void                absorb (xxh3_stream_t *     p_stream,
                                   xxh3_byte_t const * p_data,
                                   size_t              length);
static void                append_long (xxh3_stream_t *     p_stream,
                                        xxh3_byte_t const * p_data,
                                        size_t              length);
static void                consume (xxh3_stream_t *     p_stream,
                                    xxh3_backend_t      backend,
                                    xxh3_byte_t const * p_data,
                                    size_t              stripe_count);
static void final_acc (xxh3_stream_t const * p_stream, xxh3_u64_t * p_acc);

xxh3_status_t xxh3_stream_init (xxh3_stream_t * p_stream)
{
    return xxh3_stream_init_seeded(p_stream, 0U);
}

xxh3_status_t xxh3_stream_init_seeded (xxh3_stream_t * p_stream,
                                       xxh3_u64_t      seed)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_stream)
    {
        stream_reset(p_stream, NULL, XXH3_DEFAULT_SECRET_SIZE, seed, false);

        /* A zero seed derives the built-in secret itself: skip it. */
        if (0U != seed)
        {
            xxh3_core_derive_secret(seed, p_stream->derived_secret);
        }

        status = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t xxh3_stream_init_secret (xxh3_stream_t * p_stream,
                                       void const *    p_secret,
                                       size_t          secret_size)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_stream)
    {
        status = xxh3_core_check_secret(p_secret, secret_size);
    }

    if (XXH3_STATUS_OK == status)
    {
        stream_reset(
            p_stream, xxh3_core_as_bytes(p_secret), secret_size, 0U, true);
    }

    return status;
}

xxh3_status_t xxh3_stream_init_secret_seeded (xxh3_stream_t * p_stream,
                                              void const *    p_secret,
                                              size_t          secret_size,
                                              xxh3_u64_t      seed)
{
    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_stream)
    {
        status = xxh3_core_check_secret(p_secret, secret_size);
    }

    if (XXH3_STATUS_OK == status)
    {
        /* Short input uses the seed, long input the custom secret. */
        stream_reset(
            p_stream, xxh3_core_as_bytes(p_secret), secret_size, seed, false);
    }

    return status;
}

xxh3_status_t xxh3_stream_update (xxh3_stream_t * p_stream,
                                  void const *    p_data,
                                  size_t          length)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if ((NULL == p_stream) || ((NULL == p_data) && (0U != length)))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else if (!stream_is_valid(p_stream))
    {
        status = XXH3_STATUS_INVALID_STATE;
    }
    else if (0U == length)
    {
        /* Nothing to absorb; the stream is left unchanged. */
    }
    else
    {
        absorb(p_stream, xxh3_core_as_bytes(p_data), length);
    }

    return status;
}

xxh3_status_t xxh3_stream_digest64 (xxh3_stream_t const * p_stream,
                                    xxh3_u64_t *          p_hash)
{
    xxh3_status_t const status = digest_status(p_stream, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        if (p_stream->b_long_mode)
        {
            xxh3_u64_t acc[XXH3_ACCUMULATOR_COUNT] = { 0 };

            final_acc(p_stream, acc);
            *p_hash = xxh3_core_finalize64(
                acc, long_secret(p_stream), p_stream->total_length);
        }
        else
        {
            *p_hash = xxh3_core_hash64(p_stream->short_data,
                                       p_stream->short_length,
                                       short_secret(p_stream),
                                       short_secret_size(p_stream),
                                       p_stream->seed);
        }
    }

    return status;
}

xxh3_status_t xxh3_stream_digest128 (xxh3_stream_t const * p_stream,
                                     xxh3_hash128_t *      p_hash)
{
    xxh3_status_t const status = digest_status(p_stream, p_hash);

    if (XXH3_STATUS_OK == status)
    {
        if (p_stream->b_long_mode)
        {
            xxh3_u64_t acc[XXH3_ACCUMULATOR_COUNT] = { 0 };

            final_acc(p_stream, acc);
            *p_hash = xxh3_core_finalize128(acc,
                                            long_secret(p_stream),
                                            p_stream->secret_size,
                                            p_stream->total_length);
        }
        else
        {
            *p_hash = xxh3_core_hash128(p_stream->short_data,
                                        p_stream->short_length,
                                        short_secret(p_stream),
                                        short_secret_size(p_stream),
                                        p_stream->seed);
        }
    }

    return status;
}

/**
 * @brief Put a stream in its initial state.
 *
 * @param[out] p_stream       Stream to initialize.
 * @param[in]  p_secret       Borrowed secret, or NULL for the built-in or
 *                            derived secret.
 * @param[in]  secret_size    Size of the long-input secret.
 * @param[in]  seed           Seed value.
 * @param[in]  b_short_secret Whether short input uses @p p_secret.
 */
static void stream_reset (xxh3_stream_t *     p_stream,
                          xxh3_byte_t const * p_secret,
                          size_t              secret_size,
                          xxh3_u64_t          seed,
                          bool                b_short_secret)
{
    /* Clearing padding too makes copies of streams reproducible. */
    (void)memset(p_stream, 0, sizeof(*p_stream));

    xxh3_core_init_acc(p_stream->acc);
    p_stream->total_length   = 0U;
    p_stream->seed           = seed;
    p_stream->p_secret       = p_secret;
    p_stream->secret_size    = secret_size;
    p_stream->stripe_index   = 0U;
    p_stream->short_length   = 0U;
    p_stream->pending_length = 0U;
    p_stream->b_long_mode    = false;
    p_stream->b_short_secret = b_short_secret;
    p_stream->marker         = XXH3_STREAM_MARKER;
}

/**
 * @brief Check the invariants of a stream.
 *
 * @details Short mode keeps every octet in short_data, so the total length
 * equals short_length and nothing is pending. Long mode always keeps at
 * least one pending octet. The stripe index stays below the number of
 * stripes in a block.
 *
 * @param[in] p_stream Stream to check.
 *
 * @return true when the stream is initialized and consistent.
 */
static bool stream_is_valid (xxh3_stream_t const * p_stream)
{
    bool b_valid = false;

    if ((XXH3_STREAM_MARKER == p_stream->marker)
        && (p_stream->secret_size >= XXH3_MIN_SECRET_SIZE)
        && (p_stream->short_length <= XXH3_SHORT_INPUT_MAX)
        && (p_stream->pending_length <= XXH3_STRIPE_SIZE))
    {
        size_t const block_stripes =
            xxh3_core_stripes_per_block(p_stream->secret_size);

        /* Without a borrowed secret, the default size must be in use. */
        bool const b_secret_valid =
            (NULL != p_stream->p_secret)
            || ((!p_stream->b_short_secret)
                && (XXH3_DEFAULT_SECRET_SIZE == p_stream->secret_size));

        bool b_mode_valid = false;

        if (p_stream->b_long_mode)
        {
            b_mode_valid = (0U != p_stream->pending_length);
        }
        else
        {
            /* The cast is exact: short_length is at most 240. */
            b_mode_valid = (0U == p_stream->pending_length)
                           && (0U == p_stream->stripe_index)
                           && ((xxh3_u64_t)p_stream->short_length
                               == p_stream->total_length);
        }

        b_valid = (p_stream->stripe_index < block_stripes)
                  && (b_secret_valid && b_mode_valid);
    }

    return b_valid;
}

/**
 * @brief Validate the arguments of a digest function.
 *
 * @param[in] p_stream Stream, or NULL.
 * @param[in] p_hash   Output object, or NULL.
 *
 * @retval XXH3_STATUS_OK            The digest can be computed.
 * @retval XXH3_STATUS_NULL_POINTER  A pointer is NULL.
 * @retval XXH3_STATUS_INVALID_STATE The stream is not initialized.
 */
static xxh3_status_t digest_status (xxh3_stream_t const * p_stream,
                                    void const *          p_hash)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if ((NULL == p_stream) || (NULL == p_hash))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else if (!stream_is_valid(p_stream))
    {
        status = XXH3_STATUS_INVALID_STATE;
    }
    else
    {
        /* The arguments are usable. */
    }

    return status;
}

/**
 * @brief Secret used once the input exceeds #XXH3_SHORT_INPUT_MAX octets.
 *
 * @param[in] p_stream Valid stream.
 *
 * @return The borrowed secret if any, else the derived secret of a nonzero
 *         seed, else the built-in secret.
 */
static xxh3_byte_t const * long_secret (xxh3_stream_t const * p_stream)
{
    xxh3_byte_t const * p_secret = xxh3_core_default_secret();

    if (NULL != p_stream->p_secret)
    {
        p_secret = p_stream->p_secret;
    }
    else if (0U != p_stream->seed)
    {
        p_secret = p_stream->derived_secret;
    }
    else
    {
        /* A zero seed keeps the built-in secret. */
    }

    return p_secret;
}

/**
 * @brief Secret used while the input fits in the short buffer.
 *
 * @param[in] p_stream Valid stream.
 *
 * @return The borrowed secret of a stream initialized by
 *         xxh3_stream_init_secret(), else the built-in secret.
 */
static xxh3_byte_t const * short_secret (xxh3_stream_t const * p_stream)
{
    xxh3_byte_t const * p_secret = xxh3_core_default_secret();

    if (p_stream->b_short_secret)
    {
        p_secret = p_stream->p_secret;
    }

    return p_secret;
}

/**
 * @brief Size of the secret returned by short_secret().
 *
 * @param[in] p_stream Valid stream.
 *
 * @return The size in octets.
 */
static size_t short_secret_size (xxh3_stream_t const * p_stream)
{
    size_t size = XXH3_DEFAULT_SECRET_SIZE;

    if (p_stream->b_short_secret)
    {
        size = p_stream->secret_size;
    }

    return size;
}

/**
 * @brief Absorb a non-empty piece of input.
 *
 * @param[in,out] p_stream Valid stream.
 * @param[in]     p_data   Input octets, not overlapping the stream.
 * @param[in]     length   Number of input octets, at least 1.
 */
static void absorb (xxh3_stream_t *     p_stream,
                    xxh3_byte_t const * p_data,
                    size_t              length)
{
    /* The total is kept modulo 2^64, as the specification requires. */
    p_stream->total_length += (xxh3_u64_t)length;

    if ((!p_stream->b_long_mode)
        && (length <= (XXH3_SHORT_INPUT_MAX - p_stream->short_length)))
    {
        (void)memcpy(
            &p_stream->short_data[p_stream->short_length], p_data, length);
        p_stream->short_length += length;
    }
    else
    {
        /* The first octet past the short limit switches to long mode. */
        if (!p_stream->b_long_mode)
        {
            p_stream->b_long_mode = true;
            append_long(p_stream, p_stream->short_data, p_stream->short_length);
        }

        append_long(p_stream, p_data, length);
    }
}

/**
 * @brief Feed input to the long-input algorithm.
 *
 * @details The pending stripe is consumed only when more input follows it,
 * and whole stripes are consumed only while at least one octet remains, so
 * the stream always ends an update with 1 to 64 pending octets (or with
 * its previous pending octets when @p length is 0).
 *
 * @param[in,out] p_stream Stream in long mode.
 * @param[in]     p_data   Input octets; may be NULL only when @p length
 *                         is 0.
 * @param[in]     length   Number of input octets.
 */
static void append_long (xxh3_stream_t *     p_stream,
                         xxh3_byte_t const * p_data,
                         size_t              length)
{
    size_t const pending = p_stream->pending_length;

    /* Octets that complete a partial pending stripe; an empty pending
     * stripe is not filled, so that whole stripes are read in place. */
    size_t const room   = (0U == pending) ? 0U : (XXH3_STRIPE_SIZE - pending);
    size_t const copied = (length < room) ? length : room;

    if (0U != copied)
    {
        (void)memcpy(&p_stream->pending_stripe[pending], p_data, copied);
    }

    if (length <= room)
    {
        /* Every octet fits in the pending stripe: keep them all. */
        p_stream->pending_length = pending + length;
    }
    else
    {
        size_t const remaining = length - copied;

        /* Consume whole stripes but keep at least one octet pending. */
        size_t const stripe_count = (remaining - 1U) / XXH3_STRIPE_SIZE;
        size_t const consumed     = stripe_count * XXH3_STRIPE_SIZE;

        /* Query the processor only when some stripe is consumed; the
         * scalar value is never used, as nothing is consumed then. */
        bool const b_consume = (0U != pending) || (0U != stripe_count);
        xxh3_backend_t const backend =
            b_consume ? xxh3_backend_active() : XXH3_BACKEND_SCALAR;

        if (0U != pending)
        {
            consume(p_stream, backend, p_stream->pending_stripe, 1U);
        }

        if (0U != stripe_count)
        {
            consume(p_stream, backend, &p_data[copied], stripe_count);
        }

        p_stream->pending_length = remaining - consumed;
        (void)memcpy(p_stream->pending_stripe,
                     &p_data[copied + consumed],
                     remaining - consumed);
    }
}

/**
 * @brief Accumulate whole stripes and remember the last one.
 *
 * @param[in,out] p_stream     Stream in long mode.
 * @param[in]     backend      Kernel selected for the current call.
 * @param[in]     p_data       @p stripe_count stripes.
 * @param[in]     stripe_count Number of stripes, at least 1.
 */
static void consume (xxh3_stream_t *     p_stream,
                     xxh3_backend_t      backend,
                     xxh3_byte_t const * p_data,
                     size_t              stripe_count)
{
    size_t const last = (stripe_count - 1U) * XXH3_STRIPE_SIZE;

    xxh3_dispatch_accumulate(backend,
                             p_stream->acc,
                             &p_stream->stripe_index,
                             p_data,
                             stripe_count,
                             long_secret(p_stream),
                             p_stream->secret_size,
                             NULL);

    /* The last stripe may supply the start of the final stripe. */
    (void)memcpy(p_stream->previous_stripe, &p_data[last], XXH3_STRIPE_SIZE);
}

/**
 * @brief Compute the accumulators of a digest without changing the stream.
 *
 * @details The final stripe is made of the last input octets: the end of
 * the previous stripe followed by the pending octets.
 *
 * @param[in]  p_stream Valid stream in long mode.
 * @param[out] p_acc    Receives #XXH3_ACCUMULATOR_COUNT accumulators.
 */
static void final_acc (xxh3_stream_t const * p_stream, xxh3_u64_t * p_acc)
{
    size_t const pending                       = p_stream->pending_length;
    size_t const prefix                        = XXH3_STRIPE_SIZE - pending;
    size_t       stripe_index                  = p_stream->stripe_index;
    xxh3_byte_t  last_stripe[XXH3_STRIPE_SIZE] = { 0 };

    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        p_acc[lane] = p_stream->acc[lane];
    }

    if (0U != prefix)
    {
        (void)memcpy(last_stripe, &p_stream->previous_stripe[pending], prefix);
    }

    (void)memcpy(&last_stripe[prefix], p_stream->pending_stripe, pending);

    xxh3_dispatch_accumulate(xxh3_backend_active(),
                             p_acc,
                             &stripe_index,
                             NULL,
                             0U,
                             long_secret(p_stream),
                             p_stream->secret_size,
                             last_stripe);
}

/*** end of file ***/

