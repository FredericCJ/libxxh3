/* Scalar ISO C23 implementation of XXH3, following the xxHash format
 * specification v0.2.0 by Yann Collet and Adrien Wu:
 * https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md
 * The algorithm constants and default secret are normative format data.
 * Scalar-only builds require no compiler extensions. Optional SIMD support
 * is isolated in backend translation units and selected at runtime. */
#include "xxh3_c23.h"

#include <assert.h>
#include <limits.h>
#include <string.h>

#include "xxh3_backend_internal.h"

typedef unsigned _BitInt(32) word32;
typedef unsigned _BitInt(8) octet;
typedef xxh3_word64 word64;

static constexpr word64 prime32_1 = 0x9e3779b1;
static constexpr word64 prime32_2 = 0x85ebca77;
static constexpr word64 prime32_3 = 0xc2b2ae3d;
static constexpr word64 prime64_1 = 0x9e3779b185ebca87ULL;
static constexpr word64 prime64_2 = 0xc2b2ae3d27d4eb4fULL;
static constexpr word64 prime64_3 = 0x165667b19e3779f9ULL;
static constexpr word64 prime64_4 = 0x85ebca77c2b2ae63ULL;
static constexpr word64 prime64_5 = 0x27d4eb2f165667c5ULL;
static constexpr word64 mixing_prime1 = 0x165667919e3779f9ULL;
static constexpr word64 mixing_prime2 = 0x9fb21c651e98df25ULL;

static constexpr unsigned char default_secret[XXH3_DEFAULT_SECRET_LENGTH] = {
    0xb8, 0xfe, 0x6c, 0x39, 0x23, 0xa4, 0x4b, 0xbe, 0x7c, 0x01, 0x81, 0x2c, 0xf7, 0x21, 0xad, 0x1c,
    0xde, 0xd4, 0x6d, 0xe9, 0x83, 0x90, 0x97, 0xdb, 0x72, 0x40, 0xa4, 0xa4, 0xb7, 0xb3, 0x67, 0x1f,
    0xcb, 0x79, 0xe6, 0x4e, 0xcc, 0xc0, 0xe5, 0x78, 0x82, 0x5a, 0xd0, 0x7d, 0xcc, 0xff, 0x72, 0x21,
    0xb8, 0x08, 0x46, 0x74, 0xf7, 0x43, 0x24, 0x8e, 0xe0, 0x35, 0x90, 0xe6, 0x81, 0x3a, 0x26, 0x4c,
    0x3c, 0x28, 0x52, 0xbb, 0x91, 0xc3, 0x00, 0xcb, 0x88, 0xd0, 0x65, 0x8b, 0x1b, 0x53, 0x2e, 0xa3,
    0x71, 0x64, 0x48, 0x97, 0xa2, 0x0d, 0xf9, 0x4e, 0x38, 0x19, 0xef, 0x46, 0xa9, 0xde, 0xac, 0xd8,
    0xa8, 0xfa, 0x76, 0x3f, 0xe3, 0x9c, 0x34, 0x3f, 0xf9, 0xdc, 0xbb, 0xc7, 0xc7, 0x0b, 0x4f, 0x1d,
    0x8a, 0x51, 0xe0, 0x4b, 0xcd, 0xb4, 0x59, 0x31, 0xc8, 0x9f, 0x7e, 0xc9, 0xd9, 0x78, 0x73, 0x64,
    0xea, 0xc5, 0xac, 0x83, 0x34, 0xd3, 0xeb, 0xc3, 0xc5, 0x81, 0xa0, 0xff, 0xfa, 0x13, 0x63, 0xeb,
    0x17, 0x0d, 0xdd, 0x51, 0xb7, 0xf0, 0xda, 0x49, 0xd3, 0x16, 0x55, 0x26, 0x29, 0xd4, 0x68, 0x9e,
    0x2b, 0x16, 0xbe, 0x58, 0x7d, 0x47, 0xa1, 0xfc, 0x8f, 0xf8, 0xb8, 0xd1, 0x7a, 0xd0, 0x31, 0xce,
    0x45, 0xcb, 0x3a, 0x8f, 0x95, 0x16, 0x04, 0x28, 0xaf, 0xd7, 0xfb, 0xca, 0xbb, 0x4b, 0x40, 0x7e
};

