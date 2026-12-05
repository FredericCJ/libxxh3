# XXH3 C23 — multi-ISA edition (1.2.0)

XXH3-64 and XXH3-128 with a standard-only scalar implementation and six
optional hardware-accelerated backends. Based on the published
[xxHash format specification v0.2.0](https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md)
by Yann Collet and Adrien Wu. The scalar algorithm and public stream-state
layout are retained from the preceding C23/AVX2 version.

**Validation status:** the complete x86-64 implementation was executed and
checked against xxHash 0.8.3; the NEON, SVE2 and RVV kernel translation units
were cross-compiled for their actual ISAs, but have not been executed or
linked into target Linux applications in the development environment. See
[doc/validation.md](doc/validation.md) for exact scope. No third-party implementation
or binary is bundled, and xxHash is needed only for optional reference tests.

## Quick start

Use CMake >= 3.21 and a compiler that implements the C23 features used here,
including `constexpr`, `_BitInt(64)`, `nullptr`, and `static_assert`.
GCC 14.2 was tested on x86-64. Clang >= 19 is a candidate on targets where
GCC lacks bit-precise integer support; the complete Clang build is unverified.
CMake probes actual compiler capabilities rather than guessing from its version.

```sh
cmake -S . -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build --parallel
ctest --test-dir build --output-on-failure
./build/xxh3_example
```

The default is a static library. Use `-DBUILD_SHARED_LIBS=ON` for a shared
library. A conventional install tree (header, library and CMake package
configuration) is supported:

```sh
cmake --install build --prefix "$HOME/.local"
```

Consumer CMake project:

```cmake
cmake_minimum_required(VERSION 3.21)
project(application LANGUAGES C)
find_package(xxh3_c23 1.2 CONFIG REQUIRED)
add_executable(application main.c)
set_target_properties(application PROPERTIES C_EXTENSIONS OFF)
target_link_libraries(application PRIVATE xxh3::xxh3_c23)
```

Alternatively, vendor this source directory with `add_subdirectory` and link
the same namespaced target. Disable tests in the embedding build with
`-DBUILD_TESTING=OFF` if desired. The public target propagates the C23 language
requirement. The public header is a C23 header, not a C++ interface.

## API

```c
#include <libxxh3/xxh3.h>
#include <stdio.h>

int main(void)
{
    constexpr unsigned char message[] = {0x68, 0x65, 0x6c, 0x6c, 0x6f};
    const xxh3_word64 digest = xxh3_hash64(message, sizeof message);
    const xxh3_digest128 wide = xxh3_hash128(message, sizeof message);
    printf("Backend: %s\n", xxh3_backend_name(xxh3_backend_active()));
    printf("64:  %016llx\n", (unsigned long long)digest);
    printf("128: %016llx%016llx\n", (unsigned long long)wide.high,
           (unsigned long long)wide.low);
}
```

Expected digests, regardless of the backend:

```
64:  9555e8555c62dcfd
128: b5e9c1ad071b3e7fc779cfaa5e523818
```

The complete public header provides default, seeded, custom-secret and
combined secret/seed modes for both output widths. It includes streaming
updates, non-destructive digest snapshots, copyable stream state, seed-derived
secret generation, canonical big-endian serialization and backend queries.
No heap allocation is performed by the library. It implements a noncryptographic
hash, not a MAC or cryptographic digest.

The custom secret must have at least 136 octets and remain unchanged and
readable for the lifetime of a stream that borrows it. Zero-length inputs
may be null. Input must not overlap the mutable stream state. One-shot input
and secret may overlap. No input or secret alignment is required. The scalar
implementation counts one octet per `unsigned char` element; when `CHAR_BIT`
is greater than eight, only its low eight bits are used. The SIMD builds
require little-endian representation, eight-bit bytes, and eight-byte
`xxh3_word64` objects. The public `_BitInt(64)` and stream struct are source
interfaces, not promises of a common binary ABI across compilers/data models.
Use the same ABI/toolchain when linking a compiled library.

## Dispatch architecture

| Backend | Compile target | Runtime capability | Vector width |
| --- | --- | --- | --- |
| Scalar | C23 | Always available | Scalar |
| SSE2 | GNU-compatible x86-64 | SSE2 | 128 bits |
| AVX2 | GNU-compatible x86-64 | Usable AVX2 | 256 bits |
| AVX-512 | GNU-compatible x86-64 | Usable AVX-512F and AVX2 | 512 bits |
| NEON | Little-endian AArch64 Linux | `HWCAP_ASIMD` | 128 bits |
| SVE2 | Little-endian AArch64 Linux | `HWCAP_SVE` and `HWCAP2_SVE2` | Scalable |
| RVV | Little-endian RV64GC Linux | ELF `AT_HWCAP` V bit | Scalable |

