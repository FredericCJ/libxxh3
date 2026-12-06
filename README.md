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
  NEON and SVE2, and RISC-V 64 has RVV. At run time, the library takes the
  first kernel that the processor and the operating system support, in a
  fixed order: AVX-512, AVX2, SSE2, SVE2, NEON, RVV, then the portable code.
  The order is a design choice, not a measurement, and no speed is claimed:
  `bench_main` measures the throughput of the chosen kernel on the machine
  that runs it, in processor time, as the median of three runs.
- **Safe interface.** Every function validates its arguments and returns a
  status code. The library allocates nothing and has no mutable global state.
- **C and C++.** The headers serve C23 and C++17 or later.
- **Standards.** The code follows BARR-C:2018 and the SEI CERT C rules, and
  applies MISRA C:2025 by analogy: MISRA C:2025 covers C90 to C18, not
  C23, so no formal MISRA compliance is claimed. Deviations are recorded,
  and each release publishes a compliance summary: the status of each
  guideline, how it is checked, and the open findings.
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
gh attestation verify libxxh3-1.1.0-linux-x86_64.tar.gz \
    --repo FredericCJ/libxxh3 \
    --signer-workflow FredericCJ/libxxh3/.github/workflows/release.yml
tar -xzf libxxh3-1.1.0-linux-x86_64.tar.gz
```

[SECURITY.md](SECURITY.md#verifying-releases) gives the complete
verification. Each release also publishes its SPDX inventory
(`libxxh3-X.Y.Z.spdx.json`), its compliance summary
(`libxxh3-X.Y.Z-compliance.md`) and the validation report of its CI run
(`libxxh3-X.Y.Z-validation.md`).

To build from source, you need CMake 3.25 or later, Ninja, and GCC 15 or
Clang 21 (or any C23 compiler with `_BitInt` and `constexpr`). The presets
also test the headers in C++26, which needs CMake 3.30 or later:

```sh
cmake --workflow --preset ci-release-x86_64   # configure, build, test, pack
cmake --preset release && cmake --build --preset release
cmake --install build/release --prefix /usr/local
```

With CMake 3.25 to 3.29, configure without a preset
(`cmake -B build -G Ninja`), or use the `cmake-minimum` preset.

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

The interface has three headers, and the version header that
`libxxh3/xxh3.h` includes:

| Header | Content |
| --- | --- |
| `libxxh3/xxh3.h` | `xxh3_hash64` and `xxh3_hash128`, each with `_seeded`, `_secret` and `_secret_seeded` variants; `xxh3_derive_secret`; canonical forms; `xxh3_status_name`; `xxh3_version_number`, `xxh3_version_string` |
| `libxxh3/xxh3_stream.h` | `xxh3_stream_init` (and its seeded and secret variants), `xxh3_stream_update`, `xxh3_stream_digest64`, `xxh3_stream_digest128` |
| `libxxh3/xxh3_backend.h` | `xxh3_backend_active`, `xxh3_backend_is_available`, `xxh3_backend_name` |
| `libxxh3/xxh3_version.h` | `XXH3_VERSION_MAJOR`, `_MINOR`, `_PATCH`, `_NUMBER` and `_STRING`; generated by the build |

[`example/example_main.c`](example/example_main.c) is a complete program. The
[API documentation](https://fredericcj.github.io/libxxh3/) of the latest
release describes every function, and its
[version list](https://fredericcj.github.io/libxxh3/versions.html) links
every release and the development version.

### From C++

The same headers serve C++17 and later. Their declarations have C linkage,
and C++ sees `xxh3_u64_t` and `xxh3_u32_t` as `std::uint64_t` and
`std::uint32_t`, which have the same size, alignment and calling convention
as the `unsigned _BitInt` types that C sees. The library itself stays C: a C
compiler builds it, and a C++ program links it.

```cmake
project(app LANGUAGES CXX)          # no C compiler needed
find_package(libxxh3 1 REQUIRED)    # requires C++17 or later
target_link_libraries(app PRIVATE libxxh3::xxh3)
```

With pkg-config:
`c++ -std=c++17 app.cpp $(pkg-config --cflags --libs libxxh3)`.

[`example/cxx/example_main.cpp`](example/cxx/example_main.cpp) is a complete
C++ program. Before C++17, the headers stop the build with an error. CI
compiles each header as C23 and as C++17, 20, 23 and 26, and checks that
both views have the same layouts and pass values the same way on every
target.

## Documentation

- [Integration guide](doc/integration_guide.md), for C and C++ programs
- [Architecture](doc/architecture.md) and [validation](doc/validation.md)
- [Coding standard](doc/coding_standard.md), with the
  [MISRA C:2025 enforcement plan](doc/compliance/misra_c2025.md),
  [BARR-C:2018 matrix](doc/compliance/barr_c2018.md),
  [SEI CERT C matrix](doc/compliance/cert_c2016.md),
  [deviation register](doc/compliance/deviations.md) and
  [ISO/IEC 24772 vulnerability map](doc/compliance/vulnerability_classes.md)
- [CI/CD](doc/ci_cd.md), [reproducible builds](doc/reproducibility.md),
  [branching and releases](doc/branching_and_release.md),
  [signing keys](doc/signing_keys.md), [local testing](doc/local_testing.md)
  and [delivery metrics](doc/metrics.md)
- [Changelog](CHANGELOG.md), [contributing](CONTRIBUTING.md) and
  [security policy](SECURITY.md)

## Versioning

libxxh3 follows [Semantic Versioning](https://semver.org/). The API is the
public headers. The ABI is the exported symbols and the layout of the public
types, and an ABI break changes the SONAME (`libxxh3.so.1`). Hash values
never change: the specification defines them. The version is written once,
in `cmake/Xxh3Version.cmake`; release candidates are `X.Y.Z-rc.N`.
The [compatibility policy](doc/compatibility.md) details these rules, and
CI checks every change against the latest release.

## License

libxxh3 is distributed under the [Mozilla Public License 2.0](LICENSE).

XXH3 and the xxHash specification are the work of Yann Collet and the xxHash
contributors. libxxh3 is an independent implementation of the specification
and bundles no xxHash code or binary. The reference library is used only by
the optional differential tests.
