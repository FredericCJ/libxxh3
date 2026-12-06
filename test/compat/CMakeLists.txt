# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Existing consumers of a release, for the test of a newer library.
#
# This project builds programs of a baseline release from that release's
# own sources (XXH3_COMPAT_SOURCE), against its installed CMake package:
#   compat.api         its API test: every status code of every function;
#   compat.regression  its regression test: the golden vectors, one-shot
#                      and streamed;
#   compat.example     its usage example.
# They only use the public interface, and they link the shared library.
# ci/check_abi.sh runs them once against the baseline library, then
# against the candidate library alone, as an application built for the
# baseline would run after an upgrade. The API test runs through
# run_api.cmake: against a later library, its checks of the version must
# fail, and only they may.
#
# Usage:
#   cmake -S test/compat -B BUILD -Dlibxxh3_DIR=<baseline package dir>
#       -DXXH3_COMPAT_SOURCE=<baseline sources>
#       -DXXH3_COMPAT_VERSION=<baseline version>

cmake_minimum_required(VERSION 3.25)
project(libxxh3_compat LANGUAGES C)

set(XXH3_COMPAT_SOURCE "" CACHE PATH "Source tree of the baseline release")
set(XXH3_COMPAT_VERSION "" CACHE STRING "Version of the baseline release")
if(NOT EXISTS "${XXH3_COMPAT_SOURCE}/test/api_main.c")
    message(
        FATAL_ERROR
        "XXH3_COMPAT_SOURCE: no release sources in '${XXH3_COMPAT_SOURCE}'"
    )
endif()
if(NOT XXH3_COMPAT_VERSION MATCHES "^[0-9]+\\.[0-9]+\\.[0-9]+$")
    message(
        FATAL_ERROR
        "XXH3_COMPAT_VERSION: '${XXH3_COMPAT_VERSION}' is not a release"
    )
endif()

# The package of exactly that release, with its shared library.
find_package(
    libxxh3
    ${XXH3_COMPAT_VERSION}
    EXACT
    REQUIRED
    CONFIG
    COMPONENTS shared
)

set(CMAKE_C_STANDARD 23)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
enable_testing()

set(xxh3_compat_tests "${XXH3_COMPAT_SOURCE}/test")
add_library(
    xxh3_compat_support
    STATIC
    "${xxh3_compat_tests}/golden_vectors.c"
    "${xxh3_compat_tests}/test_support.c"
)
target_include_directories(xxh3_compat_support PUBLIC "${xxh3_compat_tests}")
target_link_libraries(xxh3_compat_support PUBLIC libxxh3::xxh3_shared)

foreach(xxh3_program IN ITEMS api regression)
    add_executable(
        xxh3_compat_${xxh3_program}
        "${xxh3_compat_tests}/${xxh3_program}_main.c"
    )
    target_link_libraries(
        xxh3_compat_${xxh3_program}
        PRIVATE xxh3_compat_support
    )
endforeach()

# The baseline version and the emulator, if any, for run_api.cmake. CTest
# adds the emulator only to a test whose command is a target.
set(xxh3_compat_settings "${CMAKE_CURRENT_BINARY_DIR}/compat_settings.cmake")
file(
    CONFIGURE
    OUTPUT "${xxh3_compat_settings}"
    CONTENT
        "set(XXH3_COMPAT_VERSION [==[@XXH3_COMPAT_VERSION@]==])
set(XXH3_COMPAT_EMULATOR [==[@CMAKE_CROSSCOMPILING_EMULATOR@]==])
"
    @ONLY
)
add_test(
    NAME compat.api
    COMMAND
        "${CMAKE_COMMAND}"
        "-DXXH3_COMPAT_PROGRAM=$<TARGET_FILE:xxh3_compat_api>"
        "-DXXH3_COMPAT_SETTINGS=${xxh3_compat_settings}" -P
        "${CMAKE_CURRENT_SOURCE_DIR}/run_api.cmake"
)
add_test(NAME compat.regression COMMAND xxh3_compat_regression)

add_executable(
    xxh3_compat_example
    "${XXH3_COMPAT_SOURCE}/example/example_main.c"
)
target_link_libraries(xxh3_compat_example PRIVATE libxxh3::xxh3_shared)
add_test(NAME compat.example COMMAND xxh3_compat_example)
