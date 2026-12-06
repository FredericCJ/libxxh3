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
 * @brief Seeded faults for the warnings gate (compiler).
 *
 * @details A copy of compliant.c with four faults that the warning options
 * of the library turn into errors: a cast that drops a const qualifier, a
 * signed value added to an unsigned size_t and to an unsigned _BitInt(64),
 * and an external function without a prototype. The gate must reject it
 * with exactly the diagnostics of warning_faults.c.expect (see
 * tools/check_gates.py). The _BitInt fault shows that the compilers check
 * the operands that cppcheck does not (see misra_bitint.c).
 */

#include "compliant.h"

#include <stddef.h>

#include "libxxh3/xxh3.h"

/** Value of one octet in the total. */
typedef xxh3_u64_t compliant_value_t;

/** Bits of an unsigned char that form an octet, even when CHAR_BIT > 8. */
#define COMPLIANT_OCTET_MASK (0xFFU)

static compliant_value_t value_of (xxh3_byte_t octet);

xxh3_status_t compliant_init (compliant_state_t * p_state)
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

xxh3_status_t compliant_add (compliant_state_t * p_state,
                             xxh3_byte_t const * p_data,
                             size_t              length)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if ((NULL == p_state) || ((NULL == p_data) && (0U != length)))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else
    {
        /* Seeded fault: the cast drops the const qualifier. */
        xxh3_byte_t * p_octets = (xxh3_byte_t *)p_data;
        int           step     = 1;

        for (size_t index = 0U; index < length; index++)
        {
            /* The total wraps modulo 2^64 by design (CERT INT30-C, EX1). */
            p_state->total += value_of(p_octets[index]);
        }

        /* Seeded fault: a signed step added to an unsigned count. */
        p_state->calls += step;
        /* Seeded fault: the same step added to an unsigned _BitInt(64). */
        p_state->total += step;
    }

    return status;
}

/**
 * @brief Forget the octets that a state has seen.
 *
 * Seeded fault: an external function without a prototype.
 *
 * @param[out] p_state State to reset; must not be NULL.
 */
void compliant_reset (compliant_state_t * p_state)
{
    p_state->total = 0U;
    p_state->calls = 0U;
}

/**
 * @brief Value of one octet in the total.
 *
 * @param[in] octet Octet, in the low-order bits of an unsigned char.
 *
 * @return The octet as a 64-bit value.
 */
static compliant_value_t value_of (xxh3_byte_t octet)
{
    /* The cast widens an unsigned value: it cannot change. */
    return (compliant_value_t)octet & COMPLIANT_OCTET_MASK;
}

/*** end of file ***/

