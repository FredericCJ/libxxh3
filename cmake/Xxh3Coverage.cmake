# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Line and branch coverage of the library with GCC and gcovr.
#
# With XXH3_COVERAGE on, every target is instrumented and the coverage
# target writes text, Cobertura XML and HTML reports after the tests. It
# fails when line coverage of src/ and inc/ drops below
# XXH3_COVERAGE_MIN_LINES percent.

include_guard(GLOBAL)

option(XXH3_COVERAGE "Instrument the build for gcov coverage" OFF)
set(XXH3_COVERAGE_MIN_LINES "95" CACHE STRING
    "Minimum line coverage in percent enforced by the coverage target")

if(XXH3_COVERAGE)
    if(NOT CMAKE_C_COMPILER_ID STREQUAL "GNU")
        message(FATAL_ERROR "XXH3_COVERAGE needs GCC")
    endif()
    add_compile_options(--coverage -fprofile-update=atomic)
    add_link_options(--coverage)

    # gcov must come from the same GCC release as the compiler.
    string(REGEX MATCH "^[0-9]+" xxh3_gcc_major "${CMAKE_C_COMPILER_VERSION}")
    find_program(XXH3_GCOV NAMES "gcov-${xxh3_gcc_major}" gcov REQUIRED)
    find_program(XXH3_GCOVR NAMES gcovr REQUIRED)

    set(xxh3_report_dir "${CMAKE_BINARY_DIR}/coverage")
    add_custom_target(coverage
        COMMAND "${CMAKE_COMMAND}" -E make_directory "${xxh3_report_dir}"
        COMMAND "${XXH3_GCOVR}"
            --root "${libxxh3_SOURCE_DIR}"
            --object-directory "${CMAKE_BINARY_DIR}"
            --gcov-executable "${XXH3_GCOV}"
            --filter "${libxxh3_SOURCE_DIR}/src/"
            --filter "${libxxh3_SOURCE_DIR}/inc/"
            --txt "${xxh3_report_dir}/coverage.txt"
            --cobertura "${xxh3_report_dir}/coverage.xml"
            --html-details "${xxh3_report_dir}/index.html"
            --print-summary
            --fail-under-line "${XXH3_COVERAGE_MIN_LINES}"
        WORKING_DIRECTORY "${CMAKE_BINARY_DIR}"
        COMMENT "Writing coverage reports to ${xxh3_report_dir}"
        VERBATIM)
endif()
