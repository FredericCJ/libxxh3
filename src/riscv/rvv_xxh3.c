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
 * @brief RISC-V V 1.0 kernel of the long-input algorithm (private).
 *
 * @details Vector-length agnostic: the eight accumulators are split into
 * groups of at most VLMAX(e64, m1) lanes, and each group runs over the
 * whole input while it stays in one vector register. The V extension
 * guarantees VLEN >= 128 as a power of two, so every group starts on an
 * even lane and holds complete pairs of neighbours.
 *
 * Every request asks for at most VLMAX elements, for which the
 * specification fixes vl = AVL; no implementation-chosen odd vector length
 * can occur. Byte loads and stores need no alignment. RVV types are
 * sizeless and cannot be members of a structure, hence the long parameter
 * lists.
 *
 * Deviation DEV-02: this file uses compiler intrinsics; it is compiled
 * with -march=rv64gcv only.
 */

#include "rvv_xxh3.h"

#include <limits.h>
#include <riscv_vector.h>
#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

#ifndef __riscv_vector
#error "The RVV kernel must be compiled with the V extension enabled."
#endif
#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__)
#if (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#error "The RVV kernel requires a little-endian target."
#endif
#else
#error "The RVV kernel requires a compiler that reports byte order."
#endif

/** Number of 64-bit words in the default secret. */
#define RVV_SECRET_WORDS (XXH3_DEFAULT_SECRET_SIZE / XXH3_LANE_SIZE)

#if CHAR_BIT != 8
#error "the SIMD kernels need 8-bit bytes"
#endif

static_assert(8U == sizeof(xxh3_u64_t), "a 64-bit lane has no padding");

static vuint64m1_t rvv_load_words (xxh3_byte_t const * p_source, size_t lanes);
static void        rvv_store_words (xxh3_byte_t * p_destination,
                                    size_t        lanes,
                                    vuint64m1_t   words);
static vuint64m1_t rvv_accumulate_lanes (vuint64m1_t         acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret,
                                         size_t              lanes,
                                         vuint64m1_t         swap_indices);
static vuint64m1_t rvv_scramble_lanes (vuint64m1_t         acc,
                                       xxh3_byte_t const * p_secret,
                                       size_t              lanes);
static size_t      rvv_accumulate_group (xxh3_u64_t *        p_acc,
                                         size_t              first_lane,
                                         size_t              position,
                                         xxh3_byte_t const * p_data,
                                         size_t              stripe_count,
                                         xxh3_byte_t const * p_secret,
                                         size_t              secret_size,
                                         xxh3_byte_t const * p_last_stripe);

void rvv_xxh3_accumulate (xxh3_u64_t *        p_acc,
                          size_t *            p_stripe_index,
                          xxh3_byte_t const * p_data,
                          size_t              stripe_count,
                          xxh3_byte_t const * p_secret,
                          size_t              secret_size,
                          xxh3_byte_t const * p_last_stripe)
{
    size_t const lanes          = __riscv_vsetvlmax_e64m1();
    size_t       first_lane     = 0U;
    size_t       final_position = *p_stripe_index;

    /* Groups are independent: each one ends at the same block position. */
    while (first_lane < XXH3_ACCUMULATOR_COUNT)
    {
        final_position = rvv_accumulate_group(p_acc,
                                              first_lane,
                                              *p_stripe_index,
                                              p_data,
                                              stripe_count,
                                              p_secret,
                                              secret_size,
                                              p_last_stripe);
        first_lane += lanes;
    }

    *p_stripe_index = final_position;
}

