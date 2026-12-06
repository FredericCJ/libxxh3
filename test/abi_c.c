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
 * @details See abi_c.h. The mixing arithmetic wraps modulo 2^64 by design
 * (CERT INT30-C, exception 1).
 *
 * Deviation DEV-07: test module.
 */

#include "abi_c.h"

#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"

/** Initial state of the mixing: the 64-bit FNV offset basis. */
static constexpr xxh3_u64_t g_mix_basis = 0xCBF29CE484222325U;

/** Multiplier of each mixing step: the 64-bit FNV prime. */
static constexpr xxh3_u64_t g_mix_prime = 0x00000100000001B3U;

/**
 * @brief Layout properties of the public types, as C sees them.
 *
 * @details test/cxx/abi_main.cpp lists the same properties, in the same
 * order, as C++ sees them. An enumerated type is unsigned when a value
 * below zero wraps.
 */
static abi_entry_t const g_layout[] = {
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
    { "unsigned(xxh3_status_t)",
      /* The cast makes 0 - 1 wrap when the enumerated type is unsigned. */
      (((xxh3_status_t)0 - 1) > 0) ? 1U : 0U },
    { "sizeof(xxh3_backend_t)", sizeof(xxh3_backend_t) },
    { "alignof(xxh3_backend_t)", alignof(xxh3_backend_t) },
    { "unsigned(xxh3_backend_t)",
      /* The cast makes 0 - 1 wrap when the enumerated type is unsigned. */
      (((xxh3_backend_t)0 - 1) > 0) ? 1U : 0U },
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
};

/**
 * @brief One step of the mixing: depends on the state and the value.
 *
 * @param[in] state Current state.
 * @param[in] value Value to mix in.
 *
 * @return The next state.
 */
static xxh3_u64_t mix_step (xxh3_u64_t state, xxh3_u64_t value)
{
    return (state ^ value) * g_mix_prime;
}

size_t abi_c_layout (abi_entry_t const ** pp_table)
{
    *pp_table = g_layout;

    return sizeof(g_layout) / sizeof(g_layout[0U]);
}

abi_arguments_t abi_c_arguments (void)
{
    abi_arguments_t const arguments = {
        .u32_a    = 0x80000001U,
        .u64_b    = 0x8000000000000002U,
        .u32_c    = 0xFFFFFFFEU,
        .u64_d    = 0xFEDCBA9876543210U,
        .u32_e    = 0x89ABCDEFU,
        .u64_f    = 0xFFFFFFFFFFFFFFFFU,
        .u32_g    = 0xC0000003U,
        .u64_h    = 0x8765432187654321U,
        .b_i      = true,
        .status_j = XXH3_STATUS_INVALID_STATE,
        .u32_k    = 0xDEADBEEFU,
        .hash_l   = { .low = 0x8000000000000004U, .high = 0x9000000000000005U },
    };

    return arguments;
}

xxh3_u64_t abi_c_reference (void)
{
    abi_arguments_t const args = abi_c_arguments();

    return abi_c_mix(args.u32_a,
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
}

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
    /* Lossless: the status codes are small and nonnegative. */
    state = mix_step(state, (xxh3_u64_t)status_j);
    state = mix_step(state, u32_k);
    state = mix_step(state, hash_l.low);
    state = mix_step(state, hash_l.high);

    return state;
}

xxh3_hash128_t abi_c_swap (xxh3_hash128_t hash)
{
    xxh3_hash128_t const swapped = { .low = hash.high, .high = hash.low };

    return swapped;
}

xxh3_u32_t abi_c_complement (xxh3_u32_t value)
{
    return ~value;
}

bool abi_c_calls_cxx (void)
{
    abi_arguments_t const args     = abi_c_arguments();
    xxh3_u64_t const      mixed    = abi_cxx_mix(args.u32_a,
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
    xxh3_hash128_t const  swapped  = abi_cxx_swap(args.hash_l);
    xxh3_u32_t const      inverted = abi_cxx_complement(args.u32_a);

    return (abi_c_reference() == mixed) && (args.hash_l.high == swapped.low)
           && (args.hash_l.low == swapped.high)
           && (abi_c_complement(args.u32_a) == inverted);
}

/*** end of file ***/

