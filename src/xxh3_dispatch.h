#ifndef XXH3_BACKEND_INTERNAL_H
#define XXH3_BACKEND_INTERNAL_H

#include "libxxh3/xxh3.h"

/* Private interface: dispatch is the only production caller. Backends must
 * preserve the regular stripe index and must not scramble after last_stripe.
 * data may be null for zero regular stripes; last_stripe may be null. */
typedef struct {
    xxh3_backend kind;
    void (*accumulate)(xxh3_word64 accumulator[static 8], size_t *stripe_index,
        const unsigned char *data, size_t stripe_count, const unsigned char *secret,
        size_t secret_length, const unsigned char *last_stripe);
    void (*derive_secret)(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH],
        const unsigned char base_secret[static XXH3_DEFAULT_SECRET_LENGTH], xxh3_word64 seed);
} xxh3_backend_operations;

const xxh3_backend_operations *xxh3_select_backend(void);

extern const xxh3_backend_operations xxh3_sse2_operations;
extern const xxh3_backend_operations xxh3_avx2_operations;
extern const xxh3_backend_operations xxh3_avx512_operations;
extern const xxh3_backend_operations xxh3_neon_operations;
extern const xxh3_backend_operations xxh3_sve2_operations;
extern const xxh3_backend_operations xxh3_rvv_operations;

#endif
