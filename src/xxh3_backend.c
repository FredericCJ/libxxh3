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
 * @brief Backend availability, selection policy and names.
 *
 * @details Strictly conforming ISO C23. A backend is available when the
 * build compiled its kernel (XXH3_HAVE_<ISA>) and xxh3_cpu_supports()
 * confirms that the processor and operating system can run it.
 *
 * Test builds may define XXH3_TEST_FORCE_BACKEND to one enumerator. The
 * library then considers only that backend, still subject to the
 * capability check, and otherwise falls back to the scalar kernel. This
 * lets the test suite run every kernel through the public interface.
 */

#include "libxxh3/xxh3_backend.h"

#include <stddef.h>

#include "xxh3_cpu.h"

static bool is_compiled (xxh3_backend_t backend);

bool xxh3_backend_is_available (xxh3_backend_t backend)
{
    bool b_available = false;

    if (XXH3_BACKEND_SCALAR == backend)
    {
        b_available = true;
    }
    else if (is_compiled(backend))
    {
        b_available = xxh3_cpu_supports(backend);
    }
    else
    {
        b_available = false;
    }

    return b_available;
}

xxh3_backend_t xxh3_backend_active (void)
{
    xxh3_backend_t active = XXH3_BACKEND_SCALAR;

#ifdef XXH3_TEST_FORCE_BACKEND
    if (xxh3_backend_is_available(XXH3_TEST_FORCE_BACKEND))
    {
        active = XXH3_TEST_FORCE_BACKEND;
    }
#else
    /* Selection order: preferred backends first. */
    static xxh3_backend_t const g_preference[] = {
        XXH3_BACKEND_AVX512, XXH3_BACKEND_AVX2, XXH3_BACKEND_SSE2,
        XXH3_BACKEND_SVE2,   XXH3_BACKEND_NEON, XXH3_BACKEND_RVV
    };

    size_t const count  = sizeof(g_preference) / sizeof(g_preference[0U]);
    bool         b_done = false;

    for (size_t index = 0U; (index < count) && (!b_done); index++)
    {
        if (xxh3_backend_is_available(g_preference[index]))
        {
            active = g_preference[index];
            b_done = true;
        }
    }
#endif

    return active;
}

char const * xxh3_backend_name (xxh3_backend_t backend)
{
    /* Names indexed by backend value. */
    static char const * const g_names[] = { "scalar", "sse2", "avx2", "avx512",
                                            "neon",   "sve2", "rvv" };

    /* The cast turns the last, non-negative enumerator into a count. */
    static_assert((sizeof(g_names) / sizeof(g_names[0U]))
                      == ((size_t)XXH3_BACKEND_RVV + 1U),
                  "every backend has a name");

    size_t const count  = sizeof(g_names) / sizeof(g_names[0U]);
    char const * p_name = "unknown";

    /* An invalid negative value converts to a huge index (MISRA 10.5). */
    size_t const index = (size_t)backend;

    if (index < count)
    {
        p_name = g_names[index];
    }

    return p_name;
}

/* clang-format off */
/**
 * @brief Tell whether the kernel of a SIMD backend is in this library.
 *
 * @param[in] backend Backend to query.
 *
 * @return true when the build compiled the backend's kernel.
 */
static bool is_compiled (xxh3_backend_t backend)
{
    bool b_compiled = false;

    /* MISRA C:2025 Rule 16.3 forbids fall-through, so backends with the
     * same answer repeat the same clause. */
    /* NOLINTBEGIN(bugprone-branch-clone) */
    switch (backend)
    {
#ifdef XXH3_HAVE_SSE2
        case XXH3_BACKEND_SSE2:
            b_compiled = true;
        break;
#endif
#ifdef XXH3_HAVE_AVX2
        case XXH3_BACKEND_AVX2:
            b_compiled = true;
        break;
#endif
#ifdef XXH3_HAVE_AVX512
        case XXH3_BACKEND_AVX512:
            b_compiled = true;
        break;
#endif
#ifdef XXH3_HAVE_NEON
        case XXH3_BACKEND_NEON:
            b_compiled = true;
        break;
#endif
#ifdef XXH3_HAVE_SVE2
        case XXH3_BACKEND_SVE2:
            b_compiled = true;
        break;
#endif
#ifdef XXH3_HAVE_RVV
        case XXH3_BACKEND_RVV:
            b_compiled = true;
        break;
#endif
        case XXH3_BACKEND_SCALAR:
            /* The scalar kernel is not a SIMD backend. */
            b_compiled = false;
        break;
        default:
            /* Not compiled, or not a backend at all. */
            b_compiled = false;
        break;
    }
    /* NOLINTEND(bugprone-branch-clone) */

    return b_compiled;
}
/* clang-format on */

/*** end of file ***/

