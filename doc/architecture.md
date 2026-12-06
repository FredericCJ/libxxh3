# Architecture

## Modules

Each module is a `.c` file with a header of the same name (BARR-C:2018 rule
4.2.a). The public headers are installed under `include/libxxh3/`. The other
headers are private to `src/`. The public header `libxxh3/xxh3_version.h`
has no source file: CMake generates it (see "Build structure").

| Module | Visibility | Language | Role |
| --- | --- | --- | --- |
| `xxh3` | Public | ISO C23 | One-shot hashes, secret derivation, canonical forms, status names, version queries. Validates every argument. |
| `xxh3_stream` | Public | ISO C23 | Streaming state: buffering, digests that leave the state unchanged. Validates the state before each use. |
| `xxh3_backend` | Public | ISO C23 | Kernel names, the kernels compiled in, and the selection policy. |
| `xxh3_core` | Private | ISO C23 | The algorithm: short (0 to 16 octets), medium (17 to 240 octets) and long inputs, final mixing, the default secret and secret derivation. |
| `xxh3_dispatch` | Private | ISO C23 | Routes the stripe accumulation of long inputs to the active kernel, by direct calls. |
| `scalar_xxh3` | Private | ISO C23 | Portable kernel of the long-input loop, always built. |
| `xxh3_cpu` | Private | C23 with extensions (DEV-02) | Queries the processor and the operating system. |
| `x86/sse2_xxh3`, `x86/avx2_xxh3`, `x86/avx512_xxh3` | Private | C23 with intrinsics (DEV-02) | x86-64 kernels. |
| `arm/neon_xxh3`, `arm/sve2_xxh3` | Private | C23 with intrinsics (DEV-02) | AArch64 kernels. SVE2 adapts to any vector length. |
| `riscv/rvv_xxh3` | Private | C23 with intrinsics (DEV-02) | RISC-V 64 kernel. RVV adapts to any vector length. |

When the build disables SIMD (`XXH3_ENABLE_SIMD=OFF`), the library consists
only of the ISO C23 modules. It then uses no operating-system interface and no
language extension.

## Call path

```
xxh3.c / xxh3_stream.c        validation, status codes, stream buffering
        |
        v
xxh3_core.c                   short, medium, long inputs; final mixing
        |
        |  stripes of long inputs,  <---  xxh3_backend.c --> xxh3_cpu.c
        |  with the kernel to run         (which kernel?)    (CPU and OS
        v                                                     queries)
xxh3_dispatch.c                one switch
        |  direct call
        v
scalar | sse2 | avx2 | avx512 | neon | sve2 | rvv
```

`xxh3_stream.c` also passes the stripes of long streams to
`xxh3_dispatch.c` directly, after selecting the kernel the same way.

The generated documentation of `src/xxh3_dispatch.c` renders the same path from
`doc/diagrams/dispatch.dot`.

The kernels implement only the stripe accumulation and scrambling of long
inputs: the part of the algorithm that dominates the run time. Everything
else is shared portable code, so every kernel produces the same results as
the scalar one.

## Kernel selection

`xxh3_backend_active()` picks the first available kernel in this order:
AVX-512, AVX2, SSE2, SVE2, NEON, RVV. If none is available, it falls back to
the scalar kernel. A kernel is available when it is compiled in and both the
processor and the operating system support it.

| Kernel | Requirement checked at run time |
| --- | --- |
| SSE2, AVX2, AVX-512 | `__builtin_cpu_supports`, which also checks that the operating system saves the vector registers |
| NEON | `HWCAP_ASIMD` in the auxiliary vector (`getauxval`) |
| SVE2 | `HWCAP_SVE` and `HWCAP2_SVE2` |
| RVV | The V bit of `AT_HWCAP`, and a vector policy that `prctl` does not report as disabled |

The kernel is selected again each time the library needs one. A call that
processes stripes selects it once and passes it to the dispatcher. The
selection happens:
- once per one-shot hash of a long input (more than 240 octets);
- once per stream update that consumes stripes (twice for the update that
  moves a stream past 240 octets);
