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
 * @brief Throughput benchmark of XXH3-64, in one call and streamed.
 *
 * @details Usage: bench_main [--quick]
 *
 * For each input length, the program hashes about 128 MiB (16 MiB with
 * --quick) three times in each mode and prints, as CSV on the standard
 * output, the median throughput in decimal megabytes per second of
 * processor time, measured with clock(). The streamed mode feeds 4 KiB
 * updates. Successive messages start at varying offsets so that every
 * alignment is exercised.
 *
 * The figures depend on the machine and its load: compare only runs of the
 * same machine. The arithmetic uses integers only.
 *
 * Deviation DEV-07: host program; it uses stdio, the heap and clock().
 */

#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "libxxh3/xxh3.h"
#include "libxxh3/xxh3_backend.h"
#include "libxxh3/xxh3_stream.h"

/** Octets hashed per trial. */
#define BENCH_TRIAL_OCTETS (134217728U)

/** Octets hashed per trial with --quick. */
#define BENCH_QUICK_OCTETS (16777216U)

/** Longest input length. */
#define BENCH_MAX_LENGTH (16777216U)

/** Number of start offsets of successive messages. */
#define BENCH_OFFSETS (32U)

/** Octets per update of the streamed mode. */
#define BENCH_CHUNK (4096U)

/** Number of trials per measurement; the median is reported. */
#define BENCH_TRIALS (3U)

/** Octets per decimal megabyte. */
#define BENCH_MEGABYTE (1000000U)

/** Seed of the input generator. */
#define BENCH_SEED (0x123456789ABCDEF0U)

/** Measured modes. */
typedef enum
{
    BENCH_ONE_SHOT, /**< One call per message. */
    BENCH_STREAMED  /**< Updates of #BENCH_CHUNK octets per message. */
} bench_mode_t;

/** Input lengths, around the algorithm's thresholds. */
static size_t const g_lengths[] = { 240U,   241U,     1024U,
                                    16384U, 1048576U, BENCH_MAX_LENGTH };

/** Keeps the results alive so that no hashing can be optimized away. */
static xxh3_u64_t volatile g_sink = 0U;

static bool       hash_message (xxh3_byte_t const * p_message,
                                size_t              length,
                                bench_mode_t        mode,
                                xxh3_u64_t *        p_hash);
static xxh3_u64_t measure (xxh3_byte_t const * p_data,
                           size_t              length,
                           size_t              repetitions,
                           bench_mode_t        mode);
static xxh3_u64_t median (xxh3_u64_t const * p_values);
static void       fill_input (xxh3_byte_t * p_data, size_t size);

/**
 * @brief Measure the throughput of every mode and print it as CSV.
 *
 * @param[in] argc Argument count.
 * @param[in] argv Arguments: none, or --quick for a short run.
 *
 * @return EXIT_SUCCESS, or EXIT_FAILURE on a usage error or when a hash
 *         call fails.
 */
/* cppcheck-suppress constParameter ; ISO C fixes the parameters of main */
int main (int argc, char * argv[])
{
    int           status   = EXIT_FAILURE;
    size_t const  size     = BENCH_MAX_LENGTH + BENCH_OFFSETS;
    size_t const  count    = sizeof(g_lengths) / sizeof(g_lengths[0U]);
    size_t        budget   = BENCH_TRIAL_OCTETS;
    xxh3_byte_t * p_data   = NULL;
    bool          b_usable = true;

    if ((2 == argc) && (0 == strcmp(argv[1], "--quick")))
    {
        budget = BENCH_QUICK_OCTETS;
    }
    else if (1 != argc)
    {
        (void)fprintf(stderr, "usage: bench_main [--quick]\n");
        b_usable = false;
    }
    else
    {
        /* Full run. */
    }

    if (b_usable)
    {
        p_data = malloc(size);
    }

    if (NULL != p_data)
    {
        char const * p_backend = xxh3_backend_name(xxh3_backend_active());

        fill_input(p_data, size);
        (void)printf("backend,length,one_shot_mb_s,streamed_mb_s\n");
        status = EXIT_SUCCESS;

        for (size_t index = 0U; index < count; index++)
        {
            size_t const length = g_lengths[index];
            size_t const repetitions =
                (budget > length) ? (budget / length) : 1U;
            xxh3_u64_t results[2U][BENCH_TRIALS] = { { 0 } };

            for (size_t trial = 0U; trial < BENCH_TRIALS; trial++)
            {
                results[0U][trial] =
                    measure(p_data, length, repetitions, BENCH_ONE_SHOT);
                results[1U][trial] =
                    measure(p_data, length, repetitions, BENCH_STREAMED);
            }

            xxh3_u64_t const one_shot = median(results[0U]);
            xxh3_u64_t const streamed = median(results[1U]);

            /* A zero result marks a failed measurement. */
            if ((0U == one_shot) || (0U == streamed))
            {
                status = EXIT_FAILURE;
            }

            /* The casts are lossless: unsigned long long has 64 bits. */
            (void)printf("%s,%zu,%llu,%llu\n",
                         p_backend,
                         length,
                         (unsigned long long)one_shot,
                         (unsigned long long)streamed);
        }
    }
    else if (b_usable)
    {
        (void)fprintf(stderr, "out of memory\n");
    }
    else
    {
        /* The usage error is already reported. */
    }

    free(p_data);

    return status;
}

