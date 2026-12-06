# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Script of the vector_drift test: regenerate the golden vectors and
# compare them with the committed file.
#
# Variables: GENERATOR (program), EMULATOR (optional launcher list),
# GENERATED (output path), COMMITTED (committed file).

foreach(xxh3_variable IN ITEMS GENERATOR GENERATED COMMITTED)
    if(NOT DEFINED ${xxh3_variable})
        message(FATAL_ERROR "check_vectors.cmake: ${xxh3_variable} unset")
    endif()
endforeach()

execute_process(
    COMMAND ${EMULATOR} "${GENERATOR}" "${GENERATED}"
    RESULT_VARIABLE xxh3_result
)
if(NOT xxh3_result EQUAL 0)
    message(FATAL_ERROR "vector generation failed: ${xxh3_result}")
endif()

execute_process(
    COMMAND "${CMAKE_COMMAND}" -E compare_files "${GENERATED}" "${COMMITTED}"
    RESULT_VARIABLE xxh3_result
)
if(NOT xxh3_result EQUAL 0)
    message(
        FATAL_ERROR
        "test/golden_vectors.c differs from a fresh generation; inspect "
        "${GENERATED}"
    )
endif()
