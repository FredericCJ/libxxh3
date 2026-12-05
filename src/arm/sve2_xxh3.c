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
 * @brief AArch64 SVE2 kernel of the long-input algorithm (private).
 *
 * @details Vector-length agnostic: the eight accumulators are split into
 * groups of at most svcntd() lanes, and each group runs over the whole
 * input while it stays in one Z register. The vector length is a multiple
 * of 128 bits, so every group starts on an even lane and holds complete
 * pairs of neighbours; this works for 128, 256, 384, 512 or 2048 bits.
 *
 * Predicated byte loads and stores read and write exactly the active
 * octets and need no alignment; inactive lanes load as zero and are never
 * stored, so the arithmetic in between may use an all_lanes-true predicate. The
 * product is the widening svmullb_u64. SVE types are sizeless and cannot
 * be members of a structure, hence the long parameter lists.
 *
 * Deviation DEV-02: this file uses compiler intrinsics; it is compiled
 * with -march=armv8-a+sve2 only.
 */

#include "sve2_xxh3.h"

#include <arm_sve.h>
#include <limits.h>
#include <stddef.h>

#include "libxxh3/xxh3.h"
#include "xxh3_core.h"

#ifndef __ARM_FEATURE_SVE2
#error "The SVE2 kernel must be compiled with SVE2 enabled."
#endif
#if defined(__BYTE_ORDER__) && defined(__ORDER_LITTLE_ENDIAN__)
#if (__BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__)
#error "The SVE2 kernel requires a little-endian target."
#endif
#else
#error "The SVE2 kernel requires a compiler that reports byte order."
#endif

/** Number of 64-bit words in the default secret. */
#define SVE2_SECRET_WORDS (XXH3_DEFAULT_SECRET_SIZE / XXH3_LANE_SIZE)

#if CHAR_BIT != 8
#error "the SIMD kernels need 8-bit bytes"
#endif

static_assert(8U == sizeof(xxh3_u64_t), "a 64-bit lane has no padding");

static size_t     sve2_vector_lanes (void);
static svbool_t   sve2_octet_predicate (size_t lanes);
static svuint64_t sve2_load_words (xxh3_byte_t const * p_source,
                                   svbool_t            octets);
static void       sve2_store_words (xxh3_byte_t * p_destination,
                                    svbool_t      octets,
                                    svuint64_t    words);
static svuint64_t sve2_accumulate_lanes (svuint64_t          acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret,
                                         svbool_t            octets,
                                         svuint64_t          swap_indices);
static svuint64_t sve2_scramble_lanes (svuint64_t          acc,
                                       xxh3_byte_t const * p_secret,
                                       svbool_t            octets);
static size_t     sve2_accumulate_group (xxh3_u64_t *        p_acc,
                                         size_t              first_lane,
                                         size_t              position,
                                         xxh3_byte_t const * p_data,
                                         size_t              stripe_count,
                                         xxh3_byte_t const * p_secret,
                                         size_t              secret_size,
                                         xxh3_byte_t const * p_last_stripe);

