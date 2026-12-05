# Validation report — XXH3 C23 1.2.0

## Environment

Native host: Linux x86-64, AMD EPYC 9V74 (virtualized), GCC 14.2.0,
CMake 3.31.6, installed upstream xxHash 0.8.3. GCC's C23 mode is available
as `-std=c23` or `-std=c2x`; CMake selected the latter. Native hardware
supports SSE2, AVX2 and AVX-512F. Clang 17.0.0 is available as a cross-target
compiler with intrinsic headers, but there is no target Linux sysroot or
QEMU executable. No new external runtime dependency is included.

## Executed tests

| Configuration | CTest result |
| --- | --- |
| Release `-O3 -Werror`, upstream differential enabled | 15/15 passed |
| Release, forced 32-bit limb multiplication, upstream differential enabled | 15/15 passed |
| ISO C23 scalar-only `-O3 -pedantic-errors -Werror`, upstream differential enabled | 2/2 passed |
| Debug `-O0 -Werror` | 9/9 passed |
| Debug `-O1`, ASan/UBSan, `-Werror` | 9/9 passed |
| Manual `cc -std=c23 -pedantic-errors -O3` scalar example | Passed |
| Static install and independent `find_package` consumer | Built and executed |
| Shared install and independent `find_package` consumer | Built and executed |

Each release differential-enabled build exercises automatic selection,
scalar-only dispatch, simulated fallback with every compiled SIMD object
linked, and each forced runtime-checked SSE2/AVX2/AVX-512 backend. Every
standalone regression checks 364 reference vectors and 216,090 paired digest
comparisons (both output widths). Each direct SIMD kernel test checks 12,000
randomized starting accumulator states, nonzero stripe indices, secret lengths
136–513, 0–129 regular stripes, optional final stripes, unaligned pointers and
seed derivation with output guard bytes. Each upstream differential run checks
19,884 one-shot pairs, 42,241 streaming checkpoints and 1,024 seed-derived
secrets. No mismatch was observed. Sanitizer leak detection was disabled in
the test environment; AddressSanitizer and UndefinedBehaviorSanitizer ran.

Disassembly of GCC's optimized baseline core, dispatcher, and SSE2 object
contained no AVX-family mnemonics or YMM/ZMM register operands. Both higher-ISA
objects are built separately with `-fno-lto`. This is a native disassembly
check, not a proof for every toolchain/flag combination.

## Cross-target kernel compilation (not execution)

The actual NEON, SVE2, RVV source files compiled successfully to target ELF
relocatable objects under Clang 17 with `-std=c2x -ffreestanding -O3 -Wall
-Wextra -Wpedantic -Wconversion -Wshadow -Werror`. These files do not require
`constexpr`, which Clang 17 lacks. A temporary declaration-only `string.h`
for `memcpy` was used for the NEON kernel because there is no target libc
sysroot. SVE2 and RVV use no libc functions. The temporary header was not
included in the delivered library. Compiler targets and flags:

| Backend | Clang target | `-march` | Result |
| --- | --- | --- | --- |
| NEON | aarch64-none-elf | armv8-a+simd | Compiled; not run |
| SVE2 | aarch64-none-elf | armv8-a+sve2 | Compiled; not run |
| RVV | riscv64-none-elf | rv64gcv | Compiled; not run |

Disassembly inspection found SVE2 `umullb`, `tbl`, predicated byte loads and
stores; RVV `vsetvli`, byte vector loads/stores, vector integer arithmetic
and gathers. These checks confirm the intrinsic source is accepted and
vector instructions are emitted. They do not validate target runtime
feature detection, ELF linking/loading, or numerical correctness on a target
CPU. Complete Linux CMake builds and tests on AArch64 and RV64 remain required.
In particular, validate SVE2 and RVV with several vector lengths and fallback
on CPUs without SVE2 or V respectively.

## Throughput

`benchmark_results.csv` contains the exact native benchmark results in GB/s
(10^9 input bytes per process CPU second), median of three trials. The 1 MiB
results: scalar 2.385, SSE2 18.236, AVX2 53.709, AVX-512 56.656 for one-shot
hashing; scalar 2.385, SSE2 19.218, AVX2 41.996, AVX-512 47.393 for streaming.
These are not comparisons with upstream's optimized SIMD code, and the scalar
baseline emphasizes portable octet reconstruction. The widest ISA was not
fastest at every length. No Arm or RVV performance claim is made.

## Remaining limitations

- Real CPU feature-negative x86 runs were unavailable; fallback was simulated
  with a test-only selection filter. It did not bypass capability checks.
- ARM/RISC-V kernels were compile-checked only. Their Linux dispatch and full
  target integration, including RISC-V ELF architecture attributes, are untested.
- No new ILP32, LLP64, big-endian, or non-eight-bit-byte execution validation.
- Complete Clang C23 library build is unverified; compiler support for
  `_BitInt`, `constexpr`, etc. is explicitly probed at configure time.
- The public type uses C23 `_BitInt`; compiler/ABI compatibility of installed
  binaries across different toolchains is not guaranteed.
- The automatic policy selects the preferred ISA, not a measured optimum on
  every microarchitecture. Individual backends can be disabled by CMake.
- API preconditions and the noncryptographic nature of XXH3 remain unchanged.
