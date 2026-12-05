/* Baseline-ISA dispatch. Scalar-only builds use ISO C23 exclusively.
 * No feature result is cached by this library and no SIMD instruction is
 * executed here. Do not enable optional ISAs globally. */
#include "xxh3_backend_internal.h"

#if defined(XXH3_ENABLE_SSE2) || defined(XXH3_ENABLE_AVX2) || defined(XXH3_ENABLE_AVX512)
#if !defined(__x86_64__) || !defined(__GNUC__) || defined(__AVX__)
#error "x86 runtime dispatch requires a GNU-compatible baseline x86-64 target"
#endif
#endif
#if defined(XXH3_ENABLE_NEON) || defined(XXH3_ENABLE_SVE2)
#if !defined(__linux__) || !defined(__aarch64__) || defined(__ARM_FEATURE_SVE)
#error "Arm runtime dispatch requires baseline AArch64 Linux"
#endif
#include <sys/auxv.h>
#include <asm/hwcap.h>
#endif
#if defined(XXH3_ENABLE_RVV)
#if !defined(__linux__) || !defined(__riscv) || defined(__riscv_vector)
#error "RVV runtime dispatch requires baseline RISC-V Linux"
#endif
#include <sys/auxv.h>
#include <sys/prctl.h>
#endif

bool xxh3_backend_available(xxh3_backend backend)
{
    switch (backend) {
    case XXH3_BACKEND_SCALAR: return true;
#if defined(XXH3_ENABLE_SSE2)
    case XXH3_BACKEND_SSE2: return __builtin_cpu_supports("sse2") != 0;
#endif
#if defined(XXH3_ENABLE_AVX2)
    case XXH3_BACKEND_AVX2: return __builtin_cpu_supports("avx2") != 0;
#endif
#if defined(XXH3_ENABLE_AVX512)
    case XXH3_BACKEND_AVX512: return __builtin_cpu_supports("avx512f") != 0 &&
                                    __builtin_cpu_supports("avx2") != 0;
#endif
#if defined(XXH3_ENABLE_NEON)
    case XXH3_BACKEND_NEON: return (getauxval(AT_HWCAP) & HWCAP_ASIMD) != 0;
#endif
#if defined(XXH3_ENABLE_SVE2)
    case XXH3_BACKEND_SVE2:
        return (getauxval(AT_HWCAP) & HWCAP_SVE) != 0 &&
               (getauxval(AT_HWCAP2) & HWCAP2_SVE2) != 0;
#endif
#if defined(XXH3_ENABLE_RVV)
    case XXH3_BACKEND_RVV:
        /* Linux ELF HWCAP V bit: alphabet index of V (21). Unlike a
         * hardware-only query, auxv reports availability to ELF userspace. */
        if ((getauxval(AT_HWCAP) & (1UL << 21)) == 0) return false;
#if defined(PR_RISCV_V_GET_CONTROL) && defined(PR_RISCV_V_VSTATE_CTRL_CUR_MASK) && defined(PR_RISCV_V_VSTATE_CTRL_OFF)
        /* Respect a thread explicitly opting out of vector state. Do not
         * change its policy. On older kernels, rely on ELF HWCAP. */
        {
            const int control = prctl(PR_RISCV_V_GET_CONTROL, 0UL, 0UL, 0UL, 0UL);
            if (control >= 0 &&
                ((unsigned int)control & PR_RISCV_V_VSTATE_CTRL_CUR_MASK) == PR_RISCV_V_VSTATE_CTRL_OFF)
                return false;
        }
#endif
        return true;
#endif
    default: return false;
    }
}

const char *xxh3_backend_name(xxh3_backend backend)
{
    switch (backend) {
    case XXH3_BACKEND_SCALAR: return "scalar";
    case XXH3_BACKEND_SSE2: return "sse2";
    case XXH3_BACKEND_AVX2: return "avx2";
    case XXH3_BACKEND_AVX512: return "avx512";
    case XXH3_BACKEND_NEON: return "neon";
    case XXH3_BACKEND_SVE2: return "sve2";
    case XXH3_BACKEND_RVV: return "rvv";
    default: return "unknown";
    }
}

/* Immutable table, ordered by ISA preference within each architecture.
 * Different architectures cannot have simultaneous entries in one build. */
static const xxh3_backend_operations *const candidates[] = {
#if defined(XXH3_ENABLE_AVX512)
    &xxh3_avx512_operations,
#endif
#if defined(XXH3_ENABLE_AVX2)
    &xxh3_avx2_operations,
#endif
#if defined(XXH3_ENABLE_SSE2)
    &xxh3_sse2_operations,
#endif
#if defined(XXH3_ENABLE_SVE2)
    &xxh3_sve2_operations,
#endif
#if defined(XXH3_ENABLE_NEON)
    &xxh3_neon_operations,
#endif
#if defined(XXH3_ENABLE_RVV)
    &xxh3_rvv_operations,
#endif
    nullptr
};

const xxh3_backend_operations *xxh3_select_backend(void)
{
    for (size_t index = 0; candidates[index] != nullptr; ++index) {
        const xxh3_backend_operations *const candidate = candidates[index];
#if defined(XXH3_TEST_FORCE_BACKEND)
        /* Test-only selection. Never bypass hardware/OS capability checks. */
        if (candidate->kind != XXH3_TEST_FORCE_BACKEND) continue;
#endif
        if (xxh3_backend_available(candidate->kind)) return candidate;
    }
    return nullptr;
}

xxh3_backend xxh3_backend_active(void)
{
    const xxh3_backend_operations *const backend = xxh3_select_backend();
    return backend == nullptr ? XXH3_BACKEND_SCALAR : backend->kind;
}

bool xxh3_avx2_active(void)
{
    return xxh3_backend_available(XXH3_BACKEND_AVX2);
}
