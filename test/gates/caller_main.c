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
 * @brief Program that calls the compliant twin of the gate fixtures.
 *
 * @details The MISRA C gate checks compliant.c with this second
 * translation unit, so that the functions with external linkage are
 * used outside the file that defines them (MISRA C Rule 8.7).
 */

#include "compliant.h"

#include "libxxh3/xxh3.h"

/**
 * @brief Add three octets to a new state.
 *
 * @return 0 when every call succeeds, 1 otherwise.
 */
int main (void)
{
    static constexpr xxh3_byte_t g_octets[] = { 1U, 2U, 3U };

    compliant_state_t state       = { 0U, 0U };
    int               exit_status = 1;
    xxh3_status_t     status      = compliant_init(&state);

    /* compliant_add() changes the state: not in an && operand (Rule 13.5). */
    if (XXH3_STATUS_OK == status)
    {
        status = compliant_add(&state, g_octets, sizeof(g_octets));
    }

    if (XXH3_STATUS_OK == status)
    {
        exit_status = 0;
    }

    return exit_status;
}

/*** end of file ***/

