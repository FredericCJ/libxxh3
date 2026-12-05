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
 * @brief Routing of stripe accumulation to the active kernel (private).
 *
 * @details The build defines XXH3_HAVE_<ISA> for every SIMD kernel linked
 * into the library. In a scalar-only build this file contains no switch at
 * all and calls the scalar kernel directly.
 *
 * WARNING: This file is compiled for the baseline instruction set. It must
 * only call kernels that xxh3_backend_active() has selected.
 *
 * The diagram doc/diagrams/dispatch.dot shows the call path from the
 * public interface to the kernels:
 * @dotfile dispatch.dot "Call path from the public interface to the kernels"
 */

#include "xxh3_dispatch.h"

#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "scalar_xxh3.h"

#if defined(XXH3_HAVE_SSE2) || defined(XXH3_HAVE_AVX2)                         \
    || defined(XXH3_HAVE_AVX512) || defined(XXH3_HAVE_NEON)                    \
    || defined(XXH3_HAVE_SVE2) || defined(XXH3_HAVE_RVV)
/** Defined when at least one SIMD kernel is linked into the library. */
#define XXH3_DISPATCH_SIMD (1)
#endif

#ifdef XXH3_HAVE_SSE2
#include "x86/sse2_xxh3.h"
#endif
#ifdef XXH3_HAVE_AVX2
#include "x86/avx2_xxh3.h"
#endif
#ifdef XXH3_HAVE_AVX512
#include "x86/avx512_xxh3.h"
#endif
#ifdef XXH3_HAVE_NEON
#include "arm/neon_xxh3.h"
#endif
#ifdef XXH3_HAVE_SVE2
#include "arm/sve2_xxh3.h"
#endif
#ifdef XXH3_HAVE_RVV
#include "riscv/rvv_xxh3.h"
#endif

/* clang-format off */
void xxh3_dispatch_accumulate (xxh3_backend_t      backend,
                               xxh3_u64_t *        p_acc,
                               size_t *            p_stripe_index,
                               xxh3_byte_t const * p_data,
                               size_t              stripe_count,
                               xxh3_byte_t const * p_secret,
                               size_t              secret_size,
                               xxh3_byte_t const * p_last_stripe)
{
#ifdef XXH3_DISPATCH_SIMD
    switch (backend)
    {
#    ifdef XXH3_HAVE_AVX512
        case XXH3_BACKEND_AVX512:
            avx512_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                   stripe_count, p_secret, secret_size,
                                   p_last_stripe);
        break;
#    endif
#    ifdef XXH3_HAVE_AVX2
        case XXH3_BACKEND_AVX2:
            avx2_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                 stripe_count, p_secret, secret_size,
                                 p_last_stripe);
        break;
#    endif
#    ifdef XXH3_HAVE_SSE2
        case XXH3_BACKEND_SSE2:
            sse2_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                 stripe_count, p_secret, secret_size,
                                 p_last_stripe);
        break;
#    endif
#    ifdef XXH3_HAVE_SVE2
        case XXH3_BACKEND_SVE2:
            sve2_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                 stripe_count, p_secret, secret_size,
                                 p_last_stripe);
        break;
#    endif
#    ifdef XXH3_HAVE_NEON
        case XXH3_BACKEND_NEON:
            neon_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                 stripe_count, p_secret, secret_size,
                                 p_last_stripe);
        break;
#    endif
#    ifdef XXH3_HAVE_RVV
        case XXH3_BACKEND_RVV:
            rvv_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                stripe_count, p_secret, secret_size,
                                p_last_stripe);
        break;
#    endif
        default:
            /* The scalar kernel runs whenever no SIMD kernel is active. */
            scalar_xxh3_accumulate(p_acc, p_stripe_index, p_data,
                                   stripe_count, p_secret, secret_size,
                                   p_last_stripe);
        break;
    }
#else
    /* Only the scalar kernel exists in this build. */
    (void)backend;
    scalar_xxh3_accumulate(p_acc, p_stripe_index, p_data, stripe_count,
                           p_secret, secret_size, p_last_stripe);
#endif
}

void xxh3_dispatch_derive_secret (xxh3_u64_t          seed,
                                  xxh3_byte_t const * p_base,
                                  xxh3_byte_t *       p_secret)
{
#ifdef XXH3_DISPATCH_SIMD
    switch (xxh3_backend_active())
    {
#    ifdef XXH3_HAVE_AVX512
        case XXH3_BACKEND_AVX512:
            avx512_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
#    ifdef XXH3_HAVE_AVX2
        case XXH3_BACKEND_AVX2:
            avx2_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
#    ifdef XXH3_HAVE_SSE2
        case XXH3_BACKEND_SSE2:
            sse2_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
#    ifdef XXH3_HAVE_SVE2
        case XXH3_BACKEND_SVE2:
            sve2_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
#    ifdef XXH3_HAVE_NEON
        case XXH3_BACKEND_NEON:
            neon_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
#    ifdef XXH3_HAVE_RVV
        case XXH3_BACKEND_RVV:
            rvv_xxh3_derive_secret(seed, p_base, p_secret);
        break;
#    endif
        default:
            /* The scalar kernel runs whenever no SIMD kernel is active. */
            scalar_xxh3_derive_secret(seed, p_base, p_secret);
        break;
    }
#else
    scalar_xxh3_derive_secret(seed, p_base, p_secret);
#endif
}
/* clang-format on */

/*** end of file ***/