void rvv_xxh3_derive_secret (xxh3_u64_t          seed,
                             xxh3_byte_t const * p_base,
                             xxh3_byte_t *       p_secret)
{
    size_t const lanes = __riscv_vsetvlmax_e64m1();
    size_t       word  = 0U;

    /* Even words get the seed added, odd ones subtracted. Every chunk
     * starts on an even word because the vector lane count is even. */
    vbool64_t const odd = __riscv_vmsne_vx_u64m1_b64(
        __riscv_vand_vx_u64m1(__riscv_vid_v_u64m1(lanes), 1U, lanes),
        0U,
        lanes);
    vuint64m1_t const seeds =
        __riscv_vmerge_vvm_u64m1(__riscv_vmv_v_x_u64m1(seed, lanes),
                                 __riscv_vmv_v_x_u64m1(0U - seed, lanes),
                                 odd,
                                 lanes);

    while (word < RVV_SECRET_WORDS)
    {
        size_t const left   = RVV_SECRET_WORDS - word;
        size_t const count  = (lanes < left) ? lanes : left;
        size_t const offset = word * XXH3_LANE_SIZE;

        rvv_store_words(
            &p_secret[offset],
            count,
            __riscv_vadd_vv_u64m1(
                rvv_load_words(&p_base[offset], count), seeds, count));
        word += count;
    }
}

/**
 * @brief Load 64-bit words from octets, without alignment needs.
 *
 * @param[in] p_source Octets of @p lanes words.
 * @param[in] lanes    Number of words, at most VLMAX(e64, m1).
 *
 * @return The vector.
 */
static vuint64m1_t rvv_load_words (xxh3_byte_t const * p_source, size_t lanes)
{
    return __riscv_vreinterpret_v_u8m1_u64m1(
        __riscv_vle8_v_u8m1(p_source, lanes * XXH3_LANE_SIZE));
}

/**
 * @brief Store 64-bit words as octets, without alignment needs.
 *
 * @param[out] p_destination Octets of @p lanes words.
 * @param[in]  lanes         Number of words, at most VLMAX(e64, m1).
 * @param[in]  words         Vector to store.
 */
static void rvv_store_words (xxh3_byte_t * p_destination,
                             size_t        lanes,
                             vuint64m1_t   words)
{
    __riscv_vse8_v_u8m1(p_destination,
                        __riscv_vreinterpret_v_u64m1_u8m1(words),
                        lanes * XXH3_LANE_SIZE);
}

/**
 * @brief Accumulate the lanes of one group for one stripe.
 *
 * @param[in] acc          Accumulators of the group.
 * @param[in] p_data       Input octets of the group's lanes.
 * @param[in] p_secret     Secret octets of the group's lanes.
 * @param[in] lanes        Number of lanes of the group.
 * @param[in] swap_indices Gather index of each lane's neighbour.
 *
 * @return The updated accumulators.
 */
static vuint64m1_t rvv_accumulate_lanes (vuint64m1_t         acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret,
                                         size_t              lanes,
                                         vuint64m1_t         swap_indices)
{
    vuint64m1_t const data = rvv_load_words(p_data, lanes);
    vuint64m1_t const keyed =
        __riscv_vxor_vv_u64m1(data, rvv_load_words(p_secret, lanes), lanes);
    vuint64m1_t const low  = __riscv_vand_vx_u64m1(keyed, 0xFFFFFFFFU, lanes);
    vuint64m1_t const high = __riscv_vsrl_vx_u64m1(keyed, 32U, lanes);
    vuint64m1_t const product = __riscv_vmul_vv_u64m1(low, high, lanes);
    vuint64m1_t const swapped =
        __riscv_vrgather_vv_u64m1(data, swap_indices, lanes);

    return __riscv_vadd_vv_u64m1(
        __riscv_vadd_vv_u64m1(acc, swapped, lanes), product, lanes);
}

/**
 * @brief Scramble the lanes of one group at the end of a block.
 *
 * @param[in] acc      Accumulators of the group.
 * @param[in] p_secret Secret octets of the group's lanes.
 * @param[in] lanes    Number of lanes of the group.
 *
 * @return The scrambled accumulators.
 */
