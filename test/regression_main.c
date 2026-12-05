/* Standard-library-only conformance regression test. No xxHash dependency. */
#include "libxxh3/xxh3.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef enum {
    DEFAULT_MODE, SEEDED_MODE, CUSTOM_MODE, COMBINED_MODE
} test_mode;

typedef struct {
    size_t length;
    size_t data_offset;
    test_mode mode;
    size_t secret_length;
    xxh3_word64 seed;
    xxh3_word64 expected64;
    xxh3_word64 expected128_low;
    xxh3_word64 expected128_high;
} test_vector;

static const test_vector vectors[] = {
#include "golden_vectors.inc"
};

static xxh3_word64 comparisons;

static void fail(size_t vector_index, const char *phase)
{
    fprintf(stderr, "FAIL: vector %zu, length %zu, mode %d, %s\n",
            vector_index, vectors[vector_index].length,
            (int)vectors[vector_index].mode, phase);
    exit(EXIT_FAILURE);
}

static bool matches128(xxh3_digest128 left, xxh3_digest128 right)
{
    return left.low == right.low && left.high == right.high;
}

static xxh3_digest128 expected128(const test_vector *vector)
{
    return (xxh3_digest128){ vector->expected128_low, vector->expected128_high };
}

static void one_shot(const test_vector *vector, const unsigned char *data,
                     const unsigned char *secret, xxh3_word64 *digest64,
                     xxh3_digest128 *digest128)
{
    switch (vector->mode) {
    case DEFAULT_MODE:
        *digest64 = xxh3_hash64(data, vector->length);
        *digest128 = xxh3_hash128(data, vector->length);
        break;
    case SEEDED_MODE:
        *digest64 = xxh3_hash64_seeded(data, vector->length, vector->seed);
        *digest128 = xxh3_hash128_seeded(data, vector->length, vector->seed);
        break;
    case CUSTOM_MODE:
        *digest64 = xxh3_hash64_secret(data, vector->length, secret, vector->secret_length);
        *digest128 = xxh3_hash128_secret(data, vector->length, secret, vector->secret_length);
        break;
    case COMBINED_MODE:
        *digest64 = xxh3_hash64_secret_seeded(data, vector->length, secret,
                                             vector->secret_length, vector->seed);
        *digest128 = xxh3_hash128_secret_seeded(data, vector->length, secret,
                                               vector->secret_length, vector->seed);
        break;
    }
}

static void initialize_stream(xxh3_stream *state, const test_vector *vector,
                              const unsigned char *secret)
{
    switch (vector->mode) {
    case DEFAULT_MODE: xxh3_stream_init(state); break;
    case SEEDED_MODE: xxh3_stream_init_seeded(state, vector->seed); break;
    case CUSTOM_MODE: xxh3_stream_init_secret(state, secret, vector->secret_length); break;
    case COMBINED_MODE:
        xxh3_stream_init_secret_seeded(state, secret, vector->secret_length, vector->seed);
        break;
    }
}

static void verify_stream(size_t vector_index, const xxh3_stream *state)
{
    const test_vector *vector = &vectors[vector_index];
    if (xxh3_stream_digest64(state) != vector->expected64 ||
        !matches128(xxh3_stream_digest128(state), expected128(vector))) {
        fail(vector_index, "stream digest");
    }
    ++comparisons;
}

