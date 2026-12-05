/* Optional differential test only: requires the official xxHash library.
 * Neither the implementation nor the standalone tests depend on it. */
#define XXH_STATIC_LINKING_ONLY
#include <xxhash.h>
#include "libxxh3/xxh3.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static xxh3_word64 random_state = 0xcad54a26bfba39e5ULL;
static size_t comparisons;
static size_t checkpoints;

static xxh3_word64 next_random(void)
{
    random_state ^= random_state << 13;
    random_state ^= random_state >> 7;
    random_state ^= random_state << 17;
    return random_state;
}

static void check_digest(xxh3_word64 hash64, xxh3_digest128 hash128,
                         XXH64_hash_t ref64, XXH128_hash_t ref128,
                         size_t length, unsigned mode)
{
    unsigned char canonical64[8], canonical128[16];
    XXH64_canonical_t reference64;
    XXH128_canonical_t reference128;
    xxh3_canonical64(canonical64, hash64);
    xxh3_canonical128(canonical128, hash128);
    XXH64_canonicalFromHash(&reference64, ref64);
    XXH128_canonicalFromHash(&reference128, ref128);
    if (hash64 != (xxh3_word64)ref64 || hash128.low != (xxh3_word64)ref128.low64 ||
        hash128.high != (xxh3_word64)ref128.high64 ||
        memcmp(canonical64, reference64.digest, sizeof canonical64) != 0 ||
        memcmp(canonical128, reference128.digest, sizeof canonical128) != 0) {
        fprintf(stderr, "FAIL: length %zu, mode %u\n", length, mode);
        exit(EXIT_FAILURE);
    }
}

static void compare(const unsigned char *data, size_t length,
                    const unsigned char *secret, size_t secret_length,
                    xxh3_word64 seed, bool stream)
{
    for (unsigned mode = 0; mode < 4; ++mode) {
        xxh3_word64 h64;
        xxh3_digest128 h128;
        XXH64_hash_t r64;
        XXH128_hash_t r128;
        xxh3_stream state;
        XXH3_state_t *s64 = nullptr, *s128 = nullptr;
        if (stream) {
            s64 = XXH3_createState();
            s128 = XXH3_createState();
            if (s64 == nullptr || s128 == nullptr) exit(EXIT_FAILURE);
        }
        XXH_errorcode e64 = XXH_OK, e128 = XXH_OK;
        switch (mode) {
        case 0:
            h64 = xxh3_hash64(data, length);
            h128 = xxh3_hash128(data, length);
            r64 = XXH3_64bits(data, length);
            r128 = XXH3_128bits(data, length);
            if (stream) { xxh3_stream_init(&state); e64 = XXH3_64bits_reset(s64); e128 = XXH3_128bits_reset(s128); }
            break;
        case 1:
            h64 = xxh3_hash64_seeded(data, length, seed);
            h128 = xxh3_hash128_seeded(data, length, seed);
            r64 = XXH3_64bits_withSeed(data, length, (XXH64_hash_t)seed);
            r128 = XXH3_128bits_withSeed(data, length, (XXH64_hash_t)seed);
            if (stream) { xxh3_stream_init_seeded(&state, seed); e64 = XXH3_64bits_reset_withSeed(s64, (XXH64_hash_t)seed); e128 = XXH3_128bits_reset_withSeed(s128, (XXH64_hash_t)seed); }
            break;
        case 2:
            h64 = xxh3_hash64_secret(data, length, secret, secret_length);
            h128 = xxh3_hash128_secret(data, length, secret, secret_length);
            r64 = XXH3_64bits_withSecret(data, length, secret, secret_length);
            r128 = XXH3_128bits_withSecret(data, length, secret, secret_length);
            if (stream) { xxh3_stream_init_secret(&state, secret, secret_length); e64 = XXH3_64bits_reset_withSecret(s64, secret, secret_length); e128 = XXH3_128bits_reset_withSecret(s128, secret, secret_length); }
            break;
        default:
            h64 = xxh3_hash64_secret_seeded(data, length, secret, secret_length, seed);
            h128 = xxh3_hash128_secret_seeded(data, length, secret, secret_length, seed);
            r64 = XXH3_64bits_withSecretandSeed(data, length, secret, secret_length, (XXH64_hash_t)seed);
            r128 = XXH3_128bits_withSecretandSeed(data, length, secret, secret_length, (XXH64_hash_t)seed);
            if (stream) { xxh3_stream_init_secret_seeded(&state, secret, secret_length, seed); e64 = XXH3_64bits_reset_withSecretandSeed(s64, secret, secret_length, (XXH64_hash_t)seed); e128 = XXH3_128bits_reset_withSecretandSeed(s128, secret, secret_length, (XXH64_hash_t)seed); }
            break;
        }
        check_digest(h64, h128, r64, r128, length, mode);
        ++comparisons;
        if (!stream) continue;
        if (e64 != XXH_OK || e128 != XXH_OK) exit(EXIT_FAILURE);
        size_t offset = 0;
        while (offset < length) {
            const size_t remaining = length - offset;
            const size_t chunk = 1 + (size_t)(next_random() % 4096u);
            const size_t amount = remaining < chunk ? remaining : chunk;
            xxh3_stream_update(&state, data + offset, amount);
            if (XXH3_64bits_update(s64, data + offset, amount) != XXH_OK ||
                XXH3_128bits_update(s128, data + offset, amount) != XXH_OK) exit(EXIT_FAILURE);
            offset += amount;
            /* Some upstream combined-stream releases treat seed=0 as custom
             * secret for short inputs. Compare nonzero combined streaming
             * seeds only (the one-shot zero seed is tested separately). */
            check_digest(xxh3_stream_digest64(&state), xxh3_stream_digest128(&state),
                XXH3_64bits_digest(s64), XXH3_128bits_digest(s128), offset, mode);
            ++checkpoints;
        }
        check_digest(xxh3_stream_digest64(&state), xxh3_stream_digest128(&state), r64, r128, length, mode);
        ++checkpoints;
        XXH3_freeState(s64);
        XXH3_freeState(s128);
    }
}

