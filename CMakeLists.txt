# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

cmake_minimum_required(VERSION 3.25)

# The public header holds the only copy of the version number.
file(
    STRINGS "${CMAKE_CURRENT_SOURCE_DIR}/inc/libxxh3/xxh3.h"
    xxh3_version_lines
    REGEX "^#define XXH3_VERSION_(MAJOR|MINOR|PATCH) \\([0-9]+U\\)$"
)
foreach(xxh3_line IN LISTS xxh3_version_lines)
    if(xxh3_line MATCHES "XXH3_VERSION_([A-Z]+) \\(([0-9]+)U\\)")
        set(xxh3_version_${CMAKE_MATCH_1} "${CMAKE_MATCH_2}")
    endif()
endforeach()
foreach(xxh3_part IN ITEMS MAJOR MINOR PATCH)
    if(NOT DEFINED xxh3_version_${xxh3_part})
        message(FATAL_ERROR "XXH3_VERSION_${xxh3_part} not found in xxh3.h")
    endif()
endforeach()

project(
    libxxh3
    VERSION "${xxh3_version_MAJOR}.${xxh3_version_MINOR}.${xxh3_version_PATCH}"
    DESCRIPTION "XXH3 non-cryptographic hash functions in ISO C23"
    HOMEPAGE_URL "https://github.com/FredericCJ/libxxh3"
    LANGUAGES C
)

list(APPEND CMAKE_MODULE_PATH "${libxxh3_SOURCE_DIR}/cmake")

# Strict ISO C23 everywhere: no GNU dialect.
set(CMAKE_C_STANDARD 23)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)

option(XXH3_BUILD_STATIC "Build the static library" ON)
option(XXH3_BUILD_SHARED "Build the shared library" ON)
option(XXH3_BUILD_TESTS "Build and register the tests" ${PROJECT_IS_TOP_LEVEL})
option(XXH3_BUILD_EXAMPLES "Build the usage example" ${PROJECT_IS_TOP_LEVEL})
option(XXH3_BUILD_BENCHMARKS "Build the throughput benchmarks" OFF)
option(XXH3_BUILD_DOCS "Add the docs target (needs Doxygen)" OFF)
option(XXH3_REFERENCE_TESTS "Compare results with libxxhash" OFF)
option(
    XXH3_FORCE_LIMB_MULTIPLICATION
    "Use 32-bit limb products even if unsigned _BitInt(128) exists"
    OFF
)
option(
    XXH3_INSTALL
    "Generate the install and package rules"
    ${PROJECT_IS_TOP_LEVEL}
)
set(XXH3_GATES
    ""
    CACHE STRING
    "Quality gates to test on seeded faults (see test/gates)"
)

if(NOT XXH3_BUILD_STATIC AND NOT XXH3_BUILD_SHARED)
    message(FATAL_ERROR "Enable XXH3_BUILD_STATIC, XXH3_BUILD_SHARED or both")
endif()

include(GNUInstallDirs)
include(Xxh3Warnings)
include(Xxh3Sanitizers)
include(Xxh3Coverage)
include(Xxh3Backends)

add_subdirectory(src)

if(XXH3_BUILD_TESTS OR NOT XXH3_GATES STREQUAL "")
    enable_testing()
endif()
if(XXH3_BUILD_TESTS)
    add_subdirectory(test)
endif()
if(XXH3_BUILD_EXAMPLES)
    add_subdirectory(example)
endif()
if(XXH3_BUILD_BENCHMARKS)
    add_subdirectory(bench)
endif()
if(XXH3_BUILD_DOCS)
    include(Xxh3Docs)
endif()
# After the docs, whose Doxyfile and Doxygen the docs gate uses.
if(NOT XXH3_GATES STREQUAL "")
    add_subdirectory(test/gates)
endif()
if(XXH3_INSTALL)
    include(Xxh3Install)
endif()
