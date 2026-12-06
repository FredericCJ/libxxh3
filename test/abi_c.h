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
 * @brief The C side of the test of the C and C++ views of the public types.
 *
 * @details The public headers give C and C++ different types for the same
 * objects: unsigned _BitInt(N) in C, std::uintN_t in C++. This module,
 * compiled as C23, reports the layout of every public type as C sees it,
 * and passes and returns their values across the language boundary. The
 * C++ side (test/cxx/abi_main.cpp) does the same from C++ and compares.
 *
 * Each mixing function takes twelve arguments of mixed widths, so that
 * some of them go on the stack on every supported ABI, and the order of
 * the arguments changes the result: a value passed in the wrong register,
 * stack slot or width gives another result. The C side computes the
 * expected result without crossing the boundary (abi_c_reference()).
 *
 * Deviation DEV-07: test module.
 */

#ifndef ABI_C_H
#define ABI_C_H

#include <stddef.h>

#include "libxxh3/xxh3.h"

#ifdef __cplusplus
extern "C"
{
#endif

/** @brief One layout property of a public type. */
typedef struct
{
    char const * p_name; /**< The property, such as "sizeof(xxh3_u64_t)". */
    size_t       value;  /**< Its value. */
} abi_entry_t;

/** @brief The arguments of a mixing function, in order. */
typedef struct
{
    xxh3_u32_t     u32_a;    /**< First argument. */
    xxh3_u64_t     u64_b;    /**< Second argument. */
    xxh3_u32_t     u32_c;    /**< Third argument. */
    xxh3_u64_t     u64_d;    /**< Fourth argument. */
    xxh3_u32_t     u32_e;    /**< Fifth argument. */
    xxh3_u64_t     u64_f;    /**< Sixth argument. */
    xxh3_u32_t     u32_g;    /**< Seventh argument. */
    xxh3_u64_t     u64_h;    /**< Eighth argument. */
    bool           b_i;      /**< Ninth argument. */
    xxh3_status_t  status_j; /**< Tenth argument. */
    xxh3_u32_t     u32_k;    /**< Eleventh argument. */
    xxh3_hash128_t hash_l;   /**< Twelfth argument. */
} abi_arguments_t;

/**
 * @brief Report the layout of the public types as C sees them.
 *
 * @param[out] pp_table Receives the table of properties.
 *
 * @return The number of properties.
 */
size_t abi_c_layout (abi_entry_t const ** pp_table);

/**
 * @brief The arguments that both sides pass, with their high bits set.
 *
 * @return The arguments.
 */
abi_arguments_t abi_c_arguments (void);

/**
 * @brief abi_c_mix() of abi_c_arguments(), computed in C only.
 *
 * @return The value that both sides must get from the arguments.
 */
xxh3_u64_t abi_c_reference (void);

/**
 * @brief Mix the arguments in order, in C.
 *
 * @param[in] u32_a    First argument.
 * @param[in] u64_b    Second argument.
 * @param[in] u32_c    Third argument.
 * @param[in] u64_d    Fourth argument.
 * @param[in] u32_e    Fifth argument.
 * @param[in] u64_f    Sixth argument.
 * @param[in] u32_g    Seventh argument.
 * @param[in] u64_h    Eighth argument.
 * @param[in] b_i      Ninth argument.
 * @param[in] status_j Tenth argument.
 * @param[in] u32_k    Eleventh argument.
 * @param[in] hash_l   Twelfth argument.
 *
 * @return A value that depends on every argument and on their order.
 */
xxh3_u64_t abi_c_mix (xxh3_u32_t     u32_a,
                      xxh3_u64_t     u64_b,
                      xxh3_u32_t     u32_c,
                      xxh3_u64_t     u64_d,
                      xxh3_u32_t     u32_e,
                      xxh3_u64_t     u64_f,
                      xxh3_u32_t     u32_g,
                      xxh3_u64_t     u64_h,
                      bool           b_i,
                      xxh3_status_t  status_j,
                      xxh3_u32_t     u32_k,
                      xxh3_hash128_t hash_l);

/**
 * @brief Swap the halves of a 128-bit hash, in C.
 *
 * @param[in] hash The hash.
 *
 * @return The hash with its low and high halves swapped.
 */
xxh3_hash128_t abi_c_swap (xxh3_hash128_t hash);

/**
 * @brief Complement a 32-bit value, in C.
 *
 * @param[in] value The value.
 *
 * @return Its bitwise complement.
 */
xxh3_u32_t abi_c_complement (xxh3_u32_t value);

/**
 * @brief Call the C++ side with the arguments and check its results.
 *
 * @return true when abi_cxx_mix(), abi_cxx_swap() and abi_cxx_complement()
 *         return what their C counterparts return.
 */
bool abi_c_calls_cxx (void);

/**
 * @brief Mix the arguments in order, in C++ (test/cxx/abi_main.cpp).
 *
 * @param[in] u32_a    First argument.
 * @param[in] u64_b    Second argument.
 * @param[in] u32_c    Third argument.
 * @param[in] u64_d    Fourth argument.
 * @param[in] u32_e    Fifth argument.
 * @param[in] u64_f    Sixth argument.
 * @param[in] u32_g    Seventh argument.
 * @param[in] u64_h    Eighth argument.
 * @param[in] b_i      Ninth argument.
 * @param[in] status_j Tenth argument.
 * @param[in] u32_k    Eleventh argument.
 * @param[in] hash_l   Twelfth argument.
 *
 * @return The value that abi_c_mix() returns for the same arguments.
 */
xxh3_u64_t abi_cxx_mix (xxh3_u32_t     u32_a,
                        xxh3_u64_t     u64_b,
                        xxh3_u32_t     u32_c,
                        xxh3_u64_t     u64_d,
                        xxh3_u32_t     u32_e,
                        xxh3_u64_t     u64_f,
                        xxh3_u32_t     u32_g,
                        xxh3_u64_t     u64_h,
                        bool           b_i,
                        xxh3_status_t  status_j,
                        xxh3_u32_t     u32_k,
                        xxh3_hash128_t hash_l);

/**
 * @brief Swap the halves of a 128-bit hash, in C++.
 *
 * @param[in] hash The hash.
 *
 * @return The hash with its low and high halves swapped.
 */
xxh3_hash128_t abi_cxx_swap (xxh3_hash128_t hash);

/**
 * @brief Complement a 32-bit value, in C++.
 *
 * @param[in] value The value.
 *
 * @return Its bitwise complement.
 */
xxh3_u32_t abi_cxx_complement (xxh3_u32_t value);

#ifdef __cplusplus
}
#endif

#endif /* ABI_C_H */

/*** end of file ***/

