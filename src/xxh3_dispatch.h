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
 * @brief Routing of stripe accumulation to the active kernel (private).
 *
 * @details Every kernel module provides the two operations declared here,
 * with identical contracts, under its own prefix. This module calls the
 * selected kernel directly: there is no table of function pointers, which
 * keeps the call graph statically analyzable.
 */

#ifndef XXH3_DISPATCH_H
#define XXH3_DISPATCH_H

#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"

/**
 * @brief Accumulate stripes into the accumulators.
 *
 * @details Processes @p stripe_count regular stripes starting at block
 * position @p *p_stripe_index, scrambling the accumulators at each block
 * end, then the optional last stripe, which never triggers a scramble.
 *
 * The caller selects the kernel, so that one library call that dispatches
 * stripes several times queries the processor only once. A value that
 * names no kernel of this build runs the scalar kernel, which computes the
 * same result.
 *
 * @pre @p backend was returned by xxh3_backend_active() during the current
 *      library call, @p secret_size is at least #XXH3_MIN_SECRET_SIZE and
 *      @p *p_stripe_index is below xxh3_core_stripes_per_block().
 *
 * @param[in]     backend        Kernel to run.
 * @param[in,out] p_acc          #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in,out] p_stripe_index Stripe position within the current block.
 * @param[in]     p_data         @p stripe_count stripes; may be NULL only
 *                               when @p stripe_count is 0.
 * @param[in]     stripe_count   Number of regular stripes.
 * @param[in]     p_secret       Secret of @p secret_size octets.
 * @param[in]     secret_size    Secret size.
 * @param[in]     p_last_stripe  Last stripe of the input, or NULL.
 */
void xxh3_dispatch_accumulate (xxh3_backend_t      backend,
                               xxh3_u64_t *        p_acc,
                               size_t *            p_stripe_index,
                               xxh3_byte_t const * p_data,
                               size_t              stripe_count,
                               xxh3_byte_t const * p_secret,
                               size_t              secret_size,
                               xxh3_byte_t const * p_last_stripe);

/**
 * @brief Derive a secret from a base secret and a seed.
 *
 * @details Adds the seed to the even 64-bit words of the base secret and
 * subtracts it from the odd ones, modulo 2^64.
 *
 * @param[in]  seed     Seed value.
 * @param[in]  p_base   #XXH3_DEFAULT_SECRET_SIZE octets.
 * @param[out] p_secret Receives #XXH3_DEFAULT_SECRET_SIZE octets.
 */
void xxh3_dispatch_derive_secret (xxh3_u64_t          seed,
                                  xxh3_byte_t const * p_base,
                                  xxh3_byte_t *       p_secret);

#endif /* XXH3_DISPATCH_H */

/*** end of file ***/

