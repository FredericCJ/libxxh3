# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Gate tests: each quality gate of the CI must reject the faults seeded into
# its fixture, with exactly the diagnostics listed in FIXTURE.expect, and
# accept the compliant twin (compliant.h, compliant.c, caller_main.c and
# compliant_commit.txt). tools/check_gates.py runs each gate as its CI job
# does. XXH3_GATES chooses the gates; each one needs its tool.

set(XXH3_KNOWN_GATES
    format
    style
    warnings
    tidy
    misra
    docs
    commit
)
foreach(gate IN LISTS XXH3_GATES)
    if(NOT gate IN_LIST XXH3_KNOWN_GATES)
        message(
            FATAL_ERROR
            "XXH3_GATES: unknown gate '${gate}'; the gates are "
            "${XXH3_KNOWN_GATES}"
        )
    endif()
endforeach()

find_package(Python3 3.12 REQUIRED COMPONENTS Interpreter)

# Register the test gate.GATE.FIXTURE, labelled "gate". TOOL is the tool that
# CMake found; COMPANIONS are other translation units checked with the
# fixture.
function(xxh3_add_gate_test gate fixture)
    cmake_parse_arguments(PARSE_ARGV 2 arg "" "TOOL" "COMPANIONS")
    set(command
        "${Python3_EXECUTABLE}"
        "${libxxh3_SOURCE_DIR}/tools/check_gates.py"
        ${gate}
        "${CMAKE_CURRENT_SOURCE_DIR}/${fixture}"
        --build-dir
        "${CMAKE_BINARY_DIR}"
    )
    if(arg_TOOL)
        list(APPEND command --tool "${arg_TOOL}")
    endif()
    foreach(companion IN LISTS arg_COMPANIONS)
        list(
            APPEND command
            --companion
            "${CMAKE_CURRENT_SOURCE_DIR}/${companion}"
        )
    endforeach()
    add_test(NAME gate.${gate}.${fixture} COMMAND ${command})
    set_tests_properties(gate.${gate}.${fixture} PROPERTIES LABELS gate)
endfunction()

# The gates that compile the fixtures borrow the options of the library from
# the compilation database.
function(xxh3_require_compile_commands gate)
    if(NOT CMAKE_EXPORT_COMPILE_COMMANDS)
        message(
            FATAL_ERROR
            "The ${gate} gate needs CMAKE_EXPORT_COMPILE_COMMANDS=ON"
        )
    endif()
endfunction()

if("format" IN_LIST XXH3_GATES)
    find_program(XXH3_CLANG_FORMAT NAMES clang-format clang-format-21 REQUIRED)
    foreach(fixture compliant.h compliant.c caller_main.c format_faults.c)
        xxh3_add_gate_test(format ${fixture} TOOL "${XXH3_CLANG_FORMAT}")
    endforeach()
endif()

if("style" IN_LIST XXH3_GATES)
    foreach(
        fixture
        compliant.h
        compliant.c
        caller_main.c
        style_faults.h
        style_faults.c
    )
        xxh3_add_gate_test(style ${fixture})
    endforeach()
endif()

if("warnings" IN_LIST XXH3_GATES)
    xxh3_require_compile_commands(warnings)
    if(NOT XXH3_WARNINGS_AS_ERRORS)
        message(
            FATAL_ERROR
            "The warnings gate needs XXH3_WARNINGS_AS_ERRORS=ON"
        )
    endif()
    foreach(fixture compliant.c caller_main.c warning_faults.c)
        xxh3_add_gate_test(warnings ${fixture})
    endforeach()
endif()

if("tidy" IN_LIST XXH3_GATES)
    xxh3_require_compile_commands(tidy)
    find_program(XXH3_CLANG_TIDY NAMES clang-tidy clang-tidy-21 REQUIRED)
    foreach(fixture compliant.c caller_main.c tidy_faults.c)
        xxh3_add_gate_test(tidy ${fixture} TOOL "${XXH3_CLANG_TIDY}")
    endforeach()
endif()

if("misra" IN_LIST XXH3_GATES)
    xxh3_require_compile_commands(misra)
    find_program(XXH3_CPPCHECK NAMES cppcheck REQUIRED)
    foreach(fixture compliant.c misra_faults.c misra_bitint.c)
        xxh3_add_gate_test(
            misra
            ${fixture}
            TOOL "${XXH3_CPPCHECK}"
            COMPANIONS caller_main.c
        )
    endforeach()
endif()

if("docs" IN_LIST XXH3_GATES)
    if(NOT XXH3_BUILD_DOCS)
        message(FATAL_ERROR "The docs gate needs XXH3_BUILD_DOCS=ON")
    endif()
    foreach(fixture compliant.h doc_faults.h)
        xxh3_add_gate_test(docs ${fixture} TOOL "${DOXYGEN_EXECUTABLE}")
    endforeach()
endif()

if("commit" IN_LIST XXH3_GATES)
    foreach(fixture compliant_commit.txt commit_faults.txt)
        xxh3_add_gate_test(commit ${fixture})
    endforeach()
endif()