On x86-64 the priority is AVX-512 > AVX2 > SSE2 > scalar; on AArch64 it is
SVE2 > NEON > scalar; on RV64 it is RVV > scalar. This is a deterministic
ISA preference, not a guarantee that the highest available ISA is fastest
for every processor, length or power/thermal state. For example, AVX-512 can
have a downclock cost, and a narrow SVE2 implementation may lose to NEON.
Build with the individual backend disabled when benchmarking or targeting a
known microarchitecture. No automatic tuning or global mutable dispatch cache
is present. `xxh3_backend_available()` means compiled and usable;
`xxh3_backend_active()` reports the selected long-input backend.
`xxh3_avx2_active()` retains the old availability semantics, so it may return
true when AVX-512 is selected.

Only inputs of at least 241 octets use SIMD stripe accumulation and scrambling.
Short/medium hashing, accumulator merging, final avalanches and canonical
serialization remain standard scalar code. Seed-derived secret generation also
uses the selected SIMD backend. Both streaming and one-shot APIs share the
same backend interface. A different backend can be selected on successive
calls without changing the numeric state representation.

Each vectorized accumulator update is `A[i] += D[i xor 1] + low32(K[i]) *
high32(K[i])` modulo 2^64, where `K[i] = D[i] xor S[i]`. SSE2, AVX2 and
AVX-512 use widening unsigned 32-bit products; NEON uses `vmull_u32`; SVE2
uses `svmullb_u64`; RVV uses packed 64-bit multiply of masked and shifted
halves. Every backend uses the same block-boundary scrambling, last-stripe
secret offset, and alternating seed addition/subtraction. The fixed-width
backends retain all eight lanes in vector values across stripe batches.
SVE2 and RVV retain a complete even-lane chunk across the batch, then process
other independent chunks. Their lane counts are obtained at runtime. All
loads/stores cover exactly the active bytes, including for unaligned buffers.
SVE2 supports architectural vector lengths that are not powers of two;
RVV targets the full ratified V 1.0 extension with VLEN >= 128, not pre-1.0
vendor vector ISAs or the smaller Zve profiles. SVE-only (without SVE2)
processors use NEON where available.

## Build configuration

| CMake option | Default | Effect |
| --- | --- | --- |
| `XXH3_ENABLE_SIMD` | ON | Master switch for every SIMD backend |
| `XXH3_ENABLE_SSE2` | ON | Include SSE2 if supported by target/toolchain |
| `XXH3_ENABLE_AVX2` | ON | Include AVX2 |
| `XXH3_ENABLE_AVX512` | ON | Include AVX-512F |
| `XXH3_ENABLE_NEON` | ON | Include NEON |
| `XXH3_ENABLE_SVE2` | ON | Include SVE2 |
| `XXH3_ENABLE_RVV` | ON | Include RVV |
| `XXH3_REQUIRE_BACKEND` | empty | Fail configuration if named backend cannot compile |
| `XXH3_FORCE_LIMB_MULTIPLICATION` | OFF | Standard limb fallback instead of optional `_BitInt(128)` |
| `BUILD_SHARED_LIBS` | OFF | Shared rather than static main library |
| `BUILD_TESTING` | ON | Regression tests and per-backend test libraries |
| `XXH3_REFERENCE_TEST` | OFF | Differential tests against installed xxHash >=0.8.3 |
| `XXH3_BUILD_EXAMPLES` | ON at top level | Example program |
| `XXH3_BUILD_BENCHMARKS` | ON at top level | Throughput benchmark programs |

Strictly ISO C23-only build:

```sh
cmake -S . -B build-scalar -DCMAKE_BUILD_TYPE=Release -DXXH3_ENABLE_SIMD=OFF
cmake --build build-scalar --parallel
ctest --test-dir build-scalar --output-on-failure
```

Manual strict C23-only compilation:

```sh
cc -std=c23 -O3 -pedantic-errors -Wall -Wextra -Iinc -Isrc \
    src/xxh3_core.c src/xxh3_dispatch.c example/example_main.c -o example
```

The scalar-only build uses the standard C library exclusively. SIMD code and
runtime detection necessarily use implementation-specific intrinsics and OS
interfaces. The GNU-compatible x86 runtime feature test accounts for OS
vector-state support. On Arm and RISC-V Linux, the kernel's ELF auxiliary
vector reports available capabilities. Where RVV vector-control `prctl`
constants are available, the dispatcher also checks whether the calling thread
has disabled vector state; it never alters process or thread policy. Older
kernels without the query rely on HWCAP.

**ISA isolation:** CMake compiles the core and dispatcher at baseline ISA
(x86-64, Armv8-A without SIMD, or RV64GC), with each SIMD backend in its own
object target and explicit ISA flags. Cross-ISA LTO is disabled for these
objects, even if the embedding project enables IPO. Avoid globally specifying
optional instruction sets (`-march=native`, `-mavx2`, `-mcpu` etc.) or conflicting
ABI flags when building a distributable binary. The entire application and
its dependencies must also obey the intended minimum deployment ISA; this
library cannot enforce the safety of arbitrary external flags. AArch64/RV64
acceleration is currently Linux-specific. Other platforms/32-bit targets use
the scalar implementation if their compiler supports the required C23 features.
RISC-V object attributes may advertise the union of linked ISAs; a loader or
packaging system enforcing the ELF architecture attribute could impose a
stronger requirement than the dispatcher. Non-V Linux execution is untested.

