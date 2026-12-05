#ifndef XXH3_C23_H
#define XXH3_C23_H

#include <stddef.h>

/* C23 guarantees BITINT_MAXWIDTH >= 64, unlike optional uint64_t. */
typedef unsigned _BitInt(64) xxh3_word64;

typedef struct {
    xxh3_word64 low;
    xxh3_word64 high;
} xxh3_digest128;

enum {
    XXH3_MIN_SECRET_LENGTH = 136,
    XXH3_DEFAULT_SECRET_LENGTH = 192,
    XXH3_SHORT_LIMIT = 240,
    XXH3_STRIPE_LENGTH = 64
};

/* Backend availability includes both build-time and runtime support.
 * The active backend applies to long inputs and secret derivation only. */
typedef enum {
    XXH3_BACKEND_SCALAR = 0,
    XXH3_BACKEND_SSE2,
    XXH3_BACKEND_AVX2,
    XXH3_BACKEND_AVX512,
    XXH3_BACKEND_NEON,
    XXH3_BACKEND_SVE2,
    XXH3_BACKEND_RVV
} xxh3_backend;

[[nodiscard]] bool xxh3_backend_available(xxh3_backend backend);
[[nodiscard]] xxh3_backend xxh3_backend_active(void);
[[nodiscard]] const char *xxh3_backend_name(xxh3_backend backend);
/* Compatibility query: AVX2 is compiled and usable, not necessarily selected. */
[[nodiscard]] bool xxh3_avx2_active(void);

/* All lengths count octets, each represented by one unsigned char object.
 * If CHAR_BIT > 8, only the low eight bits of each element are used.
 * Data may be null only when length == 0. A custom secret must remain
 * readable and have length >= XXH3_MIN_SECRET_LENGTH. Data and secret
 * may overlap. All invalid arguments are outside the API contract. */
[[nodiscard]] xxh3_word64 xxh3_hash64(const void *data, size_t length);
[[nodiscard]] xxh3_digest128 xxh3_hash128(const void *data, size_t length);
[[nodiscard]] xxh3_word64 xxh3_hash64_seeded(const void *data, size_t length,
                                           xxh3_word64 seed);
[[nodiscard]] xxh3_digest128 xxh3_hash128_seeded(const void *data, size_t length,
                                                xxh3_word64 seed);
[[nodiscard]] xxh3_word64 xxh3_hash64_secret(const void *data, size_t length,
                                           const void *secret, size_t secret_length);
[[nodiscard]] xxh3_digest128 xxh3_hash128_secret(const void *data, size_t length,
                                                const void *secret, size_t secret_length);
/* Combined mode: seed for <= 240 octets, custom secret for > 240. */
[[nodiscard]] xxh3_word64 xxh3_hash64_secret_seeded(const void *data, size_t length,
    const void *secret, size_t secret_length, xxh3_word64 seed);
[[nodiscard]] xxh3_digest128 xxh3_hash128_secret_seeded(const void *data, size_t length,
    const void *secret, size_t secret_length, xxh3_word64 seed);

/* Derive the standard 192-octet secret associated with a seed. */
void xxh3_derive_secret(unsigned char destination[static XXH3_DEFAULT_SECRET_LENGTH],
                        xxh3_word64 seed);
/* Canonical serialization: most significant octet first. */
void xxh3_canonical64(unsigned char destination[static 8], xxh3_word64 digest);
void xxh3_canonical128(unsigned char destination[static 16], xxh3_digest128 digest);

/* Stack-allocatable, bounded-memory stream. Fields are implementation state;
 * initialize before use and do not modify them directly. Copies are valid
 * provided a borrowed custom secret remains alive and unchanged. */
typedef struct {
    xxh3_word64 accumulators[8];
    xxh3_word64 total_length;
    xxh3_word64 seed;
    const unsigned char *borrowed_secret;
    size_t secret_length;
    size_t stripe_index;
    size_t short_length;
    size_t pending_length;
    bool long_mode;
    bool custom_short_secret;
    unsigned char derived_secret[XXH3_DEFAULT_SECRET_LENGTH];
    unsigned char short_data[XXH3_SHORT_LIMIT];
    unsigned char previous_stripe[XXH3_STRIPE_LENGTH];
    unsigned char pending_stripe[XXH3_STRIPE_LENGTH];
} xxh3_stream;

void xxh3_stream_init(xxh3_stream *state);
void xxh3_stream_init_seeded(xxh3_stream *state, xxh3_word64 seed);
void xxh3_stream_init_secret(xxh3_stream *state, const void *secret, size_t secret_length);
void xxh3_stream_init_secret_seeded(xxh3_stream *state, const void *secret,
                                    size_t secret_length, xxh3_word64 seed);
/* Input must not overlap the stream object. Custom secrets must also not
 * overlap that object. A zero-length update accepts a null data pointer. */
void xxh3_stream_update(xxh3_stream *state, const void *data, size_t length);
/* Digest is non-destructive; more updates may follow it. The same stream
 * can produce either width, independently of previous digest calls. */
[[nodiscard]] xxh3_word64 xxh3_stream_digest64(const xxh3_stream *state);
[[nodiscard]] xxh3_digest128 xxh3_stream_digest128(const xxh3_stream *state);

#endif