void sve2_xxh3_accumulate (xxh3_u64_t *        p_acc,
                           size_t *            p_stripe_index,
                           xxh3_byte_t const * p_data,
                           size_t              stripe_count,
                           xxh3_byte_t const * p_secret,
                           size_t              secret_size,
                           xxh3_byte_t const * p_last_stripe)
{
    size_t const lanes          = sve2_vector_lanes();
    size_t       first_lane     = 0U;
    size_t       final_position = *p_stripe_index;

    /* Groups are independent: each one ends at the same block position. */
    while (first_lane < XXH3_ACCUMULATOR_COUNT)
    {
        final_position = sve2_accumulate_group(p_acc,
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

void sve2_xxh3_derive_secret (xxh3_u64_t          seed,
                              xxh3_byte_t const * p_base,
                              xxh3_byte_t *       p_secret)
{
    size_t const lanes = sve2_vector_lanes();
    size_t       word  = 0U;

    /* Even words get the seed added, odd ones subtracted. Every chunk
     * starts on an even word because the vector lane count is even. */
    svuint64_t const seeds = svdupq_n_u64(seed, 0U - seed);

    while (word < SVE2_SECRET_WORDS)
    {
        size_t const   left   = SVE2_SECRET_WORDS - word;
        size_t const   count  = (lanes < left) ? lanes : left;
        size_t const   offset = word * XXH3_LANE_SIZE;
        svbool_t const octets = sve2_octet_predicate(count);

        sve2_store_words(&p_secret[offset],
                         octets,
                         svadd_u64_x(svptrue_b64(),
                                     sve2_load_words(&p_base[offset], octets),
                                     seeds));
        word += count;
    }
}

/**
 * @brief Number of 64-bit lanes in a vector register.
 *
 * @return Between 2 and 32; always even.
 */
static size_t sve2_vector_lanes (void)
{
    /* At most 32 lanes (2048 bits): the conversion is lossless. */
    return (size_t)svcntd();
}

/**
 * @brief Predicate of the octets of the first lanes of a vector.
 *
 * @param[in] lanes Number of 64-bit lanes, at most sve2_vector_lanes().
 *
 * @return An octet predicate covering @p lanes lanes.
 */
static svbool_t sve2_octet_predicate (size_t lanes)
{
    return svwhilelt_b8_u64(0U, lanes * XXH3_LANE_SIZE);
}

/**
 * @brief Load 64-bit words from octets, without alignment needs.
 *
 * @param[in] p_source Octets to load.
 * @param[in] octets   Octets to read; the others load as zero.
 *
 * @return The vector.
 */
static svuint64_t sve2_load_words (xxh3_byte_t const * p_source,
                                   svbool_t            octets)
{
    return svreinterpret_u64_u8(svld1_u8(octets, p_source));
}

/**
 * @brief Store 64-bit words as octets, without alignment needs.
 *
 * @param[out] p_destination Octets to write.
 * @param[in]  octets        Octets to write; the others are untouched.
 * @param[in]  words         Vector to store.
 */
static void sve2_store_words (xxh3_byte_t * p_destination,
                              svbool_t      octets,
                              svuint64_t    words)
{
    svst1_u8(octets, p_destination, svreinterpret_u8_u64(words));
}

/**
 * @brief Accumulate the lanes of one group for one stripe.
 *
 * @param[in] acc          Accumulators of the group.
 * @param[in] p_data       Input octets of the group's lanes.
 * @param[in] p_secret     Secret octets of the group's lanes.
 * @param[in] octets       Octet predicate of the group's lanes.
 * @param[in] swap_indices Table index of each lane's neighbour.
 *
 * @return The updated accumulators.
 */
static svuint64_t sve2_accumulate_lanes (svuint64_t          acc,
                                         xxh3_byte_t const * p_data,
                                         xxh3_byte_t const * p_secret,
                                         svbool_t            octets,
                                         svuint64_t          swap_indices)
{
    svbool_t const   all_lanes = svptrue_b64();
    svuint64_t const data      = sve2_load_words(p_data, octets);
    svuint64_t const keyed =
        sveor_u64_x(all_lanes, data, sve2_load_words(p_secret, octets));
    svuint64_t const high = svlsr_n_u64_x(all_lanes, keyed, 32U);

    /* Widening multiply of the even (low) 32-bit halves of each lane. */
    svuint64_t const product =
        svmullb_u64(svreinterpret_u32_u64(keyed), svreinterpret_u32_u64(high));
    svuint64_t const swapped = svtbl_u64(data, swap_indices);

    return svadd_u64_x(
        all_lanes, svadd_u64_x(all_lanes, acc, swapped), product);
}

/**
 * @brief Scramble the lanes of one group at the end of a block.
 *
 * @param[in] acc      Accumulators of the group.
 * @param[in] p_secret Secret octets of the group's lanes.
 * @param[in] octets   Octet predicate of the group's lanes.
 *
 * @return The scrambled accumulators.
 */
static svuint64_t sve2_scramble_lanes (svuint64_t          acc,
                                       xxh3_byte_t const * p_secret,
                                       svbool_t            octets)
{
    svbool_t const   all_lanes = svptrue_b64();
    svuint64_t const shifted   = svlsr_n_u64_x(all_lanes, acc, 47U);
    svuint64_t const mixed     = sveor_u64_x(all_lanes,
                                         sveor_u64_x(all_lanes, acc, shifted),
                                         sve2_load_words(p_secret, octets));

    return svmul_n_u64_x(all_lanes, mixed, XXH3_PRIME32_1);
}

/**
 * @brief Run one lane group over all_lanes stripes of the call.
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
static size_t sve2_accumulate_group (xxh3_u64_t *        p_acc,
                                     size_t              first_lane,
                                     size_t              position,
                                     xxh3_byte_t const * p_data,
                                     size_t              stripe_count,
                                     xxh3_byte_t const * p_secret,
                                     size_t              secret_size,
                                     xxh3_byte_t const * p_last_stripe)
{
    size_t const block_stripes   = xxh3_core_stripes_per_block(secret_size);
    size_t const scramble_offset = secret_size - XXH3_STRIPE_SIZE;
    size_t const lanes           = sve2_vector_lanes();
    size_t const left            = XXH3_ACCUMULATOR_COUNT - first_lane;
    size_t const lane_offset     = first_lane * XXH3_LANE_SIZE;
    size_t       current         = position;
    size_t       stripe          = 0U;

    svbool_t const octets = sve2_octet_predicate((lanes < left) ? lanes : left);
    svuint64_t const swap_indices =
        sveor_n_u64_x(svptrue_b64(), svindex_u64(0U, 1U), 1U);

    /* Reading an object as octets is allowed by C23 6.5 (aliasing). */
    svuint64_t acc =
        sve2_load_words(&((xxh3_byte_t const *)p_acc)[lane_offset], octets);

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

            acc = sve2_accumulate_lanes(acc,
                                        &p_data[data_offset],
                                        &p_secret[key_offset],
                                        octets,
                                        swap_indices);
        }

        stripe += batch;
        current += batch;

        if (block_stripes == current)
        {
            acc = sve2_scramble_lanes(
                acc, &p_secret[scramble_offset + lane_offset], octets);
            current = 0U;
        }
    }

    if (NULL != p_last_stripe)
    {
        size_t const key_offset =
            (scramble_offset - XXH3_SECRET_LASTACC_START) + lane_offset;

        acc = sve2_accumulate_lanes(acc,
                                    &p_last_stripe[lane_offset],
                                    &p_secret[key_offset],
                                    octets,
                                    swap_indices);
    }

    /* Writing an object as octets is allowed by C23 6.5 (aliasing). */
    sve2_store_words(&((xxh3_byte_t *)p_acc)[lane_offset], octets, acc);

    return current;
}

/*** end of file ***/

