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
 * @brief Interface of the style gate fixture (private).
 *
 * @details A copy of compliant.h, renamed, so that style_faults.c has a
 * header of its own (BARR-C:2018 rule 4.2.a): the style gate then reports
 * only the faults seeded into style_faults.c.
 */

#ifndef STYLE_FAULTS_H
#define STYLE_FAULTS_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

/**
 * @brief State of the module, owned by the caller.
 */
typedef struct
{
    xxh3_u64_t total; /**< Sum of the octets seen so far, modulo 2^64. */
    size_t     calls; /**< Number of successful calls to style_faults_add(). */
} style_faults_state_t;

/**
 * @brief Prepare a state for use.
 *
 * @param[out] p_state State to initialize.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when @p p_state is
 *         NULL.
 */
[[nodiscard]] xxh3_status_t style_faults_init (style_faults_state_t * p_state);

/**
 * @brief Add octets to the total of a state.
 *
 * @param[in,out] p_state State prepared by style_faults_init().
 * @param[in]     p_data  Octets to add; may be NULL only when @p length is
 *                        0.
 * @param[in]     length  Number of octets.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when a required
 *         pointer is NULL; the state is then unchanged.
 */
[[nodiscard]] xxh3_status_t style_faults_add (style_faults_state_t * p_state,
                                              xxh3_byte_t const *    p_data,
                                              size_t                 length);

#endif /* STYLE_FAULTS_H */

/*** end of file ***/