/* Arithmetic is explicitly modulo 2^32 or 2^64. Bit-precise integers
 * are not subject to the ordinary integer promotions. */
static inline word32 load_le32(const unsigned char *data)
{
    return (word32)(octet)data[0] | ((word32)(octet)data[1] << 8)
         | ((word32)(octet)data[2] << 16) | ((word32)(octet)data[3] << 24);
}

static inline word64 load_le64(const unsigned char *data)
{
    return (word64)load_le32(data) | ((word64)load_le32(data + 4) << 32);
}

static inline void store_le64(unsigned char *destination, word64 value)
{
    for (unsigned index = 0; index < 8; ++index) {
        destination[index] = (unsigned char)(octet)(value >> (8 * index));
    }
}

static inline word32 reverse_bytes32(word32 value)
{
    constexpr word32 byte_mask = 0xff;
    return (value << 24) | ((value & (byte_mask << 8)) << 8)
         | ((value >> 8) & (byte_mask << 8)) | (value >> 24);
}

static inline word64 reverse_bytes64(word64 value)
{
    return ((word64)reverse_bytes32((word32)value) << 32)
         | (word64)reverse_bytes32((word32)(value >> 32));
}

/* Internal callers only use rotation distances strictly between 0 and width. */
static inline word32 rotate_left32(word32 value, unsigned distance)
{
    return (value << distance) | (value >> (32 - distance));
}

static inline word64 rotate_left64(word64 value, unsigned distance)
{
    return (value << distance) | (value >> (64 - distance));
}

/* Exact 64 x 64 -> 128 multiplication. Use the optional standard C23
 * 128-bit type when available, otherwise use base-2^32 arithmetic.
 * The fallback needs only the mandatory 32- and 64-bit widths. */
static inline xxh3_digest128 multiply_full64(word64 left, word64 right)
{
#if BITINT_MAXWIDTH >= 128 && !defined(XXH3_FORCE_LIMB_MULTIPLICATION)
    typedef unsigned _BitInt(128) word128;
    const word128 product = (word128)left * (word128)right;
    return (xxh3_digest128){ (word64)product, (word64)(product >> 64) };
#else
    const word64 left_low = (word64)(word32)left;
    const word64 left_high = left >> 32;
    const word64 right_low = (word64)(word32)right;
    const word64 right_high = right >> 32;
    const word64 low_product = left_low * right_low;
    const word64 cross_product = left_high * right_low + (low_product >> 32);
    const word64 middle = left_low * right_high + (word64)(word32)cross_product;
    return (xxh3_digest128){
        .low = (middle << 32) | (word64)(word32)low_product,
        .high = left_high * right_high + (cross_product >> 32) + (middle >> 32)
    };
#endif
}

static inline word64 multiply_fold64(word64 left, word64 right)
{
    const xxh3_digest128 product = multiply_full64(left, right);
    return product.low ^ product.high;
}

static inline word64 avalanche64_legacy(word64 value)
{
    value = (value ^ (value >> 33)) * prime64_2;
    value = (value ^ (value >> 29)) * prime64_3;
    return value ^ (value >> 32);
}

static inline word64 avalanche3(word64 value)
{
    value = (value ^ (value >> 37)) * mixing_prime1;
    return value ^ (value >> 32);
}

static inline word32 pack_tiny_input(const unsigned char *data, size_t length)
{
    return (word32)(octet)data[length - 1] | ((word32)length << 8)
         | ((word32)(octet)data[0] << 16) | ((word32)(octet)data[length / 2] << 24);
}

static inline word64 modified_short_seed(word64 seed)
{
    return seed ^ ((word64)reverse_bytes32((word32)seed) << 32);
}

static inline word64 secret_xor64(const unsigned char *secret)
{
    return load_le64(secret) ^ load_le64(secret + 8);
}

static inline word64 secret_xor32(const unsigned char *secret)
{
    return (word64)(load_le32(secret) ^ load_le32(secret + 4));
}

