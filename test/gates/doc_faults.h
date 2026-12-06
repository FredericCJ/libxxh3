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
 * @brief Seeded faults for the docs gate (Doxygen) (private).
 *
 * @details A copy of compliant.h, renamed, with three faults: a parameter
 * without a description, a description of a parameter that does not exist
 * and a function without documentation. The gate must reject it with
 * exactly the diagnostics of doc_faults.h.expect (see tools/check_gates.py).
 */

#ifndef DOC_FAULTS_H
#define DOC_FAULTS_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

/**
 * @brief State of the module, owned by the caller.
 */
typedef struct
{
    xxh3_u64_t total; /**< Sum of the octets seen so far, modulo 2^64. */
    size_t     calls; /**< Number of successful calls to doc_faults_add(). */
} doc_faults_state_t;

/**
 * @brief Prepare a state for use.
 *
 * @param[out] p_status State to initialize.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when @p p_state is
 *         NULL.
 */
[[nodiscard]] xxh3_status_t doc_faults_init (doc_faults_state_t * p_state);

/**
 * @brief Add octets to the total of a state.
 *
 * @param[in,out] p_state State prepared by doc_faults_init().
 * @param[in]     p_data  Octets to add; may be NULL only when @p length is
 *                        0.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when a required
 *         pointer is NULL; the state is then unchanged.
 */
[[nodiscard]] xxh3_status_t doc_faults_add (doc_faults_state_t * p_state,
                                            xxh3_byte_t const *  p_data,
                                            size_t               length);

[[nodiscard]] xxh3_status_t doc_faults_reset (doc_faults_state_t * p_state);

#endif /* DOC_FAULTS_H */

/*** end of file ***/

