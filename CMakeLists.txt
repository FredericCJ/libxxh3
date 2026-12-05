cmake_minimum_required(VERSION 3.21)
project(xxh3_c23 VERSION 1.2.0 LANGUAGES C)

set(CMAKE_C_STANDARD 23)
set(CMAKE_C_STANDARD_REQUIRED ON)
set(CMAKE_C_EXTENSIONS OFF)
option(BUILD_SHARED_LIBS "Build a shared rather than static XXH3 library" OFF)
option(XXH3_ENABLE_SIMD "Enable optional runtime-dispatched SIMD backends" ON)
option(XXH3_ENABLE_SSE2 "Enable x86-64 SSE2" ON)
option(XXH3_ENABLE_AVX2 "Enable x86-64 AVX2" ON)
option(XXH3_ENABLE_AVX512 "Enable x86-64 AVX-512F" ON)
option(XXH3_ENABLE_NEON "Enable AArch64 Linux NEON" ON)
option(XXH3_ENABLE_SVE2 "Enable AArch64 Linux SVE2" ON)
option(XXH3_ENABLE_RVV "Enable RV64 Linux V 1.0" ON)
option(XXH3_FORCE_LIMB_MULTIPLICATION "Use C23 32-bit limbs instead of optional _BitInt(128)" OFF)
option(XXH3_BUILD_EXAMPLES "Build example executable" ${PROJECT_IS_TOP_LEVEL})
option(XXH3_BUILD_BENCHMARKS "Build throughput benchmarks" ${PROJECT_IS_TOP_LEVEL})
option(XXH3_REFERENCE_TEST "Test against installed upstream xxHash >=0.8.3" OFF)
set(XXH3_REQUIRE_BACKEND "" CACHE STRING "Fail configure unless this backend is built (SSE2/AVX2/AVX512/NEON/SVE2/RVV)")
include(CTest)
include(CheckCSourceCompiles)
include(CMakePushCheckState)
include(GNUInstallDirs)
include(CMakePackageConfigHelpers)

check_c_source_compiles([=[
#include <stddef.h>
#include <limits.h>
static_assert(BITINT_MAXWIDTH >= 64);
typedef unsigned _BitInt(64) word64;
constexpr word64 one = 1;
int main(void) { const void *p = nullptr; bool ok = p == nullptr; return ok && one == 1 ? 0 : 1; }
]=] XXH3_C23_COMPILER_SUPPORT)
if(NOT XXH3_C23_COMPILER_SUPPORT)
    message(FATAL_ERROR "XXH3 requires a C23 compiler supporting _BitInt(64), constexpr, nullptr and static_assert.")
endif()

# Probe the target (including a cross-compiler's target), never the host CPU.
# Accelerated paths are intentionally restricted to little-endian, octet-byte
# targets. Unsupported configurations use the ISO C23 fallback.
check_c_source_compiles([=[
#if !defined(__GNUC__) || !defined(__x86_64__)
#error wrong target
#endif
int main(void) { return 0; }
]=] XXH3_TARGET_X86_64)
check_c_source_compiles([=[
#if !defined(__GNUC__) || !defined(__linux__) || !defined(__aarch64__) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error wrong target
#endif
int main(void) { return 0; }
]=] XXH3_TARGET_AARCH64)
check_c_source_compiles([=[
#if !defined(__GNUC__) || !defined(__linux__) || !defined(__riscv) || __riscv_xlen != 64 || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error wrong target
#endif
int main(void) { return 0; }
]=] XXH3_TARGET_RV64)

set(XXH3_BASELINE_FLAGS "")
if(XXH3_ENABLE_SIMD)
    if(XXH3_TARGET_X86_64)
        set(XXH3_BASELINE_FLAGS -march=x86-64 -mtune=generic -mno-avx -mno-avx2 -mno-avx512f)
    elseif(XXH3_TARGET_AARCH64)
        set(XXH3_BASELINE_FLAGS -march=armv8-a+nosimd)
    elseif(XXH3_TARGET_RV64)
        # Assumes the normal Linux RV64GC baseline; retains the toolchain ABI.
        set(XXH3_BASELINE_FLAGS -march=rv64gc)
    endif()
