# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Selection of the SIMD kernels that can be built for the target.
#
# The probes test the compiler's target (a cross compiler's target when
# cross compiling), never the build machine. A kernel is built when:
# - SIMD is enabled and the kernel is not disabled by its option;
# - the target has the kernel's architecture;
# - the kernel source compiles with its instruction-set options; and
# - the capability query of src/xxh3_cpu.c compiles for it.
#
# Outputs, used by src/CMakeLists.txt:
#   XXH3_BASELINE_FLAGS        options for code that must run on any CPU of
#                              the target architecture;
#   XXH3_BACKENDS              names of the kernels to build (upper case);
#   XXH3_KERNEL_SOURCE_<NAME>  source file of a kernel;
#   XXH3_KERNEL_FLAGS_<NAME>   instruction-set options of a kernel.

include_guard(GLOBAL)
include(CheckCSourceCompiles)

option(XXH3_ENABLE_SIMD "Build the runtime-dispatched SIMD kernels" ON)
option(XXH3_ENABLE_SSE2 "Build the x86-64 SSE2 kernel" ON)
option(XXH3_ENABLE_AVX2 "Build the x86-64 AVX2 kernel" ON)
option(XXH3_ENABLE_AVX512 "Build the x86-64 AVX-512F kernel" ON)
option(XXH3_ENABLE_NEON "Build the AArch64 Linux NEON kernel" ON)
option(XXH3_ENABLE_SVE2 "Build the AArch64 Linux SVE2 kernel" ON)
option(XXH3_ENABLE_RVV "Build the RISC-V 64 Linux V kernel" ON)
set(XXH3_REQUIRE_BACKENDS
    ""
    CACHE STRING
    "Kernels that must be built, for example SSE2;AVX2;AVX512"
)

check_c_source_compiles(
    [=[
#include <limits.h>
static_assert(BITINT_MAXWIDTH >= 64, "unsigned _BitInt(64) is needed");
typedef unsigned _BitInt(64) probe_t;
static constexpr probe_t g_one = 1U;
[[nodiscard]] static bool is_one (probe_t value)
{
    return (g_one == value);
}
int main (void)
{
    return is_one(g_one) ? 0 : 1;
}
]=]
    XXH3_COMPILER_HAS_C23
)
if(NOT XXH3_COMPILER_HAS_C23)
    message(
        FATAL_ERROR
        "libxxh3 needs an ISO C23 compiler with unsigned _BitInt(64), "
        "constexpr, static_assert, bool and attributes, such as GCC 15 "
        "or Clang 21 (GCC needs version 16 on RISC-V)"
    )
endif()

check_c_source_compiles(
    [=[
#if !defined(__GNUC__) || !defined(__x86_64__)
#    error "not x86-64 with GNU intrinsics"
#endif
int main (void) { return 0; }
]=]
    XXH3_TARGET_X86_64
)
check_c_source_compiles(
    [=[
#if !defined(__GNUC__) || !defined(__aarch64__) || !defined(__linux__)
#    error "not AArch64 Linux with GNU intrinsics"
#elif __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#    error "not little-endian"
#endif
int main (void) { return 0; }
]=]
    XXH3_TARGET_AARCH64
)
check_c_source_compiles(
    [=[
#if !defined(__GNUC__) || !defined(__riscv) || !defined(__linux__)
#    error "not RISC-V Linux with GNU intrinsics"
#elif (__riscv_xlen != 64) || (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#    error "not little-endian RV64"
#endif
int main (void) { return 0; }
]=]
    XXH3_TARGET_RISCV64
)

