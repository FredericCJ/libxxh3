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
 * @brief Compliant twin of the gate fixtures (private).
 *
 * @details Every quality gate must accept this module and compliant.c:
 * they follow the coding standard, as doc/templates/ does. The other
 * fixtures of test/gates/ seed faults into copies of them; see
 * tools/check_gates.py.
 */

#ifndef COMPLIANT_H
#define COMPLIANT_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

/**
 * @brief State of the module, owned by the caller.
 */
typedef struct
{
    xxh3_u64_t total; /**< Sum of the octets seen so far, modulo 2^64. */
    size_t     calls; /**< Number of successful calls to compliant_add(). */
} compliant_state_t;

/**
 * @brief Prepare a state for use.
 *
 * @param[out] p_state State to initialize.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when @p p_state is
 *         NULL.
 */
[[nodiscard]] xxh3_status_t compliant_init (compliant_state_t * p_state);

/**
 * @brief Add octets to the total of a state.
 *
 * @param[in,out] p_state State prepared by compliant_init().
 * @param[in]     p_data  Octets to add; may be NULL only when @p length is
 *                        0.
 * @param[in]     length  Number of octets.
 *
 * @return #XXH3_STATUS_OK, or #XXH3_STATUS_NULL_POINTER when a required
 *         pointer is NULL; the state is then unchanged.
 */
[[nodiscard]] xxh3_status_t compliant_add (compliant_state_t * p_state,
                                           xxh3_byte_t const * p_data,
                                           size_t              length);

#endif /* COMPLIANT_H */

/*** end of file ***/

