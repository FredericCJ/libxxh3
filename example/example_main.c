#include "libxxh3/xxh3.h"
#include <stdio.h>
#include <stdlib.h>

int main(void)
{
    printf("Long-input backend: %s\n", xxh3_backend_name(xxh3_backend_active()));
    /* The five ASCII octets spelling hello, independent of execution charset. */
    constexpr unsigned char message[] = {0x68, 0x65, 0x6c, 0x6c, 0x6f};
    const xxh3_word64 hash64 = xxh3_hash64(message, sizeof message);
    const xxh3_digest128 hash128 = xxh3_hash128(message, sizeof message);
    printf("XXH3-64 : %016llx\n", (unsigned long long)hash64);
    printf("XXH3-128: %016llx%016llx\n",
           (unsigned long long)hash128.high, (unsigned long long)hash128.low);

    xxh3_stream stream;
    xxh3_stream_init(&stream);
    xxh3_stream_update(&stream, message, 2);
    xxh3_stream_update(&stream, message + 2, sizeof message - 2);
    if (xxh3_stream_digest64(&stream) != hash64) return EXIT_FAILURE;
    return EXIT_SUCCESS;
}