/* Short inputs: separate width-specific formulas are required. */
static word64 hash_short64(const unsigned char *data, size_t length,
                           const unsigned char *secret, word64 seed)
{
    if (length == 0) {
        return avalanche64_legacy(seed ^ secret_xor64(secret + 56));
    }
    if (length <= 3) {
        return avalanche64_legacy((word64)pack_tiny_input(data, length)
                                 ^ (secret_xor32(secret) + seed));
    }
    if (length <= 8) {
        const word64 first = (word64)load_le32(data);
        const word64 last = (word64)load_le32(data + (length - 4));
        word64 mixed = (last | (first << 32))
                     ^ (secret_xor64(secret + 8) - modified_short_seed(seed));
        mixed ^= rotate_left64(mixed, 49) ^ rotate_left64(mixed, 24);
        mixed *= mixing_prime2;
        mixed ^= (mixed >> 35) + (word64)length;
        mixed *= mixing_prime2;
        return mixed ^ (mixed >> 28);
    }
    const word64 first = load_le64(data) ^ (secret_xor64(secret + 24) + seed);
    const word64 last = load_le64(data + (length - 8))
                      ^ (secret_xor64(secret + 40) - seed);
    return avalanche3((word64)length + reverse_bytes64(first) + last
                      + multiply_fold64(first, last));
}

static xxh3_digest128 hash_short128(const unsigned char *data, size_t length,
                                    const unsigned char *secret, word64 seed)
{
    if (length == 0) {
        return (xxh3_digest128){
            avalanche64_legacy(seed ^ secret_xor64(secret + 64)),
            avalanche64_legacy(seed ^ secret_xor64(secret + 80))
        };
    }
    if (length <= 3) {
        const word32 packed = pack_tiny_input(data, length);
        const word32 reversed = rotate_left32(reverse_bytes32(packed), 13);
        return (xxh3_digest128){
            avalanche64_legacy((word64)packed ^ (secret_xor32(secret) + seed)),
            avalanche64_legacy((word64)reversed ^ (secret_xor32(secret + 8) - seed))
        };
    }
    if (length <= 8) {
        const word64 packed = (word64)load_le32(data)
                            | ((word64)load_le32(data + (length - 4)) << 32);
        const word64 mixed = packed ^ (secret_xor64(secret + 16) + modified_short_seed(seed));
        xxh3_digest128 product = multiply_full64(mixed, prime64_1 + ((word64)length << 2));
        product.high += product.low << 1;
        product.low ^= product.high >> 3;
        product.low = (product.low ^ (product.low >> 35)) * mixing_prime2;
        product.low ^= product.low >> 28;
        product.high = avalanche3(product.high);
        return product;
    }
    const word64 first = load_le64(data);
    const word64 last = load_le64(data + (length - 8));
    const word64 mixed_first = first ^ last ^ (secret_xor64(secret + 32) - seed);
    const word64 mixed_last = last ^ (secret_xor64(secret + 48) + seed);
    xxh3_digest128 product = multiply_full64(mixed_first, prime64_1);
    product.low += (word64)(length - 1) << 54;
    product.high += mixed_last + (word64)(word32)mixed_last * (prime32_2 - (word64)1);
    product.low ^= reverse_bytes64(product.high);
    xxh3_digest128 final = multiply_full64(product.low, prime64_2);
    final.high += product.high * prime64_2;
    return (xxh3_digest128){ avalanche3(final.low), avalanche3(final.high) };
}

/* Medium inputs: 16-octet mixing primitive and paired variant. */
static inline word64 mix16(const unsigned char *data, const unsigned char *secret,
                           word64 seed)
{
    const word64 first = load_le64(data) ^ (load_le64(secret) + seed);
    const word64 second = load_le64(data + 8) ^ (load_le64(secret + 8) - seed);
    return multiply_fold64(first, second);
}

static inline void mix_pair(xxh3_digest128 *accumulator,
                            const unsigned char *front, const unsigned char *back,
                            const unsigned char *secret, word64 seed)
{
    accumulator->low += mix16(front, secret, seed);
    accumulator->high += mix16(back, secret + 16, seed);
    accumulator->low ^= load_le64(back) + load_le64(back + 8);
    accumulator->high ^= load_le64(front) + load_le64(front + 8);
}

