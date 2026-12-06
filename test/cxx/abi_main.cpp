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
 * @brief The C++ side of the test of the C and C++ views of the public
 * types.
 *
 * @details C sees unsigned _BitInt(N) where C++ sees std::uintN_t. The
 * program compares the layout of every public type in both views (sizes,
 * alignments, member offsets and the signedness of the enumerated types),
 * then passes values across the language boundary in both directions:
 * twelve arguments of mixed widths with their high bits set, a structure
 * by value, and 32-bit and 64-bit results. The C side is test/abi_c.c,
 * compiled as C23 by the C compiler of the build, which may differ from
 * the C++ compiler.
 *
 * Deviation DEV-07: host program; it uses the hosted standard library.
 */

#include "abi_c.h"

#include <libxxh3/xxh3.h>
#include <libxxh3/xxh3_backend.h>
#include <libxxh3/xxh3_stream.h>

#include <array>
#include <cstddef>
#include <cstdint>
#include <iterator>
#include <string_view>
#include <type_traits>

#include "test_support.h"

namespace
{

/** Initial state of the mixing: the 64-bit FNV offset basis. */
constexpr xxh3_u64_t g_mix_basis = 0xCBF29CE484222325U;

/** Multiplier of each mixing step: the 64-bit FNV prime. */
constexpr xxh3_u64_t g_mix_prime = 0x00000100000001B3U;

/**
 * @brief Whether an enumerated type is unsigned, as abi_c.c reports it.
 *
 * @tparam enumeration The enumerated type.
 *
 * @return 1 when its underlying type is unsigned, else 0.
 */
template <typename enumeration> constexpr std::size_t is_unsigned ()
{
    return std::is_unsigned_v<std::underlying_type_t<enumeration>> ? 1U : 0U;
}

/** Layout properties of the public types, as C++ sees them. */
constexpr std::array<abi_entry_t, 44U> g_layout{ {
    { "sizeof(bool)", sizeof(bool) },
    { "alignof(bool)", alignof(bool) },
    { "sizeof(xxh3_u32_t)", sizeof(xxh3_u32_t) },
    { "alignof(xxh3_u32_t)", alignof(xxh3_u32_t) },
    { "sizeof(xxh3_u64_t)", sizeof(xxh3_u64_t) },
    { "alignof(xxh3_u64_t)", alignof(xxh3_u64_t) },
    { "sizeof(xxh3_byte_t)", sizeof(xxh3_byte_t) },
    { "alignof(xxh3_byte_t)", alignof(xxh3_byte_t) },
    { "sizeof(xxh3_status_t)", sizeof(xxh3_status_t) },
    { "alignof(xxh3_status_t)", alignof(xxh3_status_t) },
    { "unsigned(xxh3_status_t)", is_unsigned<xxh3_status_t>() },
    { "sizeof(xxh3_backend_t)", sizeof(xxh3_backend_t) },
    { "alignof(xxh3_backend_t)", alignof(xxh3_backend_t) },
    { "unsigned(xxh3_backend_t)", is_unsigned<xxh3_backend_t>() },
    { "sizeof(xxh3_hash128_t)", sizeof(xxh3_hash128_t) },
    { "alignof(xxh3_hash128_t)", alignof(xxh3_hash128_t) },
    { "offsetof(xxh3_hash128_t, low)", offsetof(xxh3_hash128_t, low) },
    { "offsetof(xxh3_hash128_t, high)", offsetof(xxh3_hash128_t, high) },
    { "sizeof(xxh3_canonical64_t)", sizeof(xxh3_canonical64_t) },
    { "alignof(xxh3_canonical64_t)", alignof(xxh3_canonical64_t) },
    { "offsetof(xxh3_canonical64_t, bytes)",
      offsetof(xxh3_canonical64_t, bytes) },
    { "sizeof(xxh3_canonical128_t)", sizeof(xxh3_canonical128_t) },
    { "alignof(xxh3_canonical128_t)", alignof(xxh3_canonical128_t) },
    { "offsetof(xxh3_canonical128_t, bytes)",
      offsetof(xxh3_canonical128_t, bytes) },
    { "sizeof(xxh3_secret_t)", sizeof(xxh3_secret_t) },
    { "alignof(xxh3_secret_t)", alignof(xxh3_secret_t) },
    { "offsetof(xxh3_secret_t, bytes)", offsetof(xxh3_secret_t, bytes) },
    { "sizeof(xxh3_stream_t)", sizeof(xxh3_stream_t) },
    { "alignof(xxh3_stream_t)", alignof(xxh3_stream_t) },
    { "offsetof(xxh3_stream_t, acc)", offsetof(xxh3_stream_t, acc) },
    { "offsetof(xxh3_stream_t, total_length)",
      offsetof(xxh3_stream_t, total_length) },
    { "offsetof(xxh3_stream_t, seed)", offsetof(xxh3_stream_t, seed) },
    { "offsetof(xxh3_stream_t, marker)", offsetof(xxh3_stream_t, marker) },
    { "offsetof(xxh3_stream_t, p_secret)", offsetof(xxh3_stream_t, p_secret) },
    { "offsetof(xxh3_stream_t, secret_size)",
      offsetof(xxh3_stream_t, secret_size) },
    { "offsetof(xxh3_stream_t, stripe_index)",
      offsetof(xxh3_stream_t, stripe_index) },
    { "offsetof(xxh3_stream_t, short_length)",
      offsetof(xxh3_stream_t, short_length) },
    { "offsetof(xxh3_stream_t, pending_length)",
      offsetof(xxh3_stream_t, pending_length) },
    { "offsetof(xxh3_stream_t, b_long_mode)",
      offsetof(xxh3_stream_t, b_long_mode) },
    { "offsetof(xxh3_stream_t, b_short_secret)",
      offsetof(xxh3_stream_t, b_short_secret) },
    { "offsetof(xxh3_stream_t, derived_secret)",
      offsetof(xxh3_stream_t, derived_secret) },
    { "offsetof(xxh3_stream_t, short_data)",
      offsetof(xxh3_stream_t, short_data) },
    { "offsetof(xxh3_stream_t, previous_stripe)",
      offsetof(xxh3_stream_t, previous_stripe) },
    { "offsetof(xxh3_stream_t, pending_stripe)",
      offsetof(xxh3_stream_t, pending_stripe) },
} };

/**
 * @brief One step of the mixing: depends on the state and the value.
 *
 * @param[in] state Current state.
 * @param[in] value Value to mix in.
 *
 * @return The next state.
 */
constexpr xxh3_u64_t mix_step (xxh3_u64_t state, xxh3_u64_t value)
{
    return (state ^ value) * g_mix_prime;
}

/**
 * @brief Compare the layout that C reports with that of C++.
 */
void check_layout ()
{
    abi_entry_t const * p_table = nullptr;
    std::size_t const   count   = abi_c_layout(&p_table);
    std::size_t         index   = 0U;

    test_check_u64(count, g_layout.size(), "layout properties", 0U);
    for (abi_entry_t const & entry : g_layout)
    {
        if (index < count)
        {
            abi_entry_t const & reported =
                *std::next(p_table, static_cast<std::ptrdiff_t>(index));
            test_check(std::string_view{ reported.p_name } == entry.p_name,
                       entry.p_name,
                       index);
            test_check_u64(reported.value, entry.value, entry.p_name, index);
        }
        index++;
    }
}

/**
 * @brief Call the C functions from C++ and check their results.
 */
void check_calls_to_c ()
{
    abi_arguments_t const args     = abi_c_arguments();
    xxh3_u64_t const      mixed    = abi_c_mix(args.u32_a,
                                       args.u64_b,
                                       args.u32_c,
                                       args.u64_d,
                                       args.u32_e,
                                       args.u64_f,
                                       args.u32_g,
                                       args.u64_h,
                                       args.b_i,
                                       args.status_j,
                                       args.u32_k,
                                       args.hash_l);
    xxh3_hash128_t const  swapped  = abi_c_swap(args.hash_l);
    xxh3_u32_t const      inverted = abi_c_complement(args.u32_a);

    test_check_u64(mixed, abi_c_reference(), "C mixing from C++", 0U);
    test_check_hash128(
        swapped, { args.hash_l.high, args.hash_l.low }, "C swap from C++", 0U);
    test_check_u64(inverted, ~args.u32_a, "C complement from C++", 0U);
}

} // namespace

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
                        xxh3_hash128_t hash_l)
{
    xxh3_u64_t state = g_mix_basis;

    state = mix_step(state, u32_a);
    state = mix_step(state, u64_b);
    state = mix_step(state, u32_c);
    state = mix_step(state, u64_d);
    state = mix_step(state, u32_e);
    state = mix_step(state, u64_f);
    state = mix_step(state, u32_g);
    state = mix_step(state, u64_h);
    state = mix_step(state, b_i ? 1U : 0U);
    // Lossless: the status codes are small and nonnegative.
    state = mix_step(state, static_cast<xxh3_u64_t>(status_j));
    state = mix_step(state, u32_k);
    state = mix_step(state, hash_l.low);
    state = mix_step(state, hash_l.high);

    return state;
}

xxh3_hash128_t abi_cxx_swap (xxh3_hash128_t hash)
{
    return { hash.high, hash.low };
}

xxh3_u32_t abi_cxx_complement (xxh3_u32_t value)
{
    return ~value;
}

/**
 * @brief Compare the two views of the public types.
 *
 * @return EXIT_SUCCESS when every check passed.
 */
int main ()
{
    check_layout();
    check_calls_to_c();
    test_check(abi_c_calls_cxx(), "C++ functions from C", 0U);

    return test_finish("cxx_abi");
}

/*** end of file ***/