int main(int argc, char *argv[])
{
    const xxh3_backend active = xxh3_backend_active();
    if (argc == 2) {
        bool recognized = false;
        for (int index = XXH3_BACKEND_SCALAR; index <= XXH3_BACKEND_RVV; ++index) {
            const xxh3_backend expected_backend = (xxh3_backend)index;
            if (strcmp(argv[1], xxh3_backend_name(expected_backend)) != 0) continue;
            recognized = true;
            if (!xxh3_backend_available(expected_backend)) {
                printf("SKIP: %s unavailable on this host\n", argv[1]);
                return 77;
            }
            if (active != expected_backend) {
                fprintf(stderr, "FAIL: expected %s, got %s\n", argv[1], xxh3_backend_name(active));
                return EXIT_FAILURE;
            }
        }
        if (!recognized) return EXIT_FAILURE;
    } else if (argc == 1) {
        /* Independently verify the production dispatch priority. */
        const xxh3_backend priority[] = {XXH3_BACKEND_AVX512, XXH3_BACKEND_AVX2,
            XXH3_BACKEND_SSE2, XXH3_BACKEND_SVE2, XXH3_BACKEND_NEON,
            XXH3_BACKEND_RVV, XXH3_BACKEND_SCALAR};
        for (size_t index = 0; index < sizeof priority / sizeof priority[0]; ++index) {
            if (xxh3_backend_available(priority[index])) {
                if (active != priority[index]) return EXIT_FAILURE;
                break;
            }
        }
    } else return EXIT_FAILURE;
    if (!xxh3_backend_available(active)) return EXIT_FAILURE;
    printf("Backend: %s\n", xxh3_backend_name(active));
    static unsigned char input[4104];
    static unsigned char secret[265];
    typedef unsigned _BitInt(8) test_octet;
    for (size_t index = 0; index < sizeof input; ++index) {
        input[index] = (unsigned char)(test_octet)(index * 131u + (index / 8u) * 17u + 0x5au);
    }
    for (size_t index = 0; index < sizeof secret; ++index) {
        secret[index] = (unsigned char)(test_octet)(index * 193u + (index / 4u) * 29u + 0x37u);
    }
    constexpr size_t chunk_sizes[] = {1, 3, 63, 64, 65, 239, 240, 241, 1024, 4096};
    for (size_t index = 0; index < sizeof vectors / sizeof vectors[0]; ++index) {
        const test_vector *vector = &vectors[index];
        const unsigned char *data = input + vector->data_offset;
        const unsigned char *key = secret + 3;
        xxh3_word64 digest64 = 0;
        xxh3_digest128 digest128 = {0, 0};
        one_shot(vector, vector->length == 0 ? nullptr : data, key, &digest64, &digest128);
        if (digest64 != vector->expected64 || !matches128(digest128, expected128(vector))) {
            fail(index, "one-shot digest");
        }
        ++comparisons;
        /* Exact allocation extents make sanitizer runs sensitive to overreads. */
        unsigned char *exact_data = vector->length == 0 ? nullptr : malloc(vector->length);
        unsigned char *exact_key = vector->secret_length == 0 ? nullptr : malloc(vector->secret_length);
        if ((vector->length != 0 && exact_data == nullptr) ||
            (vector->secret_length != 0 && exact_key == nullptr)) return EXIT_FAILURE;
        if (exact_data != nullptr) memcpy(exact_data, data, vector->length);
        if (exact_key != nullptr) memcpy(exact_key, key, vector->secret_length);
        one_shot(vector, exact_data, exact_key, &digest64, &digest128);
        if (digest64 != vector->expected64 || !matches128(digest128, expected128(vector))) {
            fail(index, "exact allocation extent");
        }
        free(exact_data);
        free(exact_key);
        ++comparisons;
        for (size_t chunk_index = 0; chunk_index < sizeof chunk_sizes / sizeof chunk_sizes[0]; ++chunk_index) {
            xxh3_stream state;
            initialize_stream(&state, vector, key);
            size_t offset = 0;
            while (offset < vector->length) {
                const size_t remaining = vector->length - offset;
                const size_t amount = remaining < chunk_sizes[chunk_index] ? remaining : chunk_sizes[chunk_index];
                xxh3_stream_update(&state, nullptr, 0);
                xxh3_stream_update(&state, data + offset, amount);
                offset += amount;
                /* Check non-destructive snapshots against the one-shot path. */
                test_vector prefix = *vector;
                prefix.length = offset;
                xxh3_word64 prefix64 = 0;
                xxh3_digest128 prefix128 = {0, 0};
                one_shot(&prefix, data, key, &prefix64, &prefix128);
                if (xxh3_stream_digest64(&state) != prefix64 ||
                    !matches128(xxh3_stream_digest128(&state), prefix128)) {
                    fail(index, "intermediate snapshot");
                }
                ++comparisons;
            }
            verify_stream(index, &state);
            const xxh3_stream copied_state = state;
            verify_stream(index, &copied_state);
        }
    }
    unsigned char canonical[16];
    constexpr unsigned char expected[16] = {
        0x01,0x23,0x45,0x67,0x89,0xab,0xcd,0xef,
        0xfe,0xdc,0xba,0x98,0x76,0x54,0x32,0x10
    };
    xxh3_canonical128(canonical, (xxh3_digest128){0xfedcba9876543210ULL, 0x0123456789abcdefULL});
    if (memcmp(canonical, expected, sizeof expected) != 0) return EXIT_FAILURE;
    xxh3_canonical64(canonical, 0x0123456789abcdefULL);
    if (memcmp(canonical, expected, 8) != 0) return EXIT_FAILURE;
    /* Seed-derived secret must reproduce the seeded long-input variant. */
    unsigned char derived[XXH3_DEFAULT_SECRET_LENGTH];
    constexpr xxh3_word64 seed = 0x123456789abcdef0ULL;
    xxh3_derive_secret(derived, seed);
    if (xxh3_hash64_seeded(input, sizeof input, seed) !=
        xxh3_hash64_secret(input, sizeof input, derived, sizeof derived)) return EXIT_FAILURE;
    if (!matches128(xxh3_hash128_seeded(input, sizeof input, seed),
                    xxh3_hash128_secret(input, sizeof input, derived, sizeof derived))) return EXIT_FAILURE;
    printf("PASS: %zu reference vectors; %llu paired digest comparisons; both output widths\n",
           sizeof vectors / sizeof vectors[0], (unsigned long long)comparisons);
    return EXIT_SUCCESS;
}
