# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Test programs and their registration with CTest.
#
# Tests and labels:
#   api                   contract of the public interface        [unit]
#   kernel                every kernel against an oracle          [kernel]
#   regression.auto       golden vectors, normal policy           [vectors]
#   regression.shared     golden vectors, shared library          [vectors]
#   regression.<backend>  golden vectors, forced backend          [vectors]
#   reference.<variant>   comparison with xxHash (the oracle)     [reference]
#   vector_drift          regenerated vectors equal the committed [reference]
#   cxx.*                 the headers as C++ consumers see them   [cxx]
#                         (see cxx/CMakeLists.txt)
#   evidence              the kernels that the run selects and    [evidence]
#                         can run, for the validation report
# Forced-backend tests exit with 77 (skipped) when the processor lacks
# the backend, unless XXH3_TEST_REQUIRE_BACKENDS lists it.

add_library(xxh3_test_support STATIC golden_vectors.c test_support.c)
target_include_directories(
    xxh3_test_support
    PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}" ${XXH3_PUBLIC_INCLUDE_DIRS}
)
add_dependencies(xxh3_test_support xxh3_version_header)
xxh3_target_warnings(xxh3_test_support)

# A test program linked with one variant of the library.
function(xxh3_test_program target source library)
    add_executable(${target} ${source})
    target_link_libraries(${target} PRIVATE xxh3_test_support ${library})
    xxh3_target_warnings(${target})
endfunction()

# Register a test whose program may report "skipped".
function(xxh3_add_test name label)
    add_test(NAME ${name} COMMAND ${ARGN})
    set_tests_properties(${name} PROPERTIES LABELS ${label} SKIP_RETURN_CODE 77)
endfunction()

set(xxh3_test_backends SCALAR ${XXH3_BACKENDS})

xxh3_test_program(xxh3_api_test api_main.c xxh3_internal)
xxh3_add_test(api unit xxh3_api_test)

xxh3_test_program(xxh3_kernel_test kernel_main.c xxh3_internal)
xxh3_add_test(kernel kernel xxh3_kernel_test)

xxh3_test_program(xxh3_regression_auto regression_main.c xxh3_internal)
xxh3_add_test(regression.auto vectors xxh3_regression_auto)

# Every test preset runs it, under the processor of its run.
xxh3_test_program(xxh3_evidence evidence_main.c xxh3_internal)
xxh3_add_test(evidence evidence xxh3_evidence)

if(TARGET xxh3_shared)
    xxh3_test_program(xxh3_regression_shared regression_main.c xxh3_shared)
    xxh3_add_test(regression.shared vectors xxh3_regression_shared)
endif()

foreach(xxh3_backend IN LISTS xxh3_test_backends)
    string(TOLOWER "${xxh3_backend}" xxh3_lower)
    xxh3_test_program(
        xxh3_regression_${xxh3_lower}
        regression_main.c
        xxh3_forced_${xxh3_lower}
    )
    xxh3_add_test(
        regression.${xxh3_lower}
        vectors
        xxh3_regression_${xxh3_lower}
        ${xxh3_lower}
    )
endforeach()

if(xxh3_cxx_consumers)
    add_subdirectory(cxx)
endif()

if(XXH3_REFERENCE_TESTS)
    # xxHash built from pinned sources (cmake/Xxh3Oracle.cmake).
    include(Xxh3Oracle)
    xxh3_add_oracle()

    xxh3_test_program(xxh3_reference_auto reference_main.c xxh3_internal)
    target_link_libraries(xxh3_reference_auto PRIVATE xxh3_xxhash)
    xxh3_add_test(reference.auto reference xxh3_reference_auto)

    foreach(xxh3_backend IN LISTS xxh3_test_backends)
        string(TOLOWER "${xxh3_backend}" xxh3_lower)
        xxh3_test_program(
            xxh3_reference_${xxh3_lower}
            reference_main.c
            xxh3_forced_${xxh3_lower}
        )
        target_link_libraries(xxh3_reference_${xxh3_lower} PRIVATE xxh3_xxhash)
        xxh3_add_test(
            reference.${xxh3_lower}
            reference
            xxh3_reference_${xxh3_lower}
            ${xxh3_lower}
        )
    endforeach()

    # The committed vectors must equal a fresh generation.
    xxh3_test_program(xxh3_gen_vectors tools/gen_vectors_main.c xxh3_internal)
    target_link_libraries(xxh3_gen_vectors PRIVATE xxh3_xxhash)
    add_test(
        NAME vector_drift
        COMMAND
            "${CMAKE_COMMAND}" "-DGENERATOR=$<TARGET_FILE:xxh3_gen_vectors>"
            "-DEMULATOR=${CMAKE_CROSSCOMPILING_EMULATOR}"
            "-DGENERATED=${CMAKE_CURRENT_BINARY_DIR}/golden_vectors.c"
            "-DCOMMITTED=${CMAKE_CURRENT_SOURCE_DIR}/golden_vectors.c" -P
            "${CMAKE_CURRENT_SOURCE_DIR}/check_vectors.cmake"
    )
    set_tests_properties(vector_drift PROPERTIES LABELS reference)
endif()

# What configure knows and the tests cannot see, for the validation report
# (tools/validation_report.py); CTest writes junit-<test preset>.xml.
include(Xxh3Evidence)
xxh3_write_build_facts(
    "${CMAKE_BINARY_DIR}/validation-build.json"
    ${xxh3_test_backends}
)
