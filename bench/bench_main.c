/* Standard C23 benchmark. Measures process CPU time using clock().
 * Compare two separately built executables with identical flags and input. */
#include "libxxh3/xxh3.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static volatile xxh3_word64 digest_sink;

static double measure(const unsigned char *data, size_t length,
                      size_t repetitions, bool streaming)
{
    xxh3_word64 checksum = 0;
    const clock_t start = clock();
    if (start == (clock_t)-1) return -1.0;
    for (size_t index = 0; index < repetitions; ++index) {
        const unsigned char *message = data + (index & 31u);
        if (streaming) {
            xxh3_stream state;
            xxh3_stream_init(&state);
            size_t offset = 0;
            while (offset < length) {
                const size_t remaining = length - offset;
                const size_t amount = remaining < 4096 ? remaining : 4096;
                xxh3_stream_update(&state, message + offset, amount);
                offset += amount;
            }
            checksum += xxh3_stream_digest64(&state);
        } else {
            checksum += xxh3_hash64(message, length);
        }
    }
    const clock_t end = clock();
    digest_sink = checksum;
    if (end == (clock_t)-1 || end <= start) return -1.0;
    const double seconds = ((double)end - (double)start) / CLOCKS_PER_SEC;
    return (double)length * (double)repetitions / seconds / 1e9;
}

static double median3(double a, double b, double c)
{
    if (a > b) { const double temporary = a; a = b; b = temporary; }
    if (b > c) { const double temporary = b; b = c; c = temporary; }
    return a > b ? a : b;
}

int main(void)
{
    constexpr size_t sizes[] = {240, 241, 1024, 16384, 1048576, 16777216};
    constexpr size_t max_size = 16777216;
    unsigned char *data = malloc(max_size + 31);
    if (data == nullptr) return EXIT_FAILURE;
    xxh3_word64 generator = 0x123456789abcdef0ULL;
    for (size_t index = 0; index < max_size + 31; ++index) {
        generator ^= generator << 13;
        generator ^= generator >> 7;
        generator ^= generator << 17;
        data[index] = (unsigned char)(generator & 0xffu);
    }
    printf("Backend: %s\n", xxh3_backend_name(xxh3_backend_active()));
    puts("Length (B),one-shot GB/s,streaming 4KiB GB/s");
    for (size_t index = 0; index < sizeof sizes / sizeof sizes[0]; ++index) {
        const size_t length = sizes[index];
        const size_t repetitions = (size_t)134217728 / length;
        double results[2][3];
        for (unsigned mode = 0; mode < 2; ++mode) {
            for (unsigned trial = 0; trial < 3; ++trial) {
                results[mode][trial] = measure(data, length, repetitions, mode != 0);
                if (results[mode][trial] < 0) { free(data); return EXIT_FAILURE; }
            }
        }
        printf("%zu,%.3f,%.3f\n", length,
            median3(results[0][0], results[0][1], results[0][2]),
            median3(results[1][0], results[1][1], results[1][2]));
    }
    free(data);
    return EXIT_SUCCESS;
}
