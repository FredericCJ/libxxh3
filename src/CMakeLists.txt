# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# The library is assembled from object libraries:
# - xxh3_objects: public modules, algorithm core, dispatcher, scalar kernel
#   and capability queries, compiled for the baseline instruction set;
# - xxh3_policy: the backend selection policy (xxh3_backend.c);
# - xxh3_kernel_<isa>: one object library per SIMD kernel, the only code
#   compiled with optional instruction sets.
# The static and shared libraries are linked from the same objects. Test
# builds add variants whose policy forces one backend.

include(CheckLinkerFlag)

set(xxh3_private_includes
    ${XXH3_PUBLIC_INCLUDE_DIRS}
    "${CMAKE_CURRENT_SOURCE_DIR}"
)

set(xxh3_have_definitions "")
foreach(xxh3_backend IN LISTS XXH3_BACKENDS)
    list(APPEND xxh3_have_definitions "XXH3_HAVE_${xxh3_backend}")
endforeach()

# Settings shared by every object file of the library.
function(xxh3_library_object target)
    target_include_directories(${target} PRIVATE ${xxh3_private_includes})
    add_dependencies(${target} xxh3_version_header)
    set_target_properties(
        ${target}
        PROPERTIES POSITION_INDEPENDENT_CODE ON INTERPROCEDURAL_OPTIMIZATION OFF
    )
    target_compile_options(${target} PRIVATE ${XXH3_BASELINE_FLAGS})
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        # Link-time optimization could inline kernel code, compiled for
        # optional instruction sets, into code that runs unconditionally.
        target_compile_options(${target} PRIVATE -fno-lto)
    endif()
    if(XXH3_FORCE_LIMB_MULTIPLICATION)
        target_compile_definitions(
            ${target}
            PRIVATE XXH3_FORCE_LIMB_MULTIPLICATION
        )
    endif()
    xxh3_target_warnings(${target})
endfunction()

# A library linked from objects, with the public include directory.
function(xxh3_library target type)
    add_library(${target} ${type} ${ARGN})
    target_include_directories(
        ${target}
        PUBLIC
            "$<BUILD_INTERFACE:${libxxh3_SOURCE_DIR}/inc>"
            "$<BUILD_INTERFACE:${XXH3_GENERATED_INCLUDE_DIR}>"
            "$<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>"
    )
    add_dependencies(${target} xxh3_version_header)
    # C++ consumers need C++17. CMake ignores the feature of a language
    # that the consumer has not enabled.
    target_compile_features(${target} PUBLIC c_std_23 INTERFACE cxx_std_17)
    set_target_properties(${target} PROPERTIES INTERPROCEDURAL_OPTIMIZATION OFF)
endfunction()

add_library(
    xxh3_objects
    OBJECT
    scalar_xxh3.c
    xxh3.c
    xxh3_core.c
    xxh3_cpu.c
    xxh3_dispatch.c
    xxh3_stream.c
)
xxh3_library_object(xxh3_objects)
target_compile_definitions(xxh3_objects PRIVATE ${xxh3_have_definitions})

add_library(xxh3_policy OBJECT xxh3_backend.c)
xxh3_library_object(xxh3_policy)
target_compile_definitions(xxh3_policy PRIVATE ${xxh3_have_definitions})

set(xxh3_kernel_objects "")
foreach(xxh3_backend IN LISTS XXH3_BACKENDS)
    string(TOLOWER "${xxh3_backend}" xxh3_lower)
    add_library(
        xxh3_kernel_${xxh3_lower}
        OBJECT
        "${XXH3_KERNEL_SOURCE_${xxh3_backend}}"
    )
    xxh3_library_object(xxh3_kernel_${xxh3_lower})
    target_compile_options(
        xxh3_kernel_${xxh3_lower}
        PRIVATE ${XXH3_KERNEL_FLAGS_${xxh3_backend}}
    )
    list(
        APPEND xxh3_kernel_objects
        "$<TARGET_OBJECTS:xxh3_kernel_${xxh3_lower}>"
    )