static word64 hash_medium64(const unsigned char *data, size_t length,
                            const unsigned char *secret, word64 seed)
{
    word64 accumulator = (word64)length * prime64_1;
    if (length <= 128) {
        size_t pairs = (length - 1) / 32 + 1;
        while (pairs != 0) {
            const size_t index = --pairs;
            accumulator += mix16(data + 16 * index, secret + 32 * index, seed);
            accumulator += mix16(data + (length - 16 - 16 * index),
                                 secret + (32 * index + 16), seed);
        }
    } else {
        for (size_t offset = 0; offset < 128; offset += 16) {
            accumulator += mix16(data + offset, secret + offset, seed);
        }
        accumulator = avalanche3(accumulator);
        for (size_t offset = 128; offset <= length - 16; offset += 16) {
            accumulator += mix16(data + offset, secret + (offset - 128 + 3), seed);
        }
        accumulator += mix16(data + (length - 16), secret + 119, seed);
    }
    return avalanche3(accumulator);
}

static xxh3_digest128 hash_medium128(const unsigned char *data, size_t length,
                                     const unsigned char *secret, word64 seed)
{
    xxh3_digest128 accumulator = { (word64)length * prime64_1, 0 };
    if (length <= 128) {
        size_t pairs = (length - 1) / 32 + 1;
        while (pairs != 0) {
            const size_t index = --pairs;
            mix_pair(&accumulator, data + 16 * index, data + (length - 16 - 16 * index),
                     secret + 32 * index, seed);
        }
    } else {
        for (size_t offset = 0; offset < 128; offset += 32) {
            mix_pair(&accumulator, data + offset, data + (offset + 16), secret + offset, seed);
        }
        accumulator.low = avalanche3(accumulator.low);
        accumulator.high = avalanche3(accumulator.high);
        for (size_t offset = 128; offset <= length - 32; offset += 32) {
            mix_pair(&accumulator, data + offset, data + (offset + 16),
                     secret + (offset - 128 + 3), seed);
        }
        mix_pair(&accumulator, data + (length - 16), data + (length - 32),
                 secret + 103, -seed);
    }
    const word64 low = accumulator.low + accumulator.high;
    const word64 high = accumulator.low * prime64_1 + accumulator.high * prime64_4
                      + ((word64)length - seed) * prime64_2;
    return (xxh3_digest128){ avalanche3(low), -avalanche3(high) };
}

/* Long inputs: each stripe contains eight little-endian 64-bit lanes. */
static void initialize_accumulators(word64 accumulator[static 8])
{
    accumulator[0] = prime32_3;
    accumulator[1] = prime64_1;
    accumulator[2] = prime64_2;
    accumulator[3] = prime64_3;
    accumulator[4] = prime64_4;
    accumulator[5] = prime32_2;
    accumulator[6] = prime64_5;
    accumulator[7] = prime32_1;
}

static inline void accumulate_stripe(word64 accumulator[restrict static 8],
                                    const unsigned char *data, const unsigned char *secret)
{
    for (size_t lane = 0; lane < 8; ++lane) {
        const word64 data_word = load_le64(data + 8 * lane);
        const word64 keyed_word = data_word ^ load_le64(secret + 8 * lane);
        accumulator[lane ^ 1u] += data_word;
        accumulator[lane] += (word64)(word32)keyed_word * (keyed_word >> 32);
    }
}

static inline void scramble_accumulators(word64 accumulator[restrict static 8],
                                         const unsigned char *secret)
{
    for (size_t lane = 0; lane < 8; ++lane) {
        const word64 value = accumulator[lane];
        accumulator[lane] = (value ^ (value >> 47) ^ load_le64(secret + 8 * lane)) * prime32_1;
    }
}

/* Track stripe index, not block byte size: secret_length * 8 need not fit size_t. */
static inline void consume_regular_stripe(word64 accumulator[static 8],
                                           size_t *stripe_index,
                                           const unsigned char *data,
                                           const unsigned char *secret, size_t secret_length)
{
    accumulate_stripe(accumulator, data, secret + 8 * *stripe_index);
    ++*stripe_index;
    if (*stripe_index == (secret_length - 64) / 8) {
        scramble_accumulators(accumulator, secret + (secret_length - 64));
        *stripe_index = 0;
    }
}

/* Common scalar/SIMD boundary. A null data pointer is valid for zero
 * regular stripes. The optional overlapping last stripe is independent. */