- once per digest of a long stream;
- once per secret derivation: `xxh3_derive_secret()`, the initialization of
  a stream with a nonzero seed, and the one-shot hash of a long input with a
  nonzero seed.

Nothing is cached, so the library has no mutable global state and needs no
synchronization. The query costs a few memory reads on x86-64 and AArch64,
and one system call on RISC-V; this is small next to hashing a long input.

Each streamed message also pays a fixed cost for the initialization, the
validation and the kernel queries. On an x86-64 desktop processor, streaming
a 241-octet message takes about 30 ns longer than hashing it in one call.
For short messages that are available in one piece, use the one-shot
functions.

Dispatch uses a `switch` with direct calls rather than function pointers, so
that static analysis can follow every call.

## Build structure

- `cmake/Xxh3Version.cmake` holds the version; CMake validates it before
  `project()`. The configuration generates `libxxh3/xxh3_version.h` in the
  build tree from `inc/libxxh3/xxh3_version.h.in`, because the kernel probes
  compile the public headers. A custom command, whose inputs are the version
  source, the template and the generator script, regenerates the header in
  any build that finds it missing or older than one of them. Every library
  target depends on it.
- Each kernel is an object library compiled with its own instruction-set
  options. Everything else is compiled for the baseline of the
  architecture.
- Link-time optimization is disabled for the kernels, so that no vector
  instruction can migrate into baseline code.
- The CMake probe of each kernel compiles its source with its options. A kernel
  that the toolchain cannot build is left out, unless `XXH3_REQUIRE_BACKENDS`
  names it, in which case the configuration fails.
- The static and shared libraries are built from the same position-independent
  objects. The shared library exports exactly the 26 functions of the public
  interface, through the version script `src/libxxh3.map`: 25 in node
  `LIBXXH3_1.0` and `xxh3_version_string` in node `LIBXXH3_1.1`. Its SONAME
  is `libxxh3.so.1`.
- The tests link test-only libraries (`xxh3_forced_<kernel>`) that pin one
  kernel, so that each kernel runs the golden vectors and the differential
  test.

## Language boundary

The library is C23 and only C23; C++ programs consume it through the same
headers.

- Each public header opens an `extern "C"` block after its includes and
  closes it before its include guard ends, so the functions keep their C
  names and calling convention when a C++ compiler reads the declarations.
- Before C++17, a public header stops with `#error`. From C++17, it
  includes `<cstdint>`, and `xxh3_u64_t` and `xxh3_u32_t` name
  `std::uint64_t` and `std::uint32_t`: C++ has no bit-precise integers. The
  C view is unchanged (deviation DEV-03 records why the two views have the
  same ABI, and how the tests show it).
- The library targets require `c_std_23` publicly and `cxx_std_17` for
  their consumers. CMake applies a compile feature only to the languages
  that a consumer has enabled, so a project that enables C++ alone links
  `libxxh3::xxh3` without a C compiler.
- There is no C++ wrapper: the types are plain structures and enumerations,
  so C++ code uses them as they are.
- `XXH3_BUILD_CXX` (on by default in a top-level build) enables C++ only to
  build the C++ tests and example; without it, the build needs no C++
  compiler.

## Data and errors

- The caller owns all state. A stream (`xxh3_stream_t`) is a complete type, so
  the caller can place it on the stack or in static storage (deviation DEV-05).
- Every function that can fail returns an `xxh3_status_t` marked
  `[[nodiscard]]`. Results go through output pointers, which are left
  unchanged on failure.
- Hash arithmetic is modulo 2^64. It uses `unsigned _BitInt(64)`, which C23
  guarantees on every conforming implementation. The 64×64→128-bit product
  uses `unsigned _BitInt(128)` when available, otherwise 32-bit limbs.
- Input octets are read one by one through `unsigned char` and assembled in
  little-endian order, as the specification requires. The portable code
  therefore never depends on the host byte order or alignment.
