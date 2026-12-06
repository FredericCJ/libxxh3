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
 * @brief Seeded faults for the style gate (BARR-C:2018).
 *
 * @details A copy of compliant.c, renamed, with three faults: a cast without
 * a comment, a continue statement and a tab character. The gate must reject
 * it with exactly the diagnostics of style_faults.c.expect (see
 * tools/check_gates.py).
 */

#include "style_faults.h"

#include <stddef.h>

#include "libxxh3/xxh3.h"

/** Value of one octet in the total. */
typedef xxh3_u64_t style_faults_value_t;

/** Bits of an unsigned char that form an octet, even when CHAR_BIT > 8. */
#define STYLE_FAULTS_OCTET_MASK (0xFFU)

static style_faults_value_t value_of (xxh3_byte_t octet);

xxh3_status_t style_faults_init (style_faults_state_t * p_state)
{
    /* Total of a state that has seen no octet (MISRA C Rule 8.9). */
    static constexpr xxh3_u64_t g_initial_total = 0U;

    xxh3_status_t status = XXH3_STATUS_NULL_POINTER;

    if (NULL != p_state)
    {
        p_state->total = g_initial_total;
        p_state->calls = 0U;
        status         = XXH3_STATUS_OK;
    }

    return status;
}

xxh3_status_t style_faults_add (style_faults_state_t * p_state,
                                xxh3_byte_t const *    p_data,
                                size_t                 length)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if ((NULL == p_state) || ((NULL == p_data) && (0U != length)))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else
    {
        for (size_t index = 0U; index < length; index++)
        {
            if (0U == p_data[index])
            {
                continue;
            }

            /* The total wraps modulo 2^64 by design (CERT INT30-C, EX1). */
            p_state->total += value_of(p_data[index]);
        }

	p_state->calls++;
    }

    return status;
}

/**
 * @brief Value of one octet in the total.
 *
 * @param[in] octet Octet, in the low-order bits of an unsigned char.
 *
 * @return The octet as a 64-bit value.
 */
static style_faults_value_t value_of (xxh3_byte_t octet)
{
    return (style_faults_value_t)octet & STYLE_FAULTS_OCTET_MASK;
}

/*** end of file ***/

