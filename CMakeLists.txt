# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

cmake_minimum_required(VERSION 3.25)

# The only copy of the version: XXH3_VERSION and its components.
include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/Xxh3Version.cmake")

project(
    libxxh3
    VERSION "${XXH3_VERSION_CORE}"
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
option(
    XXH3_BUILD_CXX
    "Build the C++ consumer tests and example (needs a C++17 compiler)"
    ${PROJECT_IS_TOP_LEVEL}
)
set(XXH3_CXX_STANDARDS
    ""
    CACHE STRING
    "C++ standards of the header tests (default: those of 17, 20, 23 and 26 that the compiler supports)"
)
option(XXH3_BUILD_BENCHMARKS "Build the throughput benchmarks" OFF)
option(XXH3_BUILD_DOCS "Add the docs target (needs Doxygen)" OFF)
option(
    XXH3_REFERENCE_TESTS
    "Compare results with xxHash, built from pinned sources"
    OFF
)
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

# The library is C only. C++ compiles the consumer tests and example, which
# check that the public headers serve C++ consumers too.
set(xxh3_cxx_consumers OFF)
if(XXH3_BUILD_CXX AND (XXH3_BUILD_TESTS OR XXH3_BUILD_EXAMPLES))
    set(xxh3_cxx_consumers ON)
    enable_language(CXX)
    set(CMAKE_CXX_EXTENSIONS OFF)
endif()

include(GNUInstallDirs)

# The public headers are in the source tree, except the version header,
# which is generated in the build tree from cmake/Xxh3Version.cmake.
set(XXH3_GENERATED_INCLUDE_DIR "${libxxh3_BINARY_DIR}/inc")
set(XXH3_PUBLIC_INCLUDE_DIRS
    "${libxxh3_SOURCE_DIR}/inc"
    "${XXH3_GENERATED_INCLUDE_DIR}"
)
set(XXH3_VERSION_HEADER "${XXH3_GENERATED_INCLUDE_DIR}/libxxh3/xxh3_version.h")
# Generate the header now, because the kernel probes compile the public
# headers, and again in any build that finds it missing or older than one
# of its inputs. Every library target depends on xxh3_version_header, and
# so does every target that links a library.
include(Xxh3VersionHeader)
add_custom_command(
    OUTPUT "${XXH3_VERSION_HEADER}"
    COMMAND
        "${CMAKE_COMMAND}" "-DXXH3_VERSION_HEADER=${XXH3_VERSION_HEADER}" -P
        "${libxxh3_SOURCE_DIR}/cmake/Xxh3VersionHeader.cmake"
    DEPENDS
        "${libxxh3_SOURCE_DIR}/cmake/Xxh3Version.cmake"
        "${libxxh3_SOURCE_DIR}/cmake/Xxh3VersionHeader.cmake"
        "${libxxh3_SOURCE_DIR}/inc/libxxh3/xxh3_version.h.in"
    COMMENT "Generating libxxh3/xxh3_version.h"
    VERBATIM
)
add_custom_target(xxh3_version_header DEPENDS "${XXH3_VERSION_HEADER}")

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
