/* AArch64 SVE2, vector-length agnostic. Byte loads avoid alignment and
 * effective-type assumptions. Each chunk contains complete adjacent pairs. */
#include "xxh3_backend_internal.h"
#include <arm_sve.h>
#include <limits.h>

#if !defined(__ARM_FEATURE_SVE2) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "Requires little-endian AArch64 SVE2"
#endif
static_assert(CHAR_BIT == 8);
static_assert(sizeof(xxh3_word64) == 8);

static inline svuint64_t load_words(const void *data, size_t lanes)
{
    return svreinterpret_u64_u8(svld1_u8(svwhilelt_b8_u64(0, 8 * lanes), data));
}

static inline void store_words(void *data, size_t lanes, svuint64_t words)
{
    svst1_u8(svwhilelt_b8_u64(0, 8 * lanes), data, svreinterpret_u8_u64(words));
}

static inline svuint64_t accumulate_lanes(svuint64_t accumulator,
    const unsigned char *data, const unsigned char *secret, size_t lanes,
    svbool_t active, svuint64_t swap_indices)
{
    const svuint64_t data_words = load_words(data, lanes);
    const svuint64_t keyed_words = sveor_u64_x(active, data_words, load_words(secret, lanes));
    const svuint64_t high_halves = svlsr_n_u64_x(active, keyed_words, 32);
    /* SVE2 widening multiply: even 32-bit lanes become 64-bit products. */
    const svuint64_t products = svmullb_u64(svreinterpret_u32_u64(keyed_words),
                                             svreinterpret_u32_u64(high_halves));
    return svadd_u64_x(active, svadd_u64_x(active, accumulator,
        svtbl_u64(data_words, swap_indices)), products);
}

static inline svuint64_t scramble_lanes(svuint64_t accumulator,
    const unsigned char *secret, size_t lanes, svbool_t active)
{
    const svuint64_t mixed = sveor_u64_x(active,
        sveor_u64_x(active, accumulator, svlsr_n_u64_x(active, accumulator, 47)),
        load_words(secret, lanes));
    return svmul_n_u64_x(active, mixed, 0x9e3779b1u);
}

static void accumulate(xxh3_word64 accumulator[static 8], size_t *stripe_index,
    const unsigned char *data, size_t stripe_count, const unsigned char *secret,
    size_t secret_length, const unsigned char *last_stripe)
{
    const size_t vector_lanes = svcntd(); /* SVE VL is a multiple of 128 bits. */
    const size_t stripes_per_block = (secret_length - 64) / 8;
    size_t final_position = *stripe_index;
    /* Adjacent pairs are independent. Process one vector-sized group across
     * the entire batch, then the next group. This keeps the group in a Z register
     * even on 128-bit, 384-bit, or other non-512-bit implementations. */
    for (size_t lane = 0; lane < 8;) {
        const size_t lanes = vector_lanes < 8 - lane ? vector_lanes : 8 - lane;
        const size_t offset = lane * 8;
        const svbool_t active = svwhilelt_b64_u64(0, lanes);
        const svuint64_t swap_indices = sveor_n_u64_x(active, svindex_u64(0, 1), 1);
        svuint64_t vector_accumulator = load_words(accumulator + lane, lanes);
        size_t position = *stripe_index;
        size_t remaining = stripe_count;
        const unsigned char *stripe = data;
        while (remaining != 0) {
            const size_t until_scramble = stripes_per_block - position;
            const size_t batch = remaining < until_scramble ? remaining : until_scramble;
            const unsigned char *stripe_secret = secret + position * 8 + offset;
            for (size_t index = 0; index < batch; ++index) {
                vector_accumulator = accumulate_lanes(vector_accumulator, stripe + offset,
                    stripe_secret + index * 8, lanes, active, swap_indices);
                stripe += 64;
            }
            position += batch;
            remaining -= batch;
            if (position == stripes_per_block) {
                vector_accumulator = scramble_lanes(vector_accumulator,
                    secret + (secret_length - 64) + offset, lanes, active);
                position = 0;
            }
        }
        if (last_stripe != nullptr) {
            vector_accumulator = accumulate_lanes(vector_accumulator, last_stripe + offset,
                secret + (secret_length - 71) + offset, lanes, active, swap_indices);
        }
        store_words(accumulator + lane, lanes, vector_accumulator);
        final_position = position;
        lane += lanes;
    }
    *stripe_index = final_position;
}

static void derive_secret(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH],
    const unsigned char base_secret[static XXH3_DEFAULT_SECRET_LENGTH], xxh3_word64 seed)
{
    /* At most 24 lanes. Every chunk starts on an even lane. */
    const size_t vector_lanes = svcntd();
    xxh3_word64 seed_lanes[24];
    for (size_t lane = 0; lane < 24; ++lane) seed_lanes[lane] = lane % 2 ? -seed : seed;
    for (size_t lane = 0; lane < 24;) {
        const size_t lanes = vector_lanes < 24 - lane ? vector_lanes : 24 - lane;
        const svbool_t active = svwhilelt_b64_u64(0, lanes);
        store_words(destination + lane * 8, lanes, svadd_u64_x(active,
            load_words(base_secret + lane * 8, lanes), load_words(seed_lanes + lane, lanes)));
        lane += lanes;
    }
}

const xxh3_backend_operations xxh3_sve2_operations = {
    .kind = XXH3_BACKEND_SVE2, .accumulate = accumulate, .derive_secret = derive_secret
};