static void consume_stripes(word64 accumulator[static 8], size_t *stripe_index,
    const unsigned char *data, size_t stripe_count, const unsigned char *secret,
    size_t secret_length, const unsigned char *last_stripe)
{
    const xxh3_backend_operations *const backend = xxh3_select_backend();
    if (backend != nullptr) {
        backend->accumulate(accumulator, stripe_index, data, stripe_count,
                            secret, secret_length, last_stripe);
        return;
    }
    for (size_t index = 0; index < stripe_count; ++index) {
        consume_regular_stripe(accumulator, stripe_index, data + 64 * index,
                               secret, secret_length);
    }
    if (last_stripe != nullptr) {
        accumulate_stripe(accumulator, last_stripe, secret + (secret_length - 71));
    }
}

static void accumulate_long(word64 accumulator[static 8], const unsigned char *data,
                            size_t length, const unsigned char *secret, size_t secret_length)
{
    initialize_accumulators(accumulator);
    size_t stripe_index = 0;
    consume_stripes(accumulator, &stripe_index, data, (length - 1) / 64,
                    secret, secret_length, data + (length - 64));
}

static word64 merge_accumulators(const word64 accumulator[static 8],
                                 const unsigned char *secret, word64 initial)
{
    word64 result = initial;
    for (size_t lane = 0; lane < 8; lane += 2) {
        result += multiply_fold64(accumulator[lane] ^ load_le64(secret + 8 * lane),
            accumulator[lane + 1] ^ load_le64(secret + 8 * (lane + 1)));
    }
    return avalanche3(result);
}

static inline word64 finalize_long64(const word64 accumulator[static 8],
                                     const unsigned char *secret, word64 length)
{
    return merge_accumulators(accumulator, secret + 11, length * prime64_1);
}

static inline xxh3_digest128 finalize_long128(const word64 accumulator[static 8],
    const unsigned char *secret, size_t secret_length, word64 length)
{
    return (xxh3_digest128){
        finalize_long64(accumulator, secret, length),
        merge_accumulators(accumulator, secret + (secret_length - 75), ~(length * prime64_2))
    };
}

void xxh3_derive_secret(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH], word64 seed)
{
    const xxh3_backend_operations *const backend = xxh3_select_backend();
    if (backend != nullptr) {
        backend->derive_secret(destination, default_secret, seed);
        return;
    }
    for (size_t offset = 0; offset < XXH3_DEFAULT_SECRET_LENGTH; offset += 16) {
        store_le64(destination + offset, load_le64(default_secret + offset) + seed);
        store_le64(destination + (offset + 8), load_le64(default_secret + (offset + 8)) - seed);
    }
}

static word64 hash64_core(const unsigned char *data, size_t length,
                          const unsigned char *secret, size_t secret_length, word64 seed)
{
    if (length <= 16) return hash_short64(data, length, secret, seed);
    if (length <= XXH3_SHORT_LIMIT) return hash_medium64(data, length, secret, seed);
    word64 accumulator[8];
    accumulate_long(accumulator, data, length, secret, secret_length);
    return finalize_long64(accumulator, secret, (word64)length);
}

static xxh3_digest128 hash128_core(const unsigned char *data, size_t length,
                                  const unsigned char *secret, size_t secret_length, word64 seed)
{
    if (length <= 16) return hash_short128(data, length, secret, seed);
    if (length <= XXH3_SHORT_LIMIT) return hash_medium128(data, length, secret, seed);
    word64 accumulator[8];
    accumulate_long(accumulator, data, length, secret, secret_length);
    return finalize_long128(accumulator, secret, secret_length, (word64)length);
}

/* Public one-shot entry points. */
word64 xxh3_hash64(const void *data, size_t length)
{
    assert(data != nullptr || length == 0);
    return hash64_core(data, length, default_secret, sizeof default_secret, 0);
}

xxh3_digest128 xxh3_hash128(const void *data, size_t length)
{
    assert(data != nullptr || length == 0);
    return hash128_core(data, length, default_secret, sizeof default_secret, 0);
}

