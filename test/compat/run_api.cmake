# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Run the API test of a baseline release, built as an existing consumer
# (test/compat), and judge its result.
#
# Usage, as CTest runs it:
#   cmake -DXXH3_COMPAT_PROGRAM=<program>
#       -DXXH3_COMPAT_SETTINGS=<settings file> -P run_api.cmake
# The settings file sets XXH3_COMPAT_VERSION, the version of the baseline,
# and XXH3_COMPAT_EMULATOR, the command that runs the program on another
# architecture, or nothing.
#
# The program passes when it exits with status 0. One kind of failure is
# expected: the API test checks that the library reports the version of
# the headers that the program was built with, in its checks "version"
# (xxh3_version_number) and, from 1.1.0 on, "version string"
# (xxh3_version_string). A later library reports its own version, as
# doc/compatibility.md says, so these checks fail against it. When the
# environment variable XXH3_COMPAT_CANDIDATE_VERSION names a version other
# than the baseline's, the program also passes when it exits with status
# 1, its error output reports only failures of these checks, at least
# one, and its summary counts as many failures. Any other result fails.

cmake_minimum_required(VERSION 3.25)

foreach(xxh3_variable IN ITEMS XXH3_COMPAT_PROGRAM XXH3_COMPAT_SETTINGS)
    if(NOT DEFINED ${xxh3_variable})
        message(FATAL_ERROR "run_api.cmake: ${xxh3_variable} is not set")
    endif()
endforeach()
include("${XXH3_COMPAT_SETTINGS}")

execute_process(
    COMMAND ${XXH3_COMPAT_EMULATOR} "${XXH3_COMPAT_PROGRAM}"
    RESULT_VARIABLE xxh3_status
    OUTPUT_VARIABLE xxh3_output
    ERROR_VARIABLE xxh3_errors
    ECHO_OUTPUT_VARIABLE
    ECHO_ERROR_VARIABLE
)
if("${xxh3_status}" STREQUAL "0")
    return()
endif()

set(xxh3_candidate "$ENV{XXH3_COMPAT_CANDIDATE_VERSION}")
if(
    "${xxh3_candidate}" STREQUAL ""
    OR "${xxh3_candidate}" STREQUAL "${XXH3_COMPAT_VERSION}"
)
    message(FATAL_ERROR "run_api.cmake: the API test failed: ${xxh3_status}")
endif()
if(NOT "${xxh3_status}" STREQUAL "1")
    message(
        FATAL_ERROR
        "run_api.cmake: the API test ended with '${xxh3_status}', not 1"
    )
endif()
if(
    NOT "${xxh3_output}"
        MATCHES
        "^FAIL: [a-z]+: ([0-9]+) of [0-9]+ checks failed\n$"
)
    message(FATAL_ERROR "run_api.cmake: unexpected summary: ${xxh3_output}")
endif()
set(xxh3_count "${CMAKE_MATCH_1}")

string(REGEX REPLACE "\n$" "" xxh3_errors "${xxh3_errors}")
string(REPLACE "\n" ";" xxh3_lines "${xxh3_errors}")
set(xxh3_failed "")
foreach(xxh3_line IN LISTS xxh3_lines)
    if(xxh3_line MATCHES "^FAIL: (version|version string) \\(case [0-9]+\\)$")
        list(APPEND xxh3_failed "${CMAKE_MATCH_1}")
    else()
        message(
            FATAL_ERROR
            "run_api.cmake: not a failure of a version check: '${xxh3_line}'"
        )
    endif()
endforeach()
list(LENGTH xxh3_failed xxh3_number)
if(xxh3_number EQUAL 0 OR NOT xxh3_number EQUAL xxh3_count)
    message(
        FATAL_ERROR
        "run_api.cmake: ${xxh3_number} version checks reported, "
        "${xxh3_count} failures counted"
    )
endif()
list(JOIN xxh3_failed ", " xxh3_names)
message(
    STATUS
    "run_api.cmake: the library ${xxh3_candidate} is not the baseline "
    "${XXH3_COMPAT_VERSION}; only the version checks failed (${xxh3_names})"
)
