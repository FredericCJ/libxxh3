# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Compiler diagnostics and static analysis applied to every project target.
#
# Each warning option is probed once, so the same list serves GCC and Clang
# of any version without unknown-option errors under -Werror. C and C++
# sources get separate lists: some options exist in one language only. The
# C++ list is probed when the project enables C++ (XXH3_BUILD_CXX).

include_guard(GLOBAL)
include(CheckCCompilerFlag)
include(CheckCXXCompilerFlag)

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

# The C++ consumer tests and example: the options of the C list that apply
# to C++, and those that catch C idioms in C++ code.
set(xxh3_cxx_warning_candidates
    -Wall
    -Wextra
    -Wpedantic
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
    -Wnull-dereference
    -Wpointer-arith
    -Wredundant-decls
    -Wshadow
    -Wsign-conversion
    -Wswitch-default
    -Wundef
    -Wvla
    -Wcomma
    -Wdocumentation
    -Wextra-semi-stmt
    -Wloop-analysis
    -Wmissing-variable-declarations
    -Wunreachable-code
    -Wextra-semi
    -Wold-style-cast
    -Wuseless-cast
    -Wzero-as-null-pointer-constant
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

set(XXH3_CXX_WARNING_FLAGS "")
if(CMAKE_CXX_COMPILER_LOADED AND CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
    foreach(xxh3_flag IN LISTS xxh3_cxx_warning_candidates)
        string(MAKE_C_IDENTIFIER "XXH3_CXX_HAS${xxh3_flag}" xxh3_flag_var)
        check_cxx_compiler_flag("${xxh3_flag}" ${xxh3_flag_var})
        if(${xxh3_flag_var})
            list(APPEND XXH3_CXX_WARNING_FLAGS "${xxh3_flag}")
        endif()
    endforeach()
endif()

# Apply the project diagnostics, and the analyzer if requested, to a target.
function(xxh3_target_warnings target)
    target_compile_options(
        ${target}
        PRIVATE
            "$<$<COMPILE_LANGUAGE:C>:${XXH3_WARNING_FLAGS}>"
            "$<$<COMPILE_LANGUAGE:CXX>:${XXH3_CXX_WARNING_FLAGS}>"
    )
    if(XXH3_WARNINGS_AS_ERRORS)
        target_compile_options(${target} PRIVATE -Werror)
    endif()
    # The analyzer supports C; its C++ support is experimental.
    if(XXH3_ANALYZER AND CMAKE_C_COMPILER_ID STREQUAL "GNU")
        target_compile_options(
            ${target}
            PRIVATE "$<$<COMPILE_LANGUAGE:C>:-fanalyzer>"
        )
    endif()
endfunction()
