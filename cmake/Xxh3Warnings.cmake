# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Compiler diagnostics and static analysis applied to every project target.
#
# Each warning option is probed once, so the same list serves GCC and Clang
# of any version without unknown-option errors under -Werror.

include_guard(GLOBAL)
include(CheckCCompilerFlag)

option(XXH3_WARNINGS_AS_ERRORS "Treat compiler warnings as errors" OFF)
option(XXH3_ANALYZER "Run the GCC static analyzer (-fanalyzer)" OFF)

set(xxh3_warning_candidates
    -Wall
    -Wextra
    -Wpedantic
    -Wbad-function-cast
    -Wcast-align
    -Wcast-qual
    -Wconversion
    -Wdouble-promotion
    -Wduplicated-branches
    -Wduplicated-cond
    -Wformat=2
    -Wimplicit-fallthrough
    -Wlogical-op
    -Wmissing-declarations
    -Wmissing-prototypes
    -Wnested-externs
    -Wnull-dereference
    -Wold-style-definition
    -Wpointer-arith
    -Wredundant-decls
    -Wshadow
    -Wsign-conversion
    -Wstrict-prototypes
    -Wswitch-default
    -Wundef
    -Wvla
    -Wwrite-strings
    -Wcomma
    -Wdocumentation
    -Wextra-semi-stmt
    -Wloop-analysis
    -Wmissing-variable-declarations
    -Wunreachable-code
)

set(XXH3_WARNING_FLAGS "")
if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    foreach(xxh3_flag IN LISTS xxh3_warning_candidates)
        string(MAKE_C_IDENTIFIER "XXH3_HAS${xxh3_flag}" xxh3_flag_var)
        # Probe the positive form: GCC accepts any -Wno-* silently.
        check_c_compiler_flag("${xxh3_flag}" ${xxh3_flag_var})
        if(${xxh3_flag_var})
            list(APPEND XXH3_WARNING_FLAGS "${xxh3_flag}")
        endif()
    endforeach()
endif()

# Apply the project diagnostics, and the analyzer if requested, to a target.
function(xxh3_target_warnings target)
    target_compile_options(${target} PRIVATE ${XXH3_WARNING_FLAGS})
    if(XXH3_WARNINGS_AS_ERRORS)
        target_compile_options(${target} PRIVATE -Werror)
    endif()
    if(XXH3_ANALYZER AND CMAKE_C_COMPILER_ID STREQUAL "GNU")
        target_compile_options(${target} PRIVATE -fanalyzer)
    endif()
endfunction()