endforeach()

set(xxh3_all_objects
    "$<TARGET_OBJECTS:xxh3_objects>"
    "$<TARGET_OBJECTS:xxh3_policy>"
    ${xxh3_kernel_objects}
)

if(XXH3_BUILD_STATIC)
    xxh3_library(xxh3_static STATIC ${xxh3_all_objects})
    set_target_properties(
        xxh3_static
        PROPERTIES OUTPUT_NAME xxh3 EXPORT_NAME xxh3_static
    )
    add_library(libxxh3::xxh3_static ALIAS xxh3_static)
endif()

if(XXH3_BUILD_SHARED)
    xxh3_library(xxh3_shared SHARED ${xxh3_all_objects})
    set_target_properties(
        xxh3_shared
        PROPERTIES
            OUTPUT_NAME xxh3
            EXPORT_NAME xxh3_shared
            VERSION "${PROJECT_VERSION}"
            SOVERSION "${PROJECT_VERSION_MAJOR}"
    )

    # Export the public interface only; every other symbol stays local.
    set(xxh3_map "${CMAKE_CURRENT_SOURCE_DIR}/libxxh3.map")
    check_linker_flag(
        C
        "LINKER:--version-script=${xxh3_map}"
        XXH3_LINKER_HAS_VERSION_SCRIPT
    )
    if(XXH3_LINKER_HAS_VERSION_SCRIPT)
        target_link_options(
            xxh3_shared
            PRIVATE "LINKER:--version-script=${xxh3_map}"
        )
        set_property(
            TARGET xxh3_shared
            APPEND
            PROPERTY LINK_DEPENDS "${xxh3_map}"
        )
    endif()

    # Report unresolved symbols at link time. Sanitizer runtimes are only
    # resolved when an executable is linked, so they are exempt.
    check_linker_flag(C "LINKER:--no-undefined" XXH3_LINKER_HAS_NO_UNDEFINED)
    if(XXH3_LINKER_HAS_NO_UNDEFINED AND NOT XXH3_SANITIZERS)
        target_link_options(xxh3_shared PRIVATE "LINKER:--no-undefined")
    endif()
    add_library(libxxh3::xxh3_shared ALIAS xxh3_shared)
endif()

# The generic name designates the shared library when it is built.
if(TARGET xxh3_shared)
    add_library(libxxh3::xxh3 ALIAS xxh3_shared)
else()
    add_library(libxxh3::xxh3 ALIAS xxh3_static)
endif()

if(XXH3_BUILD_TESTS OR XXH3_BUILD_BENCHMARKS)
    # White-box library: normal policy, private headers and kernel macros
    # visible to the tests that call the kernels directly.
    xxh3_library(xxh3_internal STATIC ${xxh3_all_objects})
    target_include_directories(
        xxh3_internal
        INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}"
    )
    target_compile_definitions(xxh3_internal INTERFACE ${xxh3_have_definitions})

    # One library per backend whose policy selects that backend only, or
    # the scalar kernel when the processor lacks it.
    foreach(xxh3_backend IN ITEMS SCALAR ${XXH3_BACKENDS})
        string(TOLOWER "${xxh3_backend}" xxh3_lower)
        add_library(xxh3_policy_${xxh3_lower} OBJECT xxh3_backend.c)
        xxh3_library_object(xxh3_policy_${xxh3_lower})
        target_compile_definitions(
            xxh3_policy_${xxh3_lower}
            PRIVATE
                ${xxh3_have_definitions}
                "XXH3_TEST_FORCE_BACKEND=XXH3_BACKEND_${xxh3_backend}"
        )
        xxh3_library(
            xxh3_forced_${xxh3_lower}
            STATIC
            "$<TARGET_OBJECTS:xxh3_objects>"
            "$<TARGET_OBJECTS:xxh3_policy_${xxh3_lower}>"
            ${xxh3_kernel_objects}
        )
    endforeach()
endif()
