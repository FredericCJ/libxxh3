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
 * @brief Portable ISO C23 kernel of the long-input algorithm (private).
 *
 * @details Implements the "Stripe accumulation" and "Scrambling" steps of
 * the xxHash format specification v0.2.0, one 64-bit lane at a time.
 * Arithmetic wraps modulo 2^64 by design (CERT INT30-C, exception 1).
 */

#include "scalar_xxh3.h"

#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

static inline void accumulate_stripe (xxh3_u64_t *        p_acc,
                                      xxh3_byte_t const * p_stripe,
                                      xxh3_byte_t const * p_secret);
static inline void scramble (xxh3_u64_t * p_acc, xxh3_byte_t const * p_secret);

void scalar_xxh3_accumulate (xxh3_u64_t *        p_acc,
                             size_t *            p_stripe_index,
                             xxh3_byte_t const * p_data,
                             size_t              stripe_count,
                             xxh3_byte_t const * p_secret,
                             size_t              secret_size,
                             xxh3_byte_t const * p_last_stripe)
{
    size_t const block_stripes   = xxh3_core_stripes_per_block(secret_size);
    size_t const scramble_offset = secret_size - XXH3_STRIPE_SIZE;
    size_t       position        = *p_stripe_index;

    for (size_t stripe = 0U; stripe < stripe_count; stripe++)
    {
        accumulate_stripe(p_acc,
                          &p_data[stripe * XXH3_STRIPE_SIZE],
                          &p_secret[position * XXH3_SECRET_CONSUME_RATE]);
        position++;

        if (block_stripes == position)
        {
            scramble(p_acc, &p_secret[scramble_offset]);
            position = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        accumulate_stripe(
            p_acc,
            p_last_stripe,
            &p_secret[scramble_offset - XXH3_SECRET_LASTACC_START]);
    }

    *p_stripe_index = position;
}

void scalar_xxh3_derive_secret (xxh3_u64_t          seed,
                                xxh3_byte_t const * p_base,
                                xxh3_byte_t *       p_secret)
{
    size_t const word_count = XXH3_DEFAULT_SECRET_SIZE / XXH3_LANE_SIZE;

    /* Words alternate: the seed is added to even words, subtracted from
     * odd words. */
    for (size_t word = 0U; word < word_count; word += 2U)
    {
        size_t const even = word * XXH3_LANE_SIZE;
        size_t const odd  = even + XXH3_LANE_SIZE;

        xxh3_core_write_le64(&p_secret[even],
                             xxh3_core_read_le64(&p_base[even]) + seed);
        xxh3_core_write_le64(&p_secret[odd],
                             xxh3_core_read_le64(&p_base[odd]) - seed);
    }
}

/**
 * @brief Accumulate one stripe into the eight accumulators.
 *
 * @param[in,out] p_acc    #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in]     p_stripe #XXH3_STRIPE_SIZE input octets.
 * @param[in]     p_secret #XXH3_STRIPE_SIZE secret octets.
 */
static inline void accumulate_stripe (xxh3_u64_t *        p_acc,
                                      xxh3_byte_t const * p_stripe,
                                      xxh3_byte_t const * p_secret)
{
    xxh3_u64_t const mask32 = 0xFFFFFFFFU;

    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        size_t const     offset = lane * XXH3_LANE_SIZE;
        xxh3_u64_t const value  = xxh3_core_read_le64(&p_stripe[offset]);
        xxh3_u64_t const keyed = value ^ xxh3_core_read_le64(&p_secret[offset]);

        /* Each lane feeds its neighbour: lane index exclusive-or 1. */
        p_acc[lane ^ 1U] += value;
        p_acc[lane] += (keyed & mask32) * (keyed >> 32U);
    }
}

/**
 * @brief Scramble the eight accumulators at the end of a block.
 *
 * @param[in,out] p_acc    #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in]     p_secret #XXH3_STRIPE_SIZE secret octets.
 */
static inline void scramble (xxh3_u64_t * p_acc, xxh3_byte_t const * p_secret)
{
    xxh3_u64_t const prime = XXH3_PRIME32_1;

    for (size_t lane = 0U; lane < XXH3_ACCUMULATOR_COUNT; lane++)
    {
        xxh3_u64_t const value = p_acc[lane];
        xxh3_u64_t const key =
            xxh3_core_read_le64(&p_secret[lane * XXH3_LANE_SIZE]);

        p_acc[lane] = ((value ^ (value >> 47U)) ^ key) * prime;
    }
}

/*** end of file ***/

