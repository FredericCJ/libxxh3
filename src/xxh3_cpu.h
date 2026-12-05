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
 * @details This module is the only place outside the SIMD kernels that
 * relies on compiler built-in functions and operating-system interfaces
 * (deviation DEV-02). When no SIMD kernel is compiled it is plain ISO C23
 * and reports no capability.
 */

#ifndef XXH3_CPU_H
#define XXH3_CPU_H

#include "libxxh3/xxh3_backend.h"

/**
 * @brief Tell whether the processor and the operating system can run the
 *        instructions of a SIMD backend.
 *
 * @details Answers only for backends compiled into the library; every
 * other value, including #XXH3_BACKEND_SCALAR, gives false. Nothing is
 * cached: each call queries the system again.
 *
 * @param[in] backend Backend to query.
 *
 * @return true when the backend's instructions can be executed.
 */
[[nodiscard]] bool xxh3_cpu_supports (xxh3_backend_t backend);

#endif /* XXH3_CPU_H */

/*** end of file ***/