endif()

function(xxh3_warnings target)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow)
    endif()
endfunction()

# Prevent cross-ISA LTO even when an embedding project globally enables IPO.
function(xxh3_isolate target)
    set_target_properties(${target} PROPERTIES INTERPROCEDURAL_OPTIMIZATION FALSE POSITION_INDEPENDENT_CODE ON)
    if(CMAKE_C_COMPILER_ID MATCHES "GNU|Clang")
        target_compile_options(${target} PRIVATE -fno-lto)
    endif()
    xxh3_warnings(${target})
endfunction()

set(XXH3_BACKENDS "")
set(XXH3_OBJECTS "")
set(XXH3_DEFINITIONS "")

# Probe the actual implementation, not merely a trivial intrinsic. A separate
# executable link check verifies that feature detection and its headers exist.
# Source paths of the per-ISA kernels in the inc/src/test layout.
set(XXH3_SSE2_SOURCE src/x86/sse2_xxh3.c)
set(XXH3_AVX2_SOURCE src/x86/avx2_xxh3.c)
set(XXH3_AVX512_SOURCE src/x86/avx512_xxh3.c)
set(XXH3_NEON_SOURCE src/arm/neon_xxh3.c)
set(XXH3_SVE2_SOURCE src/arm/sve2_xxh3.c)
set(XXH3_RVV_SOURCE src/riscv/rvv_xxh3.c)
set(XXH3_PRIVATE_INCLUDES "${CMAKE_CURRENT_SOURCE_DIR}/inc" "${CMAKE_CURRENT_SOURCE_DIR}/src")

function(xxh3_probe_backend name target_supported isa_flag detection_source)
    string(TOLOWER "${name}" lower)
    if(NOT XXH3_ENABLE_SIMD OR NOT XXH3_ENABLE_${name} OR NOT target_supported)
        message(STATUS "XXH3 ${name}: disabled or not applicable")
        return()
    endif()
    cmake_push_check_state(RESET)
    string(JOIN " " CMAKE_REQUIRED_FLAGS ${XXH3_BASELINE_FLAGS})
    set(CMAKE_TRY_COMPILE_TARGET_TYPE EXECUTABLE)
    check_c_source_compiles("${detection_source}" XXH3_${name}_DISPATCH_SUPPORT)
    if(XXH3_${name}_DISPATCH_SUPPORT)
        set(CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY)
        set(CMAKE_REQUIRED_INCLUDES ${XXH3_PRIVATE_INCLUDES})
        string(APPEND CMAKE_REQUIRED_FLAGS " ${isa_flag} -fno-lto")
        file(READ "${CMAKE_CURRENT_SOURCE_DIR}/${XXH3_${name}_SOURCE}" backend_source)
        check_c_source_compiles("${backend_source}" XXH3_${name}_KERNEL_SUPPORT)
    endif()
    cmake_pop_check_state()
    if(XXH3_${name}_DISPATCH_SUPPORT AND XXH3_${name}_KERNEL_SUPPORT)
        add_library(xxh3_object_${lower} OBJECT ${XXH3_${name}_SOURCE})
        target_include_directories(xxh3_object_${lower} PRIVATE ${XXH3_PRIVATE_INCLUDES})
        target_compile_options(xxh3_object_${lower} PRIVATE ${XXH3_BASELINE_FLAGS} ${isa_flag})
        xxh3_isolate(xxh3_object_${lower})
        set(XXH3_BACKENDS ${XXH3_BACKENDS} ${name} PARENT_SCOPE)
        set(XXH3_OBJECTS ${XXH3_OBJECTS} $<TARGET_OBJECTS:xxh3_object_${lower}> PARENT_SCOPE)
        set(XXH3_DEFINITIONS ${XXH3_DEFINITIONS} XXH3_ENABLE_${name}=1 PARENT_SCOPE)
        message(STATUS "XXH3 ${name}: compiled, selected at runtime")
    else()
        message(STATUS "XXH3 ${name}: unavailable (compiler or OS interface probe failed)")
    endif()
endfunction()

xxh3_probe_backend(SSE2 "${XXH3_TARGET_X86_64}" -msse2
    "int main(void) { return __builtin_cpu_supports(\"sse2\") ? 0 : 1; }")
