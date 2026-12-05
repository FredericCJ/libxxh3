# libxxh3

[![CI](https://github.com/FredericCJ/libxxh3/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/FredericCJ/libxxh3/actions/workflows/ci.yml)
[![Docs](https://github.com/FredericCJ/libxxh3/actions/workflows/docs.yml/badge.svg)](https://fredericcj.github.io/libxxh3/)
[![License: MPL 2.0](https://img.shields.io/badge/license-MPL--2.0-blue.svg)](LICENSE)

libxxh3 computes the XXH3 64-bit and 128-bit hashes of the
[xxHash specification v0.2.0](https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md),
with results identical to xxHash 0.8.3.

- **Portable core.** The algorithm is strictly conforming ISO C23. It runs
  on any byte order and any `CHAR_BIT`, and needs no `uint64_t`: it uses
  `unsigned _BitInt(64)`.
- **SIMD kernels.** x86-64 has SSE2, AVX2 and AVX-512 kernels, AArch64 has
  NEON and SVE2, and RISC-V 64 has RVV. The fastest kernel that the processor
  and the operating system support is chosen at run time.
- **Safe interface.** Every function validates its arguments and returns a
  status code. The library allocates nothing and has no mutable global state.
- **Standards.** The code follows MISRA C:2025, BARR-C:2018 and SEI CERT C,
  with recorded deviations.
- **Tested.** CI runs the tests on every kernel, on real hardware or under
  QEMU and Intel SDE. It also runs a differential test against libxxhash,
  sanitizers, Valgrind and static analysis.

XXH3 is a fast non-cryptographic hash. Do not use it where an attacker must
not be able to find collisions: use a cryptographic hash there.

## Install

Each [release](https://github.com/FredericCJ/libxxh3/releases) provides
prebuilt archives for Linux on x86-64, AArch64 and RISC-V 64. Each archive
contains the static and shared libraries, the headers, the CMake package and
the pkg-config file. To check and unpack one:

```sh
sha256sum --check --ignore-missing SHA256SUMS
tar -xzf libxxh3-1.0.0-linux-x86_64.tar.gz
```

To build from source, you need CMake 3.25 or later, Ninja, and GCC 15 or
Clang 21 (or any C23 compiler with `_BitInt` and `constexpr`):

```sh
cmake --workflow --preset ci-release-x86_64   # configure, build, test, pack
cmake --preset release && cmake --build --preset release
cmake --install build/release --prefix /usr/local
```

## Use

With CMake:

```cmake
find_package(libxxh3 1 REQUIRED)
target_link_libraries(app PRIVATE libxxh3::xxh3)   # or xxh3_static, xxh3_shared
```

With pkg-config: `cc -std=c23 app.c $(pkg-config --cflags --libs libxxh3)`.

```c
#include <libxxh3/xxh3.h>
#include <libxxh3/xxh3_stream.h>

static char const g_text[] = "Hello, XXH3";

xxh3_u64_t     hash64  = 0U;
xxh3_hash128_t hash128 = { 0U, 0U };

if ((XXH3_STATUS_OK == xxh3_hash64(g_text, sizeof(g_text) - 1U, &hash64))
    && (XXH3_STATUS_OK == xxh3_hash128(g_text, sizeof(g_text) - 1U, &hash128)))
{
    /* Use the hashes, or store them in canonical (big-endian) form with
     * xxh3_canonical64_from_hash() and xxh3_canonical128_from_hash(). */
}

/* Data that arrives in pieces: */
xxh3_stream_t stream;
xxh3_status_t status = xxh3_stream_init_seeded(&stream, 42U);

/* For each piece, while status is XXH3_STATUS_OK: */
status = xxh3_stream_update(&stream, p_piece, piece_size);

if (XXH3_STATUS_OK == status)
{
    status = xxh3_stream_digest64(&stream, &hash64);
}
```

The interface has three headers:

| Header | Functions |
| --- | --- |
| `libxxh3/xxh3.h` | `xxh3_hash64` and `xxh3_hash128`, each with `_seeded`, `_secret` and `_secret_seeded` variants; `xxh3_derive_secret`; canonical forms; `xxh3_status_name`; `xxh3_version_number` |
| `libxxh3/xxh3_stream.h` | `xxh3_stream_init` (and its seeded and secret variants), `xxh3_stream_update`, `xxh3_stream_digest64`, `xxh3_stream_digest128` |
| `libxxh3/xxh3_backend.h` | `xxh3_backend_active`, `xxh3_backend_is_available`, `xxh3_backend_name` |

[`example/example_main.c`](example/example_main.c) is a complete program. The
[API documentation](https://fredericcj.github.io/libxxh3/) describes every
function.

## Documentation

- [Architecture](doc/architecture.md) and [validation](doc/validation.md)
- [Coding standard](doc/coding_standard.md), with the
  [MISRA C:2025 enforcement plan](doc/compliance/misra_c2025.md),
  [BARR-C:2018 matrix](doc/compliance/barr_c2018.md),
  [SEI CERT C matrix](doc/compliance/cert_c2016.md) and
  [deviation register](doc/compliance/deviations.md)
- [CI/CD](doc/ci_cd.md), [branching and releases](doc/branching_and_release.md)
  and [local testing](doc/local_testing.md)
- [Changelog](CHANGELOG.md), [contributing](CONTRIBUTING.md) and
  [security policy](SECURITY.md)

## Versioning

libxxh3 follows [Semantic Versioning](https://semver.org/). The API is the
three public headers. The ABI is the exported symbols and the layout of
`xxh3_stream_t`, and an ABI break changes the SONAME (`libxxh3.so.1`). Hash
values never change: the specification defines them.

## License

libxxh3 is distributed under the [Mozilla Public License 2.0](LICENSE).

XXH3 and the xxHash specification are the work of Yann Collet and the xxHash
contributors. libxxh3 is an independent implementation of the specification
and bundles no xxHash code or binary. The reference library is used only by
the optional differential tests.
