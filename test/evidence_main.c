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
 * @brief Evidence of the kernels that a test run can exercise.
 *
 * @details Usage: evidence_main
 *
 * Prints one line, "evidence: " followed by a JSON object that describes
 * the library as this process sees it:
 * - "library": the version that the library reports;
 * - "active": the backend that the automatic selection picks;
 * - "available": the backends that can run here;
 * - "required": the backends that XXH3_TEST_REQUIRE_BACKENDS requires.
 * CTest runs it with the same emulator or launcher as the other tests, so
 * on an emulated processor it reports what that processor offers.
 * tools/validation_report.py reads the line from the JUnit report of the
 * test run.
 *
 * Deviation DEV-07: host program; it uses stdio.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "test_support.h"

static void print_backends (char const * p_key,
                            bool (*p_select)(xxh3_backend_t backend));

/**
 * @brief Print the evidence line.
 *
 * @return EXIT_SUCCESS, or EXIT_FAILURE when the output cannot be written.
 */
int main (void)
{
    int status = EXIT_FAILURE;

    (void)printf("evidence: {\"library\": \"%s\", \"active\": \"%s\"",
                 xxh3_version_string(),
                 xxh3_backend_name(xxh3_backend_active()));
    print_backends("available", &xxh3_backend_is_available);
    print_backends("required", &test_backend_is_required);
    (void)printf("}\n");

    if ((0 == fflush(stdout)) && (0 == ferror(stdout)))
    {
        status = EXIT_SUCCESS;
    }

    return status;
}

/**
 * @brief Print a member whose value is the list of the selected backends.
 *
 * @param[in] p_key    Name of the member.
 * @param[in] p_select Predicate that selects a backend.
 */
static void print_backends (char const * p_key,
                            bool (*p_select)(xxh3_backend_t backend))
{
    char const * p_separator = "";

    (void)printf(", \"%s\": [", p_key);
    for (size_t index = 0U; index < test_backend_count(); index++)
    {
        xxh3_backend_t const backend = test_backend_at(index);

        if ((*p_select)(backend))
        {
            (void)printf("%s\"%s\"", p_separator, xxh3_backend_name(backend));
            p_separator = ", ";
        }
    }
    (void)printf("]");
}

/*** end of file ***/

