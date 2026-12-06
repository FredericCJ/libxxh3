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
 * @brief A limit of the misra gate (cppcheck, MISRA C addon): operands of
 * type unsigned _BitInt(N).
 *
 * @details A copy of compliant.c whose value_of() has two faults, each
 * seeded twice: on unsigned _BitInt(64) operands, then on unsigned long
 * long ones. A signed operand meets an unsigned one (MISRA C Rule 10.4),
 * and a value is shifted by its width (Rule 12.2). cppcheck 2.19 reports
 * the faults only on the unsigned long long operands: it analyses no
 * expression with a _BitInt operand, with its MISRA addon or with its own
 * checks. misra_bitint.c.expect lists exactly what it reports. If a later
 * cppcheck reports the faults on _BitInt operands too, the gate fails, and
 * the MISRA plan (C23 adaptations) must be updated.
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
        for (size_t index = 0U; index < length; index++)
        {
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
static compliant_value_t value_of (xxh3_byte_t octet)
{
    int const step = 1;

    /* The casts widen an unsigned value: it cannot change. */
    /* Seeded, not reported: unsigned _BitInt(64) plus int (Rule 10.4). */
    compliant_value_t const wide = (compliant_value_t)octet + step;
    /* Seeded, reported: unsigned long long plus int (Rule 10.4). */
    unsigned long long const basic = (unsigned long long)octet + step;

    /* Seeded, not reported: a shift by the width of the operand (12.2). */
    compliant_value_t const wide_shifted = wide << 64U;
    /* Seeded, reported: the same shift of unsigned long long (12.2). */
    unsigned long long const basic_shifted = basic << 64U;

    /* The casts convert between unsigned 64-bit types: they are exact. */
    return (wide ^ wide_shifted ^ (compliant_value_t)basic
            ^ (compliant_value_t)basic_shifted)
           & COMPLIANT_OCTET_MASK;
}

/*** end of file ***/