## Cross compilation and verification

CMake probes the compiler target and compiles the real intrinsic source as a
capability test. It does not run a target binary during configuration. Supply
a real C23-capable cross-compiler, target libc/sysroot and linker. Example
using an existing CMake Linux target toolchain:

```sh
cmake -S . -B build-arm \
    -DCMAKE_TOOLCHAIN_FILE=/path/to/aarch64-linux-toolchain.cmake \
    -DXXH3_REQUIRE_BACKEND=SVE2 -DCMAKE_BUILD_TYPE=Release
cmake --build build-arm --parallel
```

For RISC-V use an RV64GC Linux toolchain and `-DXXH3_REQUIRE_BACKEND=RVV`.
`XXH3_REQUIRE_BACKEND` is a build-time check only. To run tests, use real
hardware or configure `CMAKE_CROSSCOMPILING_EMULATOR` in the toolchain file
with an appropriate QEMU user-mode binary, CPU/vector-length options and
sysroot. The CMake build registers separate backend regression and direct-kernel
tests. A forced test backend still checks runtime capability and is skipped
(CTest status 77) when unavailable. A skipped backend is **not** validated.
For SVE2, run multiple vector lengths including 128, 256, 384, 512, and a width
larger than 512 bits. For RVV, run at VLEN 128, 256, 512 and >=1024 where supported.
Also run on CPUs/emulator configurations lacking the wider ISA to check fallback
with the same binary. Do not enable the upstream reference tests for cross builds
unless target-ABI xxHash headers and library are installed in the sysroot.

Native differential verification:

```sh
cmake -S . -B build-reference -DCMAKE_BUILD_TYPE=Release -DXXH3_REFERENCE_TEST=ON
cmake --build build-reference --parallel
ctest --test-dir build-reference --output-on-failure
```

Standalone tests use 364 upstream-derived reference vectors and 216,090
paired digest comparisons per backend. Direct kernel tests independently
compute expected accumulator and secret values for 12,000 cases per SIMD
backend. Optional reference tests compare one-shot and streaming digests,
seeded and custom-secret operation, unaligned/overlapping data and secret,
canonical serialization and seed-derived secrets against installed xxHash.
See `doc/validation.md` for the actual executions, not just test intentions.

## Benchmark

The automatically selected backend can be benchmarked with:

```sh
./build/xxh3_benchmark
```

When tests and benchmarks are enabled, the build also provides
`xxh3_benchmark_scalar` and `xxh3_benchmark_<backend>` for compiled SIMD
backends. The latter will use scalar if the requested ISA is not available;
always check the backend printed by the program. The benchmark measures
process CPU time using `clock()` and reports the median of three trials,
with separate one-shot and 4 KiB streaming measurements. It repeatedly hashes
in-memory data, so its reported throughput is not a storage or memory-bandwidth
benchmark. Results are not committed; run the benchmark to produce them.

## Files

- `inc/libxxh3/xxh3.h`, `src/xxh3_core.c`: public API and ISO C23 scalar algorithm.
- `src/xxh3_dispatch.c`, `src/xxh3_dispatch.h`: private dispatch contract.
- `src/{x86,arm,riscv}/*_xxh3.c`: six independent SIMD backends.
- `CMakeLists.txt`, `cmake/libxxh3Config.cmake.in`: build/install configuration.
- `example/example_main.c`, `bench/bench_main.c`: standalone example and benchmark.
- `test/regression_main.c`, `test/golden_vectors.inc`, `test/kernel_main.c`,
  `test/reference_main.c`: tests.
- `doc/validation.md`: actual results and limitations.

## Technical references

- xxHash format specification: https://github.com/Cyan4973/xxHash/blob/dev/doc/xxhash_spec.md
- GCC x86 CPU built-ins: https://gcc.gnu.org/onlinedocs/gcc/x86-Built-in-Functions.html
- Linux AArch64 ELF hardware capabilities: https://www.kernel.org/doc/html/latest/arch/arm64/elf_hwcaps.html
- Linux RISC-V vector availability: https://www.kernel.org/doc/html/v6.6/riscv/vector.html
- RISC-V vector intrinsic specification: https://docs.riscv.org/reference/vector-c-intrinsics/v1.0/rvv-intrinsic-spec.html
- Arm ACLE: https://arm-software.github.io/acle/main/acle.html
- Clang C23 status: https://clang.llvm.org/c_status.html

The package does not bundle the upstream xxHash library. Its algorithm name,
format constants and test-vector provenance are acknowledged above. No new
license for the delivered source has been chosen on the user's behalf.
