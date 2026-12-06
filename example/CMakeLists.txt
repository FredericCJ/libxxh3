# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Usage example. It builds in two ways:
# - inside the libxxh3 tree, against the library targets;
# - on its own, against an installed package:
#     cmake -S example -B build-example -DCMAKE_PREFIX_PATH=<prefix>
#   with -DXXH3_EXAMPLE_LINK=static to link the static library.

cmake_minimum_required(VERSION 3.25)

if(NOT DEFINED libxxh3_SOURCE_DIR)
    project(libxxh3_example LANGUAGES C)
    set(CMAKE_C_STANDARD 23)
    set(CMAKE_C_STANDARD_REQUIRED ON)
    set(CMAKE_C_EXTENSIONS OFF)
    set(XXH3_EXAMPLE_LINK
        "default"
        CACHE STRING
        "Library to link: default, static or shared"
    )
    set_property(CACHE XXH3_EXAMPLE_LINK PROPERTY STRINGS default static shared)
    find_package(libxxh3 1 REQUIRED CONFIG)
    enable_testing()
    if(XXH3_EXAMPLE_LINK STREQUAL "static")
        set(xxh3_example_library libxxh3::xxh3_static)
    elseif(XXH3_EXAMPLE_LINK STREQUAL "shared")
        set(xxh3_example_library libxxh3::xxh3_shared)
    else()
        set(xxh3_example_library libxxh3::xxh3)
    endif()
else()
    set(xxh3_example_library libxxh3::xxh3)
endif()

add_executable(xxh3_example example_main.c)
target_link_libraries(xxh3_example PRIVATE ${xxh3_example_library})
if(COMMAND xxh3_target_warnings)
    xxh3_target_warnings(xxh3_example)
endif()

add_test(NAME example COMMAND xxh3_example)
set_tests_properties(example PROPERTIES LABELS example)

# The C++ example, when the libxxh3 build enables C++.
if(DEFINED libxxh3_SOURCE_DIR AND xxh3_cxx_consumers)
    add_subdirectory(cxx)
endif()