word64 xxh3_hash64_seeded(const void *data, size_t length, word64 seed)
{
    assert(data != nullptr || length == 0);
    if (length <= XXH3_SHORT_LIMIT || seed == 0)
        return hash64_core(data, length, default_secret, sizeof default_secret, seed);
    unsigned char secret[XXH3_DEFAULT_SECRET_LENGTH];
    xxh3_derive_secret(secret, seed);
    return hash64_core(data, length, secret, sizeof secret, 0);
}

xxh3_digest128 xxh3_hash128_seeded(const void *data, size_t length, word64 seed)
{
    assert(data != nullptr || length == 0);
    if (length <= XXH3_SHORT_LIMIT || seed == 0)
        return hash128_core(data, length, default_secret, sizeof default_secret, seed);
    unsigned char secret[XXH3_DEFAULT_SECRET_LENGTH];
    xxh3_derive_secret(secret, seed);
    return hash128_core(data, length, secret, sizeof secret, 0);
}

word64 xxh3_hash64_secret(const void *data, size_t length, const void *secret, size_t secret_length)
{
    assert(data != nullptr || length == 0);
    assert(secret != nullptr && secret_length >= XXH3_MIN_SECRET_LENGTH);
    return hash64_core(data, length, secret, secret_length, 0);
}

xxh3_digest128 xxh3_hash128_secret(const void *data, size_t length, const void *secret, size_t secret_length)
{
    assert(data != nullptr || length == 0);
    assert(secret != nullptr && secret_length >= XXH3_MIN_SECRET_LENGTH);
    return hash128_core(data, length, secret, secret_length, 0);
}

word64 xxh3_hash64_secret_seeded(const void *data, size_t length, const void *secret,
                                 size_t secret_length, word64 seed)
{
    assert(secret != nullptr && secret_length >= XXH3_MIN_SECRET_LENGTH);
    if (length <= XXH3_SHORT_LIMIT) return xxh3_hash64_seeded(data, length, seed);
    return xxh3_hash64_secret(data, length, secret, secret_length);
}

xxh3_digest128 xxh3_hash128_secret_seeded(const void *data, size_t length, const void *secret,
                                         size_t secret_length, word64 seed)
{
    assert(secret != nullptr && secret_length >= XXH3_MIN_SECRET_LENGTH);
    if (length <= XXH3_SHORT_LIMIT) return xxh3_hash128_seeded(data, length, seed);
    return xxh3_hash128_secret(data, length, secret, secret_length);
}

void xxh3_canonical64(unsigned char destination[static 8], word64 digest)
{
    for (unsigned index = 0; index < 8; ++index) {
        destination[index] = (unsigned char)(octet)(digest >> (56 - 8 * index));
    }
}

void xxh3_canonical128(unsigned char destination[static 16], xxh3_digest128 digest)
{
    xxh3_canonical64(destination, digest.high);
    xxh3_canonical64(destination + 8, digest.low);
}

/* Streaming mode shares the same primitives. It buffers short input until
 * the algorithm switches at octet 241, then holds at most one pending stripe
 * plus its predecessor, allowing the final overlapping stripe to be formed. */
void xxh3_stream_init_seeded(xxh3_stream *state, word64 seed)
{
    assert(state != nullptr);
    *state = (xxh3_stream){ .seed = seed, .secret_length = XXH3_DEFAULT_SECRET_LENGTH };
    initialize_accumulators(state->accumulators);
    if (seed != 0) xxh3_derive_secret(state->derived_secret, seed);
}

void xxh3_stream_init(xxh3_stream *state)
{
    xxh3_stream_init_seeded(state, 0);
}

void xxh3_stream_init_secret_seeded(xxh3_stream *state, const void *secret,
                                    size_t secret_length, word64 seed)
{
    assert(state != nullptr);
    assert(secret != nullptr && secret_length >= XXH3_MIN_SECRET_LENGTH);
    *state = (xxh3_stream){ .seed = seed, .borrowed_secret = secret, .secret_length = secret_length };
    initialize_accumulators(state->accumulators);
}

void xxh3_stream_init_secret(xxh3_stream *state, const void *secret, size_t secret_length)
{
    xxh3_stream_init_secret_seeded(state, secret, secret_length, 0);
    state->custom_short_secret = true;
}