/**
 * @brief Hash one message in the given mode.
 *
 * @param[in]  p_message Message.
 * @param[in]  length    Message length.
 * @param[in]  mode      Mode.
 * @param[out] p_hash    Receives the 64-bit hash.
 *
 * @return true when every library call succeeded.
 */
static bool hash_message (xxh3_byte_t const * p_message,
                          size_t              length,
                          bench_mode_t        mode,
                          xxh3_u64_t *        p_hash)
{
    xxh3_status_t status = XXH3_STATUS_OK;

    if (BENCH_ONE_SHOT == mode)
    {
        status = xxh3_hash64(p_message, length, p_hash);
    }
    else
    {
        xxh3_stream_t stream;
        size_t        offset = 0U;

        status = xxh3_stream_init(&stream);

        while ((XXH3_STATUS_OK == status) && (offset < length))
        {
            size_t const left   = length - offset;
            size_t const amount = (left < BENCH_CHUNK) ? left : BENCH_CHUNK;

            status = xxh3_stream_update(&stream, &p_message[offset], amount);
            offset += amount;
        }

        if (XXH3_STATUS_OK == status)
        {
            status = xxh3_stream_digest64(&stream, p_hash);
        }
    }

    return (XXH3_STATUS_OK == status);
}

/**
 * @brief Measure the throughput of repeated hashing.
 *
 * @param[in] p_data      Input of #BENCH_MAX_LENGTH + #BENCH_OFFSETS octets.
 * @param[in] length      Message length.
 * @param[in] repetitions Number of messages.
 * @param[in] mode        Mode.
 *
 * @return Megabytes per second of processor time, at least 1; 0 when the
 *         clock or a library call failed.
 */
static xxh3_u64_t measure (xxh3_byte_t const * p_data,
                           size_t              length,
                           size_t              repetitions,
                           bench_mode_t        mode)
{
    xxh3_u64_t    checksum = 0U;
    xxh3_u64_t    rate     = 0U;
    bool          b_ok     = true;
    clock_t const start    = clock();

    for (size_t index = 0U; (index < repetitions) && b_ok; index++)
    {
        xxh3_u64_t hash = 0U;

        b_ok =
            hash_message(&p_data[index % BENCH_OFFSETS], length, mode, &hash);
        checksum += hash;
    }

    clock_t const end = clock();

    g_sink = checksum;

    /* clock() reports an unavailable time as the value (clock_t)-1. */
    if (b_ok && (start != (clock_t)-1) && (end != (clock_t)-1) && (end > start))
    {
        /* clock_t is an integer on the supported platforms; the
         * conversions keep the tick counts exact. */
        xxh3_u64_t const ticks  = (xxh3_u64_t)(end - start);
        xxh3_u64_t const octets = (xxh3_u64_t)length * repetitions;

        /* At most 2^27 octets times 10^6 ticks per second: no overflow. */
        rate = (octets * (xxh3_u64_t)CLOCKS_PER_SEC) / (ticks * BENCH_MEGABYTE);
        rate = (0U == rate) ? 1U : rate;
    }

    return rate;
}

/**
 * @brief Median of #BENCH_TRIALS values.
 *
 * @param[in] p_values Values.
 *
 * @return The median; 0 when any value is 0 (failed measurement).
 */
static xxh3_u64_t median (xxh3_u64_t const * p_values)
{
    xxh3_u64_t sorted[BENCH_TRIALS] = { 0 };
    xxh3_u64_t result               = 0U;
    bool       b_failed             = false;

    for (size_t index = 0U; index < BENCH_TRIALS; index++)
    {
        sorted[index] = p_values[index];
        b_failed      = b_failed || (0U == p_values[index]);
    }

    /* Insertion sort of three values. */
    for (size_t index = 1U; index < BENCH_TRIALS; index++)
    {
        for (size_t slot = index; slot > 0U; slot--)
        {
            if (sorted[slot - 1U] > sorted[slot])
            {
                xxh3_u64_t const value = sorted[slot];

                sorted[slot]      = sorted[slot - 1U];
                sorted[slot - 1U] = value;
            }
        }
    }

    if (!b_failed)
    {
        result = sorted[BENCH_TRIALS / 2U];
    }

    return result;
}

/**
 * @brief Fill a buffer with pseudo-random octets (xorshift64).
 *
 * @param[out] p_data Buffer.
 * @param[in]  size   Buffer size.
 */
static void fill_input (xxh3_byte_t * p_data, size_t size)
{
    xxh3_u64_t state = BENCH_SEED;

    for (size_t index = 0U; index < size; index++)
    {
        state ^= state << 13U;
        state ^= state >> 7U;
        state ^= state << 17U;
        /* Keep the low octet: the conversion is the intended truncation. */
        p_data[index] = (xxh3_byte_t)(state & 0xFFU);
    }
}

/*** end of file ***/

