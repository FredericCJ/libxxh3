/* Direct, independent kernel oracle: arbitrary starting accumulator values,
 * stripe indices, custom-secret lengths, unaligned input/secret, no regular
 * stripes, and optional overlapping final stripes. No third-party dependency. */
#include "xxh3_backend_internal.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef xxh3_word64 word64;
static word64 random_state = 0xcad54a26bfba39e5ULL;

static word64 next_random(void)
{
    random_state ^= random_state << 13;
    random_state ^= random_state >> 7;
    random_state ^= random_state << 17;
    return random_state;
}

static word64 load_le(const unsigned char *source)
{
    word64 value = 0;
    for (unsigned index = 0; index < 8; ++index)
        value |= (word64)(unsigned _BitInt(8))source[index] << (index * 8);
    return value;
}

static void store_le(unsigned char *destination, word64 value)
{
    for (unsigned index = 0; index < 8; ++index)
        destination[index] = (unsigned char)(unsigned _BitInt(8))(value >> (index * 8));
}

static void oracle_stripe(word64 accumulator[static 8], const unsigned char *data,
                          const unsigned char *secret)
{
    for (size_t lane = 0; lane < 8; ++lane) {
        const word64 word = load_le(data + lane * 8);
        const word64 key = word ^ load_le(secret + lane * 8);
        accumulator[lane] += load_le(data + (lane ^ 1u) * 8) +
            (key & 0xffffffffULL) * (key >> 32);
    }
}

static void oracle(word64 accumulator[static 8], size_t *position, const unsigned char *data,
    size_t count, const unsigned char *secret, size_t secret_length,
    const unsigned char *last)
{
    for (size_t stripe = 0; stripe < count; ++stripe) {
        oracle_stripe(accumulator, data + stripe * 64, secret + *position * 8);
        ++*position;
        if (*position == (secret_length - 64) / 8) {
            for (size_t lane = 0; lane < 8; ++lane) {
                const word64 current = accumulator[lane];
                accumulator[lane] = (current ^ (current >> 47) ^
                    load_le(secret + (secret_length - 64) + lane * 8)) * 0x9e3779b1u;
            }
            *position = 0;
        }
    }
    if (last != nullptr) oracle_stripe(accumulator, last, secret + (secret_length - 71));
}

int main(int argc, char **argv)
{
    const xxh3_backend_operations *const backend = xxh3_select_backend();
    if (argc != 2) return EXIT_FAILURE;
    if (backend == nullptr) {
        printf("SKIP: no usable %s kernel\n", argv[1]);
        return 77;
    }
    if (strcmp(xxh3_backend_name(backend->kind), argv[1]) != 0) return EXIT_FAILURE;
    unsigned char data[64 * 130 + 65], secret[513 + 64];
    for (size_t index = 0; index < sizeof data; ++index) data[index] = (unsigned char)(next_random() & 255);
    for (size_t index = 0; index < sizeof secret; ++index) secret[index] = (unsigned char)(next_random() & 255);
    for (size_t test = 0; test < 12000; ++test) {
        const size_t secret_length = 136 + (size_t)(next_random() % 378);
        const unsigned char *key = secret + (size_t)(next_random() % 64);
        const size_t stripe_count = (size_t)(next_random() % 130);
        const unsigned char *input = data + (size_t)(next_random() % 64);
        const unsigned char *last = test % 3 == 0 ? nullptr : input + (size_t)(next_random() % 64);
        size_t expected_position = (size_t)(next_random() % ((secret_length - 64) / 8));
        size_t actual_position = expected_position;
        word64 expected[8], actual[8];
        for (size_t lane = 0; lane < 8; ++lane) expected[lane] = actual[lane] = next_random();
        if (stripe_count == 0) input = nullptr;
        oracle(expected, &expected_position, input, stripe_count, key, secret_length, last);
        backend->accumulate(actual, &actual_position, input, stripe_count, key, secret_length, last);
        if (actual_position != expected_position) return EXIT_FAILURE;
        for (size_t lane = 0; lane < 8; ++lane) {
            if (actual[lane] != expected[lane]) {
                fprintf(stderr, "FAIL: case %zu lane %zu, stripes %zu, secret %zu\n", test, lane, stripe_count, secret_length);
                return EXIT_FAILURE;
            }
        }
        unsigned char expected_secret[192], actual_secret[194];
        const word64 seed = next_random();
        for (size_t offset = 0; offset < 192; offset += 8)
            store_le(expected_secret + offset, load_le(key + offset) + ((offset & 8) ? -seed : seed));
        actual_secret[0] = 0x55;
        actual_secret[193] = 0xaa;
        backend->derive_secret(actual_secret + 1, key, seed);
        if (memcmp(expected_secret, actual_secret + 1, 192) != 0 ||
            actual_secret[0] != 0x55 || actual_secret[193] != 0xaa) return EXIT_FAILURE;
    }
    printf("PASS: %s, 12000 accumulator/secret kernel comparisons\n", argv[1]);
    return EXIT_SUCCESS;
}
