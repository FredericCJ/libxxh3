# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Facts of a test build, for the validation report.
#
# xxh3_write_build_facts() writes a JSON file of what configure knows and
# the test programs cannot see: the compilers, the target, the emulator or
# launcher of the tests, the kernels compiled in and the oracle of the
# reference tests. tools/validation_report.py adds what the test runs show
# (doc/validation.md, "Execution evidence").

include_guard(GLOBAL)

# Set the variable $1 to the JSON text of the string $2.
function(xxh3_json_quote result text)
    string(REPLACE "\\" "\\\\" xxh3_text "${text}")
    string(REPLACE "\"" "\\\"" xxh3_text "${xxh3_text}")
    string(REPLACE "\n" "\\n" xxh3_text "${xxh3_text}")
    string(REPLACE "\t" "\\t" xxh3_text "${xxh3_text}")
    set(${result} "\"${xxh3_text}\"" PARENT_SCOPE)
endfunction()

# Set the member $2 of the JSON object in the variable $1 to the string $3.
function(xxh3_json_set_string object name text)
    xxh3_json_quote(xxh3_value "${text}")
    string(JSON xxh3_result SET "${${object}}" "${name}" "${xxh3_value}")
    set(${object} "${xxh3_result}" PARENT_SCOPE)
endfunction()

# Set the member $2 of the JSON object in the variable $1 to the array of
# the strings given as the remaining arguments.
function(xxh3_json_set_array object name)
    set(xxh3_items "")
    set(xxh3_separator "")
    foreach(xxh3_item IN LISTS ARGN)
        xxh3_json_quote(xxh3_quoted "${xxh3_item}")
        string(APPEND xxh3_items "${xxh3_separator}${xxh3_quoted}")
        set(xxh3_separator ", ")
    endforeach()
    string(JSON xxh3_result SET "${${object}}" "${name}" "[${xxh3_items}]")
    set(${object} "${xxh3_result}" PARENT_SCOPE)
endfunction()

# Write the facts to the file $1. The remaining arguments are the kernels
# compiled in.
function(xxh3_write_build_facts path)
    set(xxh3_compilers "C ${CMAKE_C_COMPILER_ID} ${CMAKE_C_COMPILER_VERSION}")
    if(CMAKE_CXX_COMPILER_ID)
        string(
            APPEND xxh3_compilers
            ", C++ ${CMAKE_CXX_COMPILER_ID} ${CMAKE_CXX_COMPILER_VERSION}"
        )
    endif()
    set(xxh3_options "")
    if(NOT XXH3_ENABLE_SIMD)
        list(APPEND xxh3_options "SIMD off")
    endif()
    if(XXH3_FORCE_LIMB_MULTIPLICATION)
        list(APPEND xxh3_options "32-bit limbs")
    endif()
    if(XXH3_SANITIZERS)
        list(JOIN XXH3_SANITIZERS "," xxh3_sanitizers)
        list(APPEND xxh3_options "sanitizers ${xxh3_sanitizers}")
    endif()
    if(XXH3_COVERAGE)
        list(APPEND xxh3_options "coverage")
    endif()
    string(TOLOWER "${ARGN}" xxh3_kernels)

    set(xxh3_facts "{\"schema\": 1}")
    xxh3_json_set_string(xxh3_facts version "${XXH3_VERSION}")
    xxh3_json_set_string(xxh3_facts system "${CMAKE_SYSTEM_NAME}")
    xxh3_json_set_string(xxh3_facts processor "${CMAKE_SYSTEM_PROCESSOR}")
    xxh3_json_set_string(xxh3_facts compilers "${xxh3_compilers}")
    xxh3_json_set_string(xxh3_facts cmake "${CMAKE_VERSION}")
    xxh3_json_set_string(xxh3_facts build_type "${CMAKE_BUILD_TYPE}")
    xxh3_json_set_string(xxh3_facts c_flags "${CMAKE_C_FLAGS}")
    xxh3_json_set_string(xxh3_facts oracle "${XXH3_ORACLE_IDENTITY}")
    xxh3_json_set_array(xxh3_facts options ${xxh3_options})
    xxh3_json_set_array(xxh3_facts kernels ${xxh3_kernels})
    xxh3_json_set_array(xxh3_facts emulator ${CMAKE_CROSSCOMPILING_EMULATOR})
    xxh3_json_set_array(xxh3_facts launcher ${CMAKE_TEST_LAUNCHER})
    file(WRITE "${path}" "${xxh3_facts}\n")
endfunction()
