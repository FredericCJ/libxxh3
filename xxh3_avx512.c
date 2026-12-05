/* AVX512 XXH3 backend. Compile this translation unit only for its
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
static_assert(sizeof(__m512i) == 64);

static inline __m512i load_vector(const void *source)
{
    __m512i value;
    memcpy(&value, source, sizeof value);
    return value;
}

static inline void store_vector(void *destination, __m512i value)
{
    memcpy(destination, &value, sizeof value);
}

static inline __m512i accumulate_lanes(__m512i accumulator,
    const unsigned char *data, const unsigned char *secret)
{
    const __m512i data_words = load_vector(data);
    const __m512i keyed_words = _mm512_xor_si512(data_words, load_vector(secret));
    const __m512i products = _mm512_mul_epu32(keyed_words, _mm512_srli_epi64(keyed_words, 32));
    /* Swap adjacent 64-bit words inside each 128-bit sublane. */
    const __m512i swapped_words = _mm512_shuffle_epi32(data_words, (_MM_PERM_ENUM)0x4e);
    return _mm512_add_epi64(_mm512_add_epi64(accumulator, swapped_words), products);
}

static inline __m512i scramble_lanes(__m512i accumulator, const unsigned char *secret)
{
    const __m512i prime = _mm512_set1_epi64(0x9e3779b1LL);
    const __m512i mixed = _mm512_xor_si512(_mm512_xor_si512(accumulator,
        _mm512_srli_epi64(accumulator, 47)), load_vector(secret));
    const __m512i low_products = _mm512_mul_epu32(mixed, prime);
    const __m512i high_products = _mm512_mul_epu32(_mm512_srli_epi64(mixed, 32), prime);
    return _mm512_add_epi64(low_products, _mm512_slli_epi64(high_products, 32));
}

/* Keep every accumulator vector live across stripes and secret blocks. */
static void accumulate(
    xxh3_word64 accumulator[static 8], size_t *stripe_index,
    const unsigned char *data, size_t stripe_count,
    const unsigned char *secret, size_t secret_length,
    const unsigned char *last_stripe)
{
    __m512i lanes_0 = load_vector(accumulator + 0);
    const size_t stripes_per_block = (secret_length - 64) / 8;
    size_t position = *stripe_index;
    while (stripe_count != 0) {
        const size_t remaining = stripes_per_block - position;
        const size_t batch = stripe_count < remaining ? stripe_count : remaining;
        const unsigned char *stripe_secret = secret + 8 * position;
        for (size_t index = 0; index < batch; ++index) {
            lanes_0 = accumulate_lanes(lanes_0, data + 0, stripe_secret + 0);
            data += 64;
            stripe_secret += 8;
        }
        position += batch;
        stripe_count -= batch;
        if (position == stripes_per_block) {
            const unsigned char *scramble_secret = secret + (secret_length - 64);
            lanes_0 = scramble_lanes(lanes_0, scramble_secret + 0);
            position = 0;
        }
    }
    if (last_stripe != nullptr) {
        const unsigned char *last_secret = secret + (secret_length - 71);
        lanes_0 = accumulate_lanes(lanes_0, last_stripe + 0, last_secret + 0);
    }
    store_vector(accumulator + 0, lanes_0);
    *stripe_index = position;
}

static void derive_secret(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH],
    const unsigned char base_secret[static XXH3_DEFAULT_SECRET_LENGTH], xxh3_word64 seed)
{
    const xxh3_word64 seed_lanes[8] = {seed, -seed, seed, -seed, seed, -seed, seed, -seed};
    const __m512i seed_vector = load_vector(seed_lanes);
    for (size_t offset = 0; offset < XXH3_DEFAULT_SECRET_LENGTH; offset += 64) {
        store_vector(destination + offset,
            _mm512_add_epi64(load_vector(base_secret + offset), seed_vector));
    }
}

const xxh3_backend_operations xxh3_avx512_operations = {
    .kind = XXH3_BACKEND_AVX512, .accumulate = accumulate, .derive_secret = derive_secret
};