xxh3_probe_backend(AVX2 "${XXH3_TARGET_X86_64}" -mavx2
    "int main(void) { return __builtin_cpu_supports(\"avx2\") ? 0 : 1; }")
xxh3_probe_backend(AVX512 "${XXH3_TARGET_X86_64}" -mavx512f
    "int main(void) { return __builtin_cpu_supports(\"avx512f\") ? 0 : 1; }")
xxh3_probe_backend(NEON "${XXH3_TARGET_AARCH64}" -march=armv8-a+simd [=[
#include <sys/auxv.h>
#include <asm/hwcap.h>
int main(void) { return (getauxval(AT_HWCAP) & HWCAP_ASIMD) ? 0 : 1; }
]=])
xxh3_probe_backend(SVE2 "${XXH3_TARGET_AARCH64}" -march=armv8-a+sve2 [=[
#include <sys/auxv.h>
#include <asm/hwcap.h>
int main(void) { return (getauxval(AT_HWCAP) & HWCAP_SVE) && (getauxval(AT_HWCAP2) & HWCAP2_SVE2) ? 0 : 1; }
]=])
xxh3_probe_backend(RVV "${XXH3_TARGET_RV64}" -march=rv64gcv [=[
#include <sys/auxv.h>
#include <sys/prctl.h>
int main(void) { return (getauxval(AT_HWCAP) & (1UL << 21)) ? 0 : 1; }
]=])
if(XXH3_REQUIRE_BACKEND)
    string(TOUPPER "${XXH3_REQUIRE_BACKEND}" required_backend)
    if(NOT required_backend IN_LIST XXH3_BACKENDS)
        message(FATAL_ERROR "Required XXH3 backend ${required_backend} could not be built")
    endif()
endif()
message(STATUS "XXH3 compiled SIMD backends: ${XXH3_BACKENDS} (scalar always present)")

add_library(xxh3_core OBJECT src/xxh3_core.c)
target_include_directories(xxh3_core PRIVATE ${XXH3_PRIVATE_INCLUDES})
target_compile_options(xxh3_core PRIVATE ${XXH3_BASELINE_FLAGS})
xxh3_isolate(xxh3_core)
if(XXH3_FORCE_LIMB_MULTIPLICATION)
    target_compile_definitions(xxh3_core PRIVATE XXH3_FORCE_LIMB_MULTIPLICATION)
endif()

