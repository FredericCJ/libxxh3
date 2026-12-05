/*
 * SPDX-License-Identifier: MPL-2.0
 * Copyright (c) 2026 FredericCJF
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at mozilla.org/MPL/2.0/.
 */

/**
 * @file
 * @brief Processor and operating-system capability queries (private).
 *
 * @details Detection methods:
 * - x86-64: the GNU built-in __builtin_cpu_supports(), which also checks
 *   that the operating system saves the vector registers (XCR0);
 * - AArch64 Linux: the HWCAP_ASIMD, HWCAP_SVE and HWCAP2_SVE2 bits of the
 *   ELF auxiliary vector;
 * - RISC-V 64 Linux: the V bit (letter index 21) of AT_HWCAP, and the
 *   per-thread vector policy reported by prctl() where the kernel has it.
 *
 * Deviation DEV-02 covers the built-ins and the operating-system calls of
 * this file; they are compiled only together with a SIMD kernel.
 */

#include "xxh3_cpu.h"

#include "libxxh3/xxh3_backend.h"

#if defined(XXH3_HAVE_NEON) || defined(XXH3_HAVE_SVE2)
#include <asm/hwcap.h>
#include <sys/auxv.h>
#endif

#ifdef XXH3_HAVE_RVV
#include <sys/auxv.h>
#include <sys/prctl.h>
#endif

#if defined(XXH3_HAVE_NEON) || defined(XXH3_HAVE_SVE2) || defined(XXH3_HAVE_RVV)
/** Capability words of the ELF auxiliary vector. */
typedef enum
{
    XXH3_HWCAP_WORD1, /**< AT_HWCAP. */
    XXH3_HWCAP_WORD2  /**< AT_HWCAP2. */
} xxh3_hwcap_word_t;

static bool hwcap_has (xxh3_hwcap_word_t word, xxh3_u64_t bits);
#endif

#ifdef XXH3_HAVE_RVV
/** AT_HWCAP bit of the V extension: its letter index in the alphabet. */
#define XXH3_HWCAP_RISCV_V ((xxh3_u64_t)1U << 21U)

static bool rvv_is_enabled (void);
#endif

/* clang-format off */
bool xxh3_cpu_supports (xxh3_backend_t backend)
{
    bool b_supported = false;

    /* MISRA C:2025 Rule 16.3 forbids fall-through, so backends with the
     * same answer repeat the same clause. */
    /* NOLINTBEGIN(bugprone-branch-clone) */
    switch (backend)
    {
#ifdef XXH3_HAVE_SSE2
        case XXH3_BACKEND_SSE2:
            __builtin_cpu_init();
            b_supported = (0 != __builtin_cpu_supports("sse2"));
        break;
#endif
#ifdef XXH3_HAVE_AVX2
        case XXH3_BACKEND_AVX2:
            __builtin_cpu_init();
            b_supported = (0 != __builtin_cpu_supports("avx2"));
        break;
#endif
#ifdef XXH3_HAVE_AVX512
        case XXH3_BACKEND_AVX512:
            /* The kernel is compiled for AVX-512F, which implies AVX2. */
            __builtin_cpu_init();
            b_supported = ((0 != __builtin_cpu_supports("avx512f"))
                           && (0 != __builtin_cpu_supports("avx2")));
        break;
#endif
#ifdef XXH3_HAVE_NEON
        case XXH3_BACKEND_NEON:
            b_supported = hwcap_has(XXH3_HWCAP_WORD1, HWCAP_ASIMD);
        break;
#endif
#ifdef XXH3_HAVE_SVE2
        case XXH3_BACKEND_SVE2:
            b_supported = ((hwcap_has(XXH3_HWCAP_WORD1, HWCAP_SVE))
                           && (hwcap_has(XXH3_HWCAP_WORD2, HWCAP2_SVE2)));
        break;
#endif
#ifdef XXH3_HAVE_RVV
        case XXH3_BACKEND_RVV:
            b_supported = rvv_is_enabled();
        break;
#endif
        case XXH3_BACKEND_SCALAR:
            /* Not a SIMD backend: xxh3_backend_is_available() answers. */
            b_supported = false;
        break;
        default:
            /* Not a SIMD backend of this build. */
            b_supported = false;
        break;
    }
    /* NOLINTEND(bugprone-branch-clone) */

    return b_supported;
}
/* clang-format on */

#ifdef XXH3_HAVE_RVV
/**
 * @brief Tell whether this thread may execute vector instructions.
 *
 * @details The auxiliary vector says whether the processor and kernel
 * support V. A thread can additionally be denied the vector unit; the
 * kernel reports that through PR_RISCV_V_GET_CONTROL, and older kernels or
 * emulators that lack the request make prctl() fail, in which case the
 * auxiliary vector alone decides. The thread's policy is never changed.
 *
 * @return true when vector instructions can be executed.
 */
static bool rvv_is_enabled (void)
{
    bool b_enabled = hwcap_has(XXH3_HWCAP_WORD1, XXH3_HWCAP_RISCV_V);

#if defined(PR_RISCV_V_GET_CONTROL)                                            \
    && defined(PR_RISCV_V_VSTATE_CTRL_CUR_MASK)                                \
    && defined(PR_RISCV_V_VSTATE_CTRL_OFF)
    if (b_enabled)
    {
        int const control = prctl(PR_RISCV_V_GET_CONTROL, 0UL, 0UL, 0UL, 0UL);

        /* A negative result means the request is unknown: keep HWCAP. */
        if (control >= 0)
        {
            /* The casts keep non-negative values of at most 31 bits. */
            xxh3_u32_t const policy =
                (xxh3_u32_t)control
                & (xxh3_u32_t)PR_RISCV_V_VSTATE_CTRL_CUR_MASK;
            xxh3_u32_t const off = (xxh3_u32_t)PR_RISCV_V_VSTATE_CTRL_OFF;

            b_enabled = (off != policy);
        }
    }
#endif

    return b_enabled;
}
#endif

#if defined(XXH3_HAVE_NEON) || defined(XXH3_HAVE_SVE2) || defined(XXH3_HAVE_RVV)
/**
 * @brief Test bits of a capability word of the ELF auxiliary vector.
 *
 * @param[in] word Capability word to read.
 * @param[in] bits Bits that must all be set.
 *
 * @return true when every bit of @p bits is set in the word.
 */
static bool hwcap_has (xxh3_hwcap_word_t word, xxh3_u64_t bits)
{
    unsigned long auxval = 0UL;

    if (XXH3_HWCAP_WORD2 == word)
    {
        auxval = getauxval(AT_HWCAP2);
    }
    else
    {
        auxval = getauxval(AT_HWCAP);
    }

    /* Linux targets of these kernels are LP64: the cast is lossless. */
    xxh3_u64_t const value = (xxh3_u64_t)auxval;

    return (bits == (value & bits));
}
#endif

/*** end of file ***/

