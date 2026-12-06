# libxxh3

libxxh3 computes the XXH3 64-bit and 128-bit hashes defined by the
[xxHash specification](https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md),
version 0.2.0. Its results are identical to those of the reference
implementation, xxHash 0.8.3.

- The algorithm is written in strictly conforming ISO C23 and runs on any
  conforming implementation, whatever its byte order or `CHAR_BIT`.
- SIMD kernels for x86-64 (SSE2, AVX2, AVX-512), AArch64 (NEON, SVE2) and
  RISC-V 64 (RVV) process long inputs. At run time, the library takes the
  first kernel that the processor and the operating system support, in a
  fixed order (AVX-512, AVX2, SSE2, SVE2, NEON, RVV, then the portable
  code). The order is a design choice, not a measurement.
- The library allocates no memory and keeps no mutable global state. Every
  function reports errors through a status code.
- The code follows MISRA C:2025, BARR-C:2018 and SEI CERT C. The deviations are
  recorded.

## Interface

| Header | Content |
| --- | --- |
| @ref xxh3.h | One-shot hashes, seeds and secrets, canonical forms, status codes, version queries |
| @ref xxh3_stream.h | Streaming hashes over data that arrives in pieces |
| @ref xxh3_backend.h | The kernel that runs, and the kernels compiled in |
| @ref xxh3_version.h | Version macros, generated from the version source; included by xxh3.h |

The @ref xxh3_api page gives the contract that every function follows:
pointers, failures, memory, lifetime, concurrency and versions. Its groups
gather the functions by task, each with an example that the tests build and
run.

Include the headers as `#include <libxxh3/xxh3.h>`. With CMake, link the
target `libxxh3::xxh3` (or `libxxh3::xxh3_static`, `libxxh3::xxh3_shared`)
after `find_package(libxxh3 1 REQUIRED)`. With pkg-config, use the module
`libxxh3`.

## Example

The program below hashes a message in one call and in pieces. It then prints
both canonical forms and checks them against known values.

@include example_main.c

## Documentation

- [Integration guide](integration_guide.md): get, verify and link the
  library, and use it correctly from C and C++.
- [Architecture](architecture.md): modules, call path and kernel selection.
- [Coding standard](coding_standard.md): rules, tools and checks.
- [MISRA C:2025 enforcement plan](compliance/misra_c2025.md),
  [BARR-C:2018 matrix](compliance/barr_c2018.md),
  [SEI CERT C matrix](compliance/cert_c2016.md),
  [deviation register](compliance/deviations.md) and
  [ISO/IEC 24772 vulnerability map](compliance/vulnerability_classes.md).
- [Validation](validation.md): what is tested, and on which processors.
- [Compatibility](compatibility.md): what each version promises, and how
  CI checks it against the latest release.
- [CI/CD](ci_cd.md), [reproducible builds](reproducibility.md),
  [branching and releases](branching_and_release.md),
  [signing keys](signing_keys.md),
  [local testing](local_testing.md) and
  [delivery metrics](metrics.md).
- [Abbreviations](abbreviations.md).
- [Changelog](../CHANGELOG.md), [contributing](../CONTRIBUTING.md) and
  [security policy](../SECURITY.md).
