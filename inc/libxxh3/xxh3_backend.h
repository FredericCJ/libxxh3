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
 * @brief Instruction-set backends of the long-input algorithm (public
 *        interface).
 *
 * @details Inputs longer than #XXH3_SHORT_INPUT_MAX octets, and secret
 * derivation, run on one of several kernels. The portable scalar kernel is
 * always present; SIMD kernels are compiled when the target and compiler
 * support them and are used only when the processor and operating system
 * also do. The result never depends on the backend.
 *
 * Selection happens on every call, with this fixed preference: AVX-512,
 * AVX2, SSE2 on x86-64; SVE2, NEON on AArch64; RVV on RISC-V 64; scalar
 * otherwise. Nothing is cached, so the library holds no mutable global
 * state.
 */

#ifndef LIBXXH3_XXH3_BACKEND_H
#define LIBXXH3_XXH3_BACKEND_H

#include "xxh3.h"

#ifdef __cplusplus
extern "C"
{
#endif

/**
 * @defgroup xxh3_backends Backends
 * @ingroup xxh3_api
 * @brief Tell which instruction-set kernel hashes long inputs. The results
 *        never depend on it.
 * @{
 */

/** @brief Kernels of the long-input algorithm. */
typedef enum
{
    XXH3_BACKEND_SCALAR = 0, /**< Portable ISO C23, always available. */
    XXH3_BACKEND_SSE2,       /**< x86-64 SSE2, 128-bit vectors. */
    XXH3_BACKEND_AVX2,       /**< x86-64 AVX2, 256-bit vectors. */
    XXH3_BACKEND_AVX512,     /**< x86-64 AVX-512F, 512-bit vectors. */
    XXH3_BACKEND_NEON,       /**< AArch64 Advanced SIMD, 128 bits. */
    XXH3_BACKEND_SVE2,       /**< AArch64 SVE2, scalable vectors. */
    XXH3_BACKEND_RVV         /**< RISC-V V 1.0, scalable vectors. */
} xxh3_backend_t;

/**
 * @brief Tell whether a backend can run in this process.
 *
 * @param[in] backend Backend to query, possibly invalid.
 *
 * @return true when the backend was compiled into the library and the
 *         processor and operating system support it; false otherwise.
 */
[[nodiscard]] bool xxh3_backend_is_available (xxh3_backend_t backend);

/**
 * @brief Report the backend that hashing calls currently use.
 *
 * @return The preferred available backend; #XXH3_BACKEND_SCALAR when no
 *         SIMD backend is available.
 */
[[nodiscard]] xxh3_backend_t xxh3_backend_active (void);

/**
 * @brief Name a backend.
 *
 * @param[in] backend Backend, possibly invalid.
 *
 * @return A static, NUL-terminated, lowercase name such as "avx2", or
 *         "unknown" for an invalid value.
 */
[[nodiscard]] char const * xxh3_backend_name (xxh3_backend_t backend);

/** @} */

#ifdef __cplusplus
}
#endif

#endif /* LIBXXH3_XXH3_BACKEND_H */

/*** end of file ***/

