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
 * @brief AVX-512F kernel of the long-input algorithm (private).
 *
 * @details The declarations are plain C so that the baseline dispatcher can
 * include them; only avx512_xxh3.c is compiled for AVX-512F. Call these
 * functions only when xxh3_backend_is_available() reports
 * #XXH3_BACKEND_AVX512. The contracts are those of xxh3_dispatch.h.
 */

#ifndef AVX512_XXH3_H
#define AVX512_XXH3_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

/**
 * @brief Accumulate stripes; see xxh3_dispatch_accumulate().
 *
 * @param[in,out] p_acc          #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in,out] p_stripe_index Stripe position within the current block.
 * @param[in]     p_data         Regular stripes, or NULL if none.
 * @param[in]     stripe_count   Number of regular stripes.
 * @param[in]     p_secret       Secret of @p secret_size octets.
 * @param[in]     secret_size    Secret size.
 * @param[in]     p_last_stripe  Last stripe of the input, or NULL.
 */
void avx512_xxh3_accumulate (xxh3_u64_t *        p_acc,
                             size_t *            p_stripe_index,
                             xxh3_byte_t const * p_data,
                             size_t              stripe_count,
                             xxh3_byte_t const * p_secret,
                             size_t              secret_size,
                             xxh3_byte_t const * p_last_stripe);

/**
 * @brief Derive a secret; see xxh3_dispatch_derive_secret().
 *
 * @param[in]  seed     Seed value.
 * @param[in]  p_base   #XXH3_DEFAULT_SECRET_SIZE octets.
 * @param[out] p_secret Receives #XXH3_DEFAULT_SECRET_SIZE octets.
 */
void avx512_xxh3_derive_secret (xxh3_u64_t          seed,
                                xxh3_byte_t const * p_base,
                                xxh3_byte_t *       p_secret);

#endif /* AVX512_XXH3_H */

/*** end of file ***/

