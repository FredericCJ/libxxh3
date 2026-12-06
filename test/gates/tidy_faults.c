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
 * @brief Seeded faults for the tidy gate (clang-tidy).
 *
 * @details A copy of compliant.c with three faults: a variable name that
 * breaks the naming rules, the same operand on both sides of && and a loop
 * body without braces. The gate must reject it with exactly the diagnostics of
 * tidy_faults.c.expect (see tools/check_gates.py).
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

    /* Seeded fault: the same operand on both sides of &&. */
    if ((NULL == p_state) || ((NULL == p_data) && (NULL == p_data)))
    {
        status = XXH3_STATUS_NULL_POINTER;
    }
    else
    {
        /* Seeded fault: a variable name in camel case. */
        size_t Remaining = length;

        /* Seeded fault: a loop body without braces. */
        for (size_t index = 0U; index < Remaining; index++)
            p_state->total += value_of(p_data[index]);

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
static compliant_value_t value_of (xxh3_byte_t octet)
{
    /* The cast widens an unsigned value: it cannot change. */
    return (compliant_value_t)octet & COMPLIANT_OCTET_MASK;
}

/*** end of file ***/

