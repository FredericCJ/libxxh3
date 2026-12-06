# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Run-time sanitizers for every target of the project.
#
# XXH3_SANITIZERS takes the -fsanitize= list, for example
# "address,undefined". Any finding aborts the test that triggered it.

include_guard(GLOBAL)

set(XXH3_SANITIZERS
    ""
    CACHE STRING
    "Sanitizers for all targets, as a -fsanitize= list"
)

if(XXH3_SANITIZERS)
    if(NOT CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        message(FATAL_ERROR "XXH3_SANITIZERS needs GCC or Clang")
    endif()
    add_compile_options(
        "-fsanitize=${XXH3_SANITIZERS}"
        -fno-sanitize-recover=all
        -fno-omit-frame-pointer
    )
    add_link_options("-fsanitize=${XXH3_SANITIZERS}")
endif()