function(xxh3_make_library target with_simd)
    add_library(${target} ${ARGN} src/xxh3_dispatch.c $<TARGET_OBJECTS:xxh3_core>)
    target_include_directories(${target} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
    target_include_directories(${target} PUBLIC
        $<BUILD_INTERFACE:${CMAKE_CURRENT_SOURCE_DIR}/inc>
        $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)
    target_compile_features(${target} PUBLIC c_std_23)
    target_compile_options(${target} PRIVATE ${XXH3_BASELINE_FLAGS})
    xxh3_isolate(${target})
    if(with_simd)
        target_sources(${target} PRIVATE ${XXH3_OBJECTS})
        target_compile_definitions(${target} PRIVATE ${XXH3_DEFINITIONS})
    endif()
endfunction()

xxh3_make_library(xxh3_c23 TRUE)
add_library(xxh3::xxh3_c23 ALIAS xxh3_c23)
set_target_properties(xxh3_c23 PROPERTIES VERSION ${PROJECT_VERSION} SOVERSION 1 WINDOWS_EXPORT_ALL_SYMBOLS ON)

function(xxh3_executable target source library)
    add_executable(${target} ${source})
    target_link_libraries(${target} PRIVATE ${library})
    xxh3_warnings(${target})
endfunction()

if(XXH3_BUILD_EXAMPLES)
    xxh3_executable(xxh3_example example/example_main.c xxh3_c23)
endif()
if(XXH3_BUILD_BENCHMARKS)
    xxh3_executable(xxh3_benchmark bench/bench_main.c xxh3_c23)
endif()

if(BUILD_TESTING)
    if(XXH3_REFERENCE_TEST)
        find_path(XXHASH_INCLUDE_DIR xxhash.h REQUIRED)
        find_library(XXHASH_LIBRARY xxhash REQUIRED)
    endif()
    function(xxh3_regression suffix library)
        xxh3_executable(xxh3_test_${suffix} test/regression_main.c ${library})
        add_test(NAME regression_${suffix} COMMAND xxh3_test_${suffix} ${ARGN})
        set_tests_properties(regression_${suffix} PROPERTIES SKIP_RETURN_CODE 77)
        if(XXH3_REFERENCE_TEST)
            xxh3_executable(xxh3_reference_${suffix} test/reference_main.c ${library})
            target_include_directories(xxh3_reference_${suffix} PRIVATE ${XXHASH_INCLUDE_DIR})
            target_link_libraries(xxh3_reference_${suffix} PRIVATE ${XXHASH_LIBRARY})
            add_test(NAME upstream_${suffix} COMMAND xxh3_reference_${suffix} ${ARGN})
            set_tests_properties(upstream_${suffix} PROPERTIES SKIP_RETURN_CODE 77)
        endif()
    endfunction()
    xxh3_regression(auto xxh3_c23)
    if(XXH3_BACKENDS)
        xxh3_make_library(xxh3_scalar FALSE STATIC)
        xxh3_regression(scalar xxh3_scalar scalar)
        xxh3_make_library(xxh3_simulated_fallback TRUE STATIC)
        target_compile_definitions(xxh3_simulated_fallback PRIVATE XXH3_TEST_FORCE_BACKEND=XXH3_BACKEND_SCALAR)
        xxh3_regression(fallback xxh3_simulated_fallback scalar)
        if(XXH3_BUILD_BENCHMARKS)
            xxh3_executable(xxh3_benchmark_scalar bench/bench_main.c xxh3_scalar)
        endif()
        foreach(backend IN LISTS XXH3_BACKENDS)
            string(TOLOWER "${backend}" lower)
            xxh3_make_library(xxh3_testlib_${lower} TRUE STATIC)
            target_compile_definitions(xxh3_testlib_${lower} PRIVATE XXH3_TEST_FORCE_BACKEND=XXH3_BACKEND_${backend})
            xxh3_regression(${lower} xxh3_testlib_${lower} ${lower})
            xxh3_executable(xxh3_kernel_${lower} test/kernel_main.c xxh3_testlib_${lower})
            target_include_directories(xxh3_kernel_${lower} PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
            add_test(NAME kernel_${lower} COMMAND xxh3_kernel_${lower} ${lower})
            set_tests_properties(kernel_${lower} PROPERTIES SKIP_RETURN_CODE 77)
            if(XXH3_BUILD_BENCHMARKS)
                xxh3_executable(xxh3_benchmark_${lower} bench/bench_main.c xxh3_testlib_${lower})
            endif()
        endforeach()
    endif()
endif()

install(TARGETS xxh3_c23 EXPORT xxh3_c23Targets
    ARCHIVE DESTINATION ${CMAKE_INSTALL_LIBDIR}
    LIBRARY DESTINATION ${CMAKE_INSTALL_LIBDIR}
    RUNTIME DESTINATION ${CMAKE_INSTALL_BINDIR})
install(FILES inc/libxxh3/xxh3.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/libxxh3)
set(package_dir "${CMAKE_INSTALL_LIBDIR}/cmake/xxh3_c23")
install(EXPORT xxh3_c23Targets NAMESPACE xxh3:: DESTINATION ${package_dir})
configure_package_config_file(cmake/libxxh3Config.cmake.in
    "${CMAKE_CURRENT_BINARY_DIR}/xxh3_c23Config.cmake" INSTALL_DESTINATION ${package_dir})
write_basic_package_version_file("${CMAKE_CURRENT_BINARY_DIR}/xxh3_c23ConfigVersion.cmake"
    VERSION ${PROJECT_VERSION} COMPATIBILITY SameMajorVersion)
install(FILES "${CMAKE_CURRENT_BINARY_DIR}/xxh3_c23Config.cmake"
              "${CMAKE_CURRENT_BINARY_DIR}/xxh3_c23ConfigVersion.cmake" DESTINATION ${package_dir})