static const unsigned char *stream_long_secret(const xxh3_stream *state)
{
    if (state->borrowed_secret != nullptr) return state->borrowed_secret;
    if (state->seed != 0) return state->derived_secret;
    return default_secret;
}

static const unsigned char *stream_short_secret(const xxh3_stream *state)
{
    return state->custom_short_secret ? state->borrowed_secret : default_secret;
}

/* The caller guarantees a positive count. Only the last regular stripe
 * needs to be retained for construction of the overlapping final stripe. */
static void stream_consume(xxh3_stream *state, const unsigned char *data,
                           size_t stripe_count, const unsigned char *secret)
{
    consume_stripes(state->accumulators, &state->stripe_index, data, stripe_count,
                    secret, state->secret_length, nullptr);
    memcpy(state->previous_stripe, data + (stripe_count - 1) * XXH3_STRIPE_LENGTH,
           XXH3_STRIPE_LENGTH);
}

static void stream_append_long(xxh3_stream *state, const unsigned char *data, size_t length)
{
    if (length == 0) return;
    const unsigned char *secret = stream_long_secret(state);
    if (state->pending_length != 0) {
        const size_t free_space = XXH3_STRIPE_LENGTH - state->pending_length;
        const size_t copied = length < free_space ? length : free_space;
        if (copied != 0) {
            memcpy(state->pending_stripe + state->pending_length, data, copied);
        }
        state->pending_length += copied;
        if (length == copied) return;
        data += copied;
        length -= copied;
        stream_consume(state, state->pending_stripe, 1, secret);
        state->pending_length = 0;
    }
    /* Keep at least one octet pending, even if a stripe ends at this update. */
    if (length > XXH3_STRIPE_LENGTH) {
        const size_t stripe_count = (length - 1) / XXH3_STRIPE_LENGTH;
        const size_t consumed_length = stripe_count * XXH3_STRIPE_LENGTH;
        stream_consume(state, data, stripe_count, secret);
        data += consumed_length;
        length -= consumed_length;
    }
    memcpy(state->pending_stripe, data, length);
    state->pending_length = length;
}

void xxh3_stream_update(xxh3_stream *state, const void *data, size_t length)
{
    assert(state != nullptr);
    assert(data != nullptr || length == 0);
    if (length == 0) return;
    state->total_length += (word64)length;
    if (!state->long_mode) {
        if (length <= XXH3_SHORT_LIMIT - state->short_length) {
            memcpy(state->short_data + state->short_length, data, length);
            state->short_length += length;
            return;
        }
        state->long_mode = true;
        stream_append_long(state, state->short_data, state->short_length);
    }
    stream_append_long(state, data, length);
}

static void stream_final_accumulators(const xxh3_stream *state, word64 accumulator[static 8])
{
    memcpy(accumulator, state->accumulators, sizeof state->accumulators);
    const unsigned char *secret = stream_long_secret(state);
    unsigned char last_stripe[XXH3_STRIPE_LENGTH];
    const size_t prefix_length = XXH3_STRIPE_LENGTH - state->pending_length;
    if (prefix_length != 0) {
        memcpy(last_stripe, state->previous_stripe + state->pending_length, prefix_length);
    }
    memcpy(last_stripe + prefix_length, state->pending_stripe, state->pending_length);
    size_t stripe_index = state->stripe_index;
    consume_stripes(accumulator, &stripe_index, nullptr, 0, secret,
                    state->secret_length, last_stripe);
}

word64 xxh3_stream_digest64(const xxh3_stream *state)
{
    assert(state != nullptr);
    if (!state->long_mode) {
        return hash64_core(state->short_data, state->short_length,
                           stream_short_secret(state), state->secret_length, state->seed);
    }
    word64 accumulator[8];
    stream_final_accumulators(state, accumulator);
    return finalize_long64(accumulator, stream_long_secret(state), state->total_length);
}

xxh3_digest128 xxh3_stream_digest128(const xxh3_stream *state)
{
    assert(state != nullptr);
    if (!state->long_mode) {
        return hash128_core(state->short_data, state->short_length,
                            stream_short_secret(state), state->secret_length, state->seed);
    }
    word64 accumulator[8];
    stream_final_accumulators(state, accumulator);
    return finalize_long128(accumulator, stream_long_secret(state), state->secret_length, state->total_length);
}