int main(int argc, char **argv)
{
    if (argc == 2) {
        if (strcmp(xxh3_backend_name(xxh3_backend_active()), argv[1]) != 0) {
            if (xxh3_backend_active() == XXH3_BACKEND_SCALAR && strcmp(argv[1], "scalar") != 0) return 77;
            return EXIT_FAILURE;
        }
    } else if (argc != 1) return EXIT_FAILURE;
    constexpr size_t max_length = 1048576;
    constexpr size_t secret_sizes[] = {136,137,143,144,191,192,193,257,1024};
    unsigned char *data = malloc(max_length + 32);
    unsigned char secret[1056];
    if (data == nullptr) return EXIT_FAILURE;
    for (size_t index = 0; index < max_length + 32; ++index) data[index] = (unsigned char)(next_random() & 0xffu);
    for (size_t index = 0; index < sizeof secret; ++index) secret[index] = (unsigned char)(next_random() & 0xffu);
    for (size_t length = 0; length <= 4096; ++length) {
        const size_t secret_length = secret_sizes[length % (sizeof secret_sizes / sizeof secret_sizes[0])];
        const xxh3_word64 seed = length % 3 == 0 ? 0 : length % 3 == 1 ? ~(xxh3_word64)0 : next_random();
        compare(data + (length & 31u), length, secret + ((length * 3) & 31u), secret_length, seed, false);
        if (length % 7 == 0) compare(data + (length & 31u), length, secret + 1, secret_length, next_random() | 1u, true);
    }
    for (size_t index = 0; index < 256; ++index) {
        const size_t length = (size_t)(next_random() % max_length) + 1;
        const size_t secret_length = secret_sizes[index % (sizeof secret_sizes / sizeof secret_sizes[0])];
        compare(data + (index & 31u), length, secret + (index & 31u), secret_length, next_random() | 1u, index % 8 == 0);
    }
    /* Data and secret may alias, even at unaligned addresses. */
    for (size_t index = 0; index < 32; ++index) compare(data + index, 4096, data + index + 3, 193, next_random() | 1u, true);
    unsigned char derived[192], ref[192];
    for (unsigned index = 0; index < 1024; ++index) {
        const xxh3_word64 seed = index == 0 ? 0 : index == 1 ? ~(xxh3_word64)0 : next_random();
        xxh3_derive_secret(derived, seed);
        XXH3_generateSecret_fromSeed(ref, (XXH64_hash_t)seed);
        if (memcmp(derived, ref, sizeof derived) != 0) return EXIT_FAILURE;
    }
    free(data);
    printf("PASS: xxHash %u; %s; %zu one-shot pairs, %zu streaming checkpoints, 1024 derived secrets\n",
        XXH_versionNumber(), xxh3_backend_name(xxh3_backend_active()), comparisons, checkpoints);
    return EXIT_SUCCESS;
}