static vuint64m1_t rvv_scramble_lanes (vuint64m1_t         acc,
                                       xxh3_byte_t const * p_secret,
                                       size_t              lanes)
{
    vuint64m1_t const shifted = __riscv_vsrl_vx_u64m1(acc, 47U, lanes);
    vuint64m1_t const mixed =
        __riscv_vxor_vv_u64m1(__riscv_vxor_vv_u64m1(acc, shifted, lanes),
                              rvv_load_words(p_secret, lanes),
                              lanes);

    return __riscv_vmul_vx_u64m1(mixed, XXH3_PRIME32_1, lanes);
}

/**
 * @brief Run one lane group over all stripes of the call.
 *
 * @param[in,out] p_acc         #XXH3_ACCUMULATOR_COUNT accumulators.
 * @param[in]     first_lane    First lane of the group.
 * @param[in]     position      Block position at the start of the call.
 * @param[in]     p_data        Regular stripes, or NULL if none.
 * @param[in]     stripe_count  Number of regular stripes.
 * @param[in]     p_secret      Secret of @p secret_size octets.
 * @param[in]     secret_size   Secret size.
 * @param[in]     p_last_stripe Last stripe of the input, or NULL.
 *
 * @return The block position after the regular stripes.
 */
static size_t rvv_accumulate_group (xxh3_u64_t *        p_acc,
                                    size_t              first_lane,
                                    size_t              position,
                                    xxh3_byte_t const * p_data,
                                    size_t              stripe_count,
                                    xxh3_byte_t const * p_secret,
                                    size_t              secret_size,
                                    xxh3_byte_t const * p_last_stripe)
{
    size_t const block_stripes    = xxh3_core_stripes_per_block(secret_size);
    size_t const scramble_offset  = secret_size - XXH3_STRIPE_SIZE;
    size_t const rvv_vector_lanes = __riscv_vsetvlmax_e64m1();
    size_t const left             = XXH3_ACCUMULATOR_COUNT - first_lane;
    size_t const lanes = (rvv_vector_lanes < left) ? rvv_vector_lanes : left;
    size_t const lane_offset = first_lane * XXH3_LANE_SIZE;
    size_t       current     = position;
    size_t       stripe      = 0U;

    vuint64m1_t const swap_indices = __riscv_vxor_vx_u64m1(
        __riscv_vid_v_u64m1(rvv_vector_lanes), 1U, rvv_vector_lanes);

    /* Reading an object as octets is allowed by C23 6.5 (aliasing). */
    vuint64m1_t acc =
        rvv_load_words(&((xxh3_byte_t const *)p_acc)[lane_offset], lanes);

    /* Each batch ends at the end of the input or of the current block. */
    while (stripe < stripe_count)
    {
        size_t const remaining = stripe_count - stripe;
        size_t const room      = block_stripes - current;
        size_t const batch     = (remaining < room) ? remaining : room;

        for (size_t step = 0U; step < batch; step++)
        {
            size_t const data_offset =
                ((stripe + step) * XXH3_STRIPE_SIZE) + lane_offset;
            size_t const key_offset =
                ((current + step) * XXH3_SECRET_CONSUME_RATE) + lane_offset;

            acc = rvv_accumulate_lanes(acc,
                                       &p_data[data_offset],
                                       &p_secret[key_offset],
                                       lanes,
                                       swap_indices);
        }

        stripe += batch;
        current += batch;

        if (block_stripes == current)
        {
            acc = rvv_scramble_lanes(
                acc, &p_secret[scramble_offset + lane_offset], lanes);
            current = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        size_t const key_offset =
            (scramble_offset - XXH3_SECRET_LASTACC_START) + lane_offset;

        acc = rvv_accumulate_lanes(acc,
                                   &p_last_stripe[lane_offset],
                                   &p_secret[key_offset],
                                   lanes,
                                   swap_indices);
    }

    /* Writing an object as octets is allowed by C23 6.5 (aliasing). */
    rvv_store_words(&((xxh3_byte_t *)p_acc)[lane_offset], lanes, acc);

    return current;
}

/*** end of file ***/