# Code outside the kernels must not use optional instruction sets, even if
# CMAKE_C_FLAGS selects them: these options come later and take precedence.
set(XXH3_BASELINE_FLAGS "")
if(XXH3_ENABLE_SIMD AND CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
    if(XXH3_TARGET_X86_64)
        set(XXH3_BASELINE_FLAGS
            -march=x86-64
            -mtune=generic
            -mno-avx
            -mno-avx2
            -mno-avx512f
        )
    elseif(XXH3_TARGET_AARCH64)
        set(XXH3_BASELINE_FLAGS -march=armv8-a+nosimd)
    elseif(XXH3_TARGET_RISCV64)
        set(XXH3_BASELINE_FLAGS -march=rv64gc)
    endif()
endif()

set(XXH3_BACKENDS "")

# Probe one kernel; the instruction-set options follow the fixed arguments.
function(xxh3_probe_kernel name directory target_matches)
    string(TOLOWER "${name}" lower)
    set(source "${libxxh3_SOURCE_DIR}/src/${directory}/${lower}_xxh3.c")
    set(includes ${XXH3_PUBLIC_INCLUDE_DIRS} "${libxxh3_SOURCE_DIR}/src")

    if(NOT XXH3_ENABLE_SIMD OR NOT XXH3_ENABLE_${name})
        message(STATUS "libxxh3: ${name} kernel disabled")
        return()
    endif()
    if(NOT target_matches)
        message(STATUS "libxxh3: ${name} kernel not applicable to target")
        return()
    endif()

    set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
    try_compile(
        kernel_compiles
        SOURCES "${source}"
        CMAKE_FLAGS "-DINCLUDE_DIRECTORIES=${includes}"
        COMPILE_DEFINITIONS ${XXH3_BASELINE_FLAGS} ${ARGN}
        C_STANDARD 23
        C_STANDARD_REQUIRED ON
        C_EXTENSIONS OFF
        NO_CACHE
        OUTPUT_VARIABLE kernel_log
    )
    try_compile(
        query_compiles
        SOURCES "${libxxh3_SOURCE_DIR}/src/xxh3_cpu.c"
        CMAKE_FLAGS "-DINCLUDE_DIRECTORIES=${includes}"
        COMPILE_DEFINITIONS ${XXH3_BASELINE_FLAGS} -DXXH3_HAVE_${name}
        C_STANDARD 23
        C_STANDARD_REQUIRED ON
        C_EXTENSIONS OFF
        NO_CACHE
        OUTPUT_VARIABLE query_log
    )

    if(kernel_compiles AND query_compiles)
        message(STATUS "libxxh3: ${name} kernel built, selected at run time")
        set(XXH3_BACKENDS ${XXH3_BACKENDS} ${name} PARENT_SCOPE)
        set(XXH3_KERNEL_SOURCE_${name} "${source}" PARENT_SCOPE)
        set(XXH3_KERNEL_FLAGS_${name} ${ARGN} PARENT_SCOPE)
    else()
        set(log "${CMAKE_BINARY_DIR}/CMakeFiles/xxh3_probe_${lower}.log")
        file(WRITE "${log}" "${kernel_log}\n${query_log}\n")
        message(
            STATUS
            "libxxh3: ${name} kernel not supported by the "
            "compiler or the system headers (see ${log})"
        )
    endif()
endfunction()

xxh3_probe_kernel(SSE2 x86 "${XXH3_TARGET_X86_64}" -msse2)
xxh3_probe_kernel(AVX2 x86 "${XXH3_TARGET_X86_64}" -mavx2)
xxh3_probe_kernel(AVX512 x86 "${XXH3_TARGET_X86_64}" -mavx512f)
xxh3_probe_kernel(NEON arm "${XXH3_TARGET_AARCH64}" -march=armv8-a+simd)
xxh3_probe_kernel(SVE2 arm "${XXH3_TARGET_AARCH64}" -march=armv8-a+sve2)
xxh3_probe_kernel(RVV riscv "${XXH3_TARGET_RISCV64}" -march=rv64gcv)

foreach(xxh3_required IN LISTS XXH3_REQUIRE_BACKENDS)
    string(TOUPPER "${xxh3_required}" xxh3_required)
    if(NOT xxh3_required IN_LIST XXH3_BACKENDS)
        message(
            FATAL_ERROR
            "libxxh3: required kernel ${xxh3_required} cannot be built"
        )
    endif()
endforeach()

if(XXH3_BACKENDS)
    message(STATUS "libxxh3: kernels: scalar ${XXH3_BACKENDS}")
else()
    message(STATUS "libxxh3: kernels: scalar")
endif()
