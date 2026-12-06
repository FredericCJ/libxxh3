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
 * @brief Seeded faults for the misra gate (cppcheck, MISRA C addon).
 *
 * @details A copy of compliant.c with three faults: a second return
 * statement, an if statement without braces and a modified parameter. The
 * gate checks it with the library sources and caller_main.c; it must reject
 * it with exactly the diagnostics of misra_faults.c.expect (see
 * tools/check_gates.py).
 */

#include "compliant.h"

#include <stddef.h>
#include <stdint.h>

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

    if (NULL == p_state)
    {
        /* Seeded fault: a second exit from the function. */
        return XXH3_STATUS_NULL_POINTER;
    }

    p_state->total = g_initial_total;
    p_state->calls = 0U;

    return XXH3_STATUS_OK;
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
        while (0U != length)
        {
            /* Seeded fault: the parameter is modified. */
            length--;

            /* The total wraps modulo 2^64 by design (CERT INT30-C, EX1). */
            p_state->total += value_of(p_data[length]);
        }

        /* Seeded fault: the if statement has no braces. */
        if (SIZE_MAX != p_state->calls)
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

