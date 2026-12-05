/* RV64 V 1.0 backend, vector-length agnostic. Use byte-element loads/stores
 * so input and secret need not satisfy the alignment of a 64-bit element. */
#include "xxh3_backend_internal.h"
#include <riscv_vector.h>
#include <limits.h>

#if !defined(__riscv_vector) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "Requires little-endian RV64 V"
#endif
static_assert(CHAR_BIT == 8);
static_assert(sizeof(xxh3_word64) == 8);

static inline vuint64m1_t load_words(const void *data, size_t lanes)
{
    return __riscv_vreinterpret_v_u8m1_u64m1(__riscv_vle8_v_u8m1(data, lanes * 8));
}

static inline void store_words(void *data, size_t lanes, vuint64m1_t words)
{
    __riscv_vse8_v_u8m1(data, __riscv_vreinterpret_v_u64m1_u8m1(words), lanes * 8);
}

static inline vuint64m1_t accumulate_lanes(vuint64m1_t accumulator,
    const unsigned char *data, const unsigned char *secret, size_t lanes,
    vuint64m1_t swap_indices)
{
    const vuint64m1_t data_words = load_words(data, lanes);
    const vuint64m1_t keyed_words = __riscv_vxor_vv_u64m1(data_words, load_words(secret, lanes), lanes);
    const vuint64m1_t low_halves = __riscv_vand_vx_u64m1(keyed_words, 0xffffffffULL, lanes);
    const vuint64m1_t high_halves = __riscv_vsrl_vx_u64m1(keyed_words, 32, lanes);
    const vuint64m1_t products = __riscv_vmul_vv_u64m1(low_halves, high_halves, lanes);
    const vuint64m1_t swapped = __riscv_vrgather_vv_u64m1(data_words, swap_indices, lanes);
    return __riscv_vadd_vv_u64m1(__riscv_vadd_vv_u64m1(accumulator, swapped, lanes), products, lanes);
}

static inline vuint64m1_t scramble_lanes(vuint64m1_t accumulator,
    const unsigned char *secret, size_t lanes)
{
    const vuint64m1_t mixed = __riscv_vxor_vv_u64m1(
        __riscv_vxor_vv_u64m1(accumulator, __riscv_vsrl_vx_u64m1(accumulator, 47, lanes), lanes),
        load_words(secret, lanes), lanes);
    return __riscv_vmul_vx_u64m1(mixed, 0x9e3779b1u, lanes);
}

static void accumulate(xxh3_word64 accumulator[static 8], size_t *stripe_index,
    const unsigned char *data, size_t stripe_count, const unsigned char *secret,
    size_t secret_length, const unsigned char *last_stripe)
{
    /* Full V guarantees VLEN >=128, a power of two. VLMAX(e64,m1) is
     * therefore even. Ask for <=VLMAX lanes to avoid implementation-selected
     * odd VL in the strip-mining transition interval. */
    const size_t vector_lanes = __riscv_vsetvlmax_e64m1();
    const size_t stripes_per_block = (secret_length - 64) / 8;
    size_t final_position = *stripe_index;
    for (size_t lane = 0; lane < 8;) {
        const size_t lanes = vector_lanes < 8 - lane ? vector_lanes : 8 - lane;
        const size_t offset = lane * 8;
        const vuint64m1_t swap_indices = __riscv_vxor_vx_u64m1(__riscv_vid_v_u64m1(lanes), 1, lanes);
        vuint64m1_t vector_accumulator = load_words(accumulator + lane, lanes);
        size_t position = *stripe_index;
        size_t remaining = stripe_count;
        const unsigned char *stripe = data;
        while (remaining != 0) {
            const size_t until_scramble = stripes_per_block - position;
            const size_t batch = remaining < until_scramble ? remaining : until_scramble;
            const unsigned char *stripe_secret = secret + position * 8 + offset;
            for (size_t index = 0; index < batch; ++index) {
                vector_accumulator = accumulate_lanes(vector_accumulator, stripe + offset,
                    stripe_secret + index * 8, lanes, swap_indices);
                stripe += 64;
            }
            position += batch;
            remaining -= batch;
            if (position == stripes_per_block) {
                vector_accumulator = scramble_lanes(vector_accumulator,
                    secret + (secret_length - 64) + offset, lanes);
                position = 0;
            }
        }
        if (last_stripe != nullptr) {
            vector_accumulator = accumulate_lanes(vector_accumulator, last_stripe + offset,
                secret + (secret_length - 71) + offset, lanes, swap_indices);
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
    const size_t vector_lanes = __riscv_vsetvlmax_e64m1();
    xxh3_word64 seed_lanes[24];
    for (size_t lane = 0; lane < 24; ++lane) seed_lanes[lane] = lane % 2 ? -seed : seed;
    for (size_t lane = 0; lane < 24;) {
        const size_t lanes = vector_lanes < 24 - lane ? vector_lanes : 24 - lane;
        store_words(destination + lane * 8, lanes, __riscv_vadd_vv_u64m1(
            load_words(base_secret + lane * 8, lanes), load_words(seed_lanes + lane, lanes), lanes));
        lane += lanes;
    }
}

const xxh3_backend_operations xxh3_rvv_operations = {
    .kind = XXH3_BACKEND_RVV, .accumulate = accumulate, .derive_secret = derive_secret
};
