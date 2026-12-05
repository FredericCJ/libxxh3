/* SSE2 XXH3 backend. Compile this translation unit only for its
 * required ISA. It contains no initialization or feature detection. */
#include "xxh3_backend_internal.h"
#include <immintrin.h>
#include <limits.h>
#include <string.h>

#if !defined(__BYTE_ORDER__) || __BYTE_ORDER__ != __ORDER_LITTLE_ENDIAN__
#error "This SIMD backend requires little-endian object representation"
#endif
static_assert(CHAR_BIT == 8);
static_assert(sizeof(xxh3_word64) == 8);
static_assert(sizeof(__m128i) == 16);

static inline __m128i load_vector(const void *source)
{
    __m128i value;
    memcpy(&value, source, sizeof value);
    return value;
}

static inline void store_vector(void *destination, __m128i value)
{
    memcpy(destination, &value, sizeof value);
}

static inline __m128i accumulate_lanes(__m128i accumulator,
    const unsigned char *data, const unsigned char *secret)
{
    const __m128i data_words = load_vector(data);
    const __m128i keyed_words = _mm_xor_si128(data_words, load_vector(secret));
    const __m128i products = _mm_mul_epu32(keyed_words, _mm_srli_epi64(keyed_words, 32));
    /* Swap adjacent 64-bit words inside each 128-bit sublane. */
    const __m128i swapped_words = _mm_shuffle_epi32(data_words, 0x4e);
    return _mm_add_epi64(_mm_add_epi64(accumulator, swapped_words), products);
}

static inline __m128i scramble_lanes(__m128i accumulator, const unsigned char *secret)
{
    const __m128i prime = _mm_set1_epi64x(0x9e3779b1LL);
    const __m128i mixed = _mm_xor_si128(_mm_xor_si128(accumulator,
        _mm_srli_epi64(accumulator, 47)), load_vector(secret));
    const __m128i low_products = _mm_mul_epu32(mixed, prime);
    const __m128i high_products = _mm_mul_epu32(_mm_srli_epi64(mixed, 32), prime);
    return _mm_add_epi64(low_products, _mm_slli_epi64(high_products, 32));
}

/* Keep every accumulator vector live across stripes and secret blocks. */
static void accumulate(
    xxh3_word64 accumulator[static 8], size_t *stripe_index,
    const unsigned char *data, size_t stripe_count,
    const unsigned char *secret, size_t secret_length,
    const unsigned char *last_stripe)
{
    __m128i lanes_0 = load_vector(accumulator + 0);
    __m128i lanes_1 = load_vector(accumulator + 2);
    __m128i lanes_2 = load_vector(accumulator + 4);
    __m128i lanes_3 = load_vector(accumulator + 6);
    const size_t stripes_per_block = (secret_length - 64) / 8;
    size_t position = *stripe_index;
    while (stripe_count != 0) {
        const size_t remaining = stripes_per_block - position;
        const size_t batch = stripe_count < remaining ? stripe_count : remaining;
        const unsigned char *stripe_secret = secret + 8 * position;
        for (size_t index = 0; index < batch; ++index) {
            lanes_0 = accumulate_lanes(lanes_0, data + 0, stripe_secret + 0);
            lanes_1 = accumulate_lanes(lanes_1, data + 16, stripe_secret + 16);
            lanes_2 = accumulate_lanes(lanes_2, data + 32, stripe_secret + 32);
            lanes_3 = accumulate_lanes(lanes_3, data + 48, stripe_secret + 48);
            data += 64;
            stripe_secret += 8;
        }
        position += batch;
        stripe_count -= batch;
        if (position == stripes_per_block) {
            const unsigned char *scramble_secret = secret + (secret_length - 64);
            lanes_0 = scramble_lanes(lanes_0, scramble_secret + 0);
            lanes_1 = scramble_lanes(lanes_1, scramble_secret + 16);
            lanes_2 = scramble_lanes(lanes_2, scramble_secret + 32);
            lanes_3 = scramble_lanes(lanes_3, scramble_secret + 48);
            position = 0;
        }
    }
    if (last_stripe != nullptr) {
        const unsigned char *last_secret = secret + (secret_length - 71);
        lanes_0 = accumulate_lanes(lanes_0, last_stripe + 0, last_secret + 0);
        lanes_1 = accumulate_lanes(lanes_1, last_stripe + 16, last_secret + 16);
        lanes_2 = accumulate_lanes(lanes_2, last_stripe + 32, last_secret + 32);
        lanes_3 = accumulate_lanes(lanes_3, last_stripe + 48, last_secret + 48);
    }
    store_vector(accumulator + 0, lanes_0);
    store_vector(accumulator + 2, lanes_1);
    store_vector(accumulator + 4, lanes_2);
    store_vector(accumulator + 6, lanes_3);
    *stripe_index = position;
}

static void derive_secret(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH],
    const unsigned char base_secret[static XXH3_DEFAULT_SECRET_LENGTH], xxh3_word64 seed)
{
    const xxh3_word64 seed_lanes[2] = {seed, -seed};
    const __m128i seed_vector = load_vector(seed_lanes);
    for (size_t offset = 0; offset < XXH3_DEFAULT_SECRET_LENGTH; offset += 16) {
        store_vector(destination + offset,
            _mm_add_epi64(load_vector(base_secret + offset), seed_vector));
    }
}

const xxh3_backend_operations xxh3_sse2_operations = {
    .kind = XXH3_BACKEND_SSE2, .accumulate = accumulate, .derive_secret = derive_secret
};
