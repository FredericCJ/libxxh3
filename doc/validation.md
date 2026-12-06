# Validation

This page describes how libxxh3 is shown to compute the XXH3 hashes of the
xxHash specification v0.2.0. It covers every configuration and processor that
the project supports. Each CI run repeats the whole validation (see
[CI/CD](ci_cd.md)).

## Test programs

| Test | Program | What it shows |
| --- | --- | --- |
| `api` | `test/api_main.c` | Every status code of every function. Rejected cases: `NULL` pointers (length 0 and greater than 0), short secrets, uninitialized and corrupted streams, invalid enumeration values. A rejected call leaves its outputs unchanged. |
| `kernel` | `test/kernel_main.c` | Each compiled kernel matches an independent scalar oracle on 12,000 random cases. The cases vary the initial accumulators, stripe indices, secret sizes (136 to 513 octets), stripe counts (0 to 129), last stripes and alignments. Guard octets around the outputs detect stray writes. |
| `regression.auto` | `test/regression_main.c` | 364 golden vectors from xxHash 0.8.3 (64-bit and 128-bit, default, seeded and custom-secret variants). Each is checked one-shot, from an exact-size heap copy, and streamed in chunks of 1, 3, 63, 64, 65, 239, 240, 241, 1024 and 4096 octets, and as a first piece of 1, 17 or 64 octets followed by 4096-octet chunks, with intermediate digests and stream copies. Canonical forms and secret derivation are checked too. |
| `regression.shared` | same | The same vectors through the shared library. |
| `regression.<kernel>` | same | The same vectors with the kernel pinned (`scalar`, `sse2`, `avx2`, `avx512`, `neon`, `sve2`, `rvv`). A kernel that does not run is skipped, unless `XXH3_TEST_REQUIRE_BACKENDS` requires it. |
| `reference.*` | `test/reference_main.c` | Differential test against the installed libxxhash, per kernel. It covers every length up to 4096 octets, random lengths up to 1 MiB, every streaming mode with random chunks, and 1,024 derived secrets. |
| `vector_drift` | `test/tools/gen_vectors_main.c` | Regenerates `test/golden_vectors.c` with libxxhash and compares it with the committed file. |
| `example` | `example/example_main.c` | The documented usage, with known results. |

`test/golden_vectors.c` is committed as a frozen oracle: it does not change
when libxxh3 changes. Its generator is committed too, and the `vector_drift`
test shows that the oracle still matches the reference implementation.

## Configurations

| Aspect | Configurations tested |
| --- | --- |
| Compilers | GCC 15, Clang 21 (and GCC 16 for RV64) |
| Language | ISO C23, with `-pedantic-errors` when SIMD is disabled |
| 128-bit product | `unsigned _BitInt(128)`, and 32-bit limbs (`limb`, `i686-limb`) |
| Byte order | Little-endian, and big-endian s390x |
| Word size | 64-bit, and 32-bit i686 |
| Libraries | Static and shared, and both installed packages through CMake and pkg-config |
| Memory errors | AddressSanitizer with leak detection, UndefinedBehaviorSanitizer, Valgrind memcheck |
| Coverage | At least 95 % of the lines of the portable code |

## Kernels and processors

| Kernel | Hardware in CI | Emulation in CI |
| --- | --- | --- |
| scalar | All jobs | All emulated jobs |
| SSE2 | x86-64 runners | QEMU `Nehalem` (no AVX) |
| AVX2 | x86-64 runners | QEMU `Haswell-noTSX` (no AVX-512) |
| AVX-512 | x86-64 runners that have it | Intel SDE `-skx` and `-spr` |
| NEON | arm64 runners | QEMU `max,sve=off` |
| SVE2 | arm64 runners that have it | QEMU with vector lengths of 128, 256, 384, 512 and 2048 bits |
| RVV | None | QEMU with VLEN 128, 256, 512 and 1024, and without the V extension |

Each emulated job requires its kernel to run, so a failure to select it fails
the job. The automatic selection is tested too: `regression.auto` requires the
library to select the most preferred kernel that the processor supports. For
example, it must select AVX2 on an emulated processor without AVX-512, and the
scalar kernel on RV64 without the V extension.

## Checks of the checks

The static checks of the sources are tested too. Each gate of the CI
(compiler warnings, clang-format, the BARR-C:2018 checker, clang-tidy,
cppcheck with the MISRA addon, Doxygen and the commit message checker) must
reject a fixture with seeded faults, with exactly the expected diagnostics,
and accept a compliant twin. The "Gate tests" section of
[CI/CD](ci_cd.md) lists them.

The build is tested as well. The version header is generated, so the tests
of the tooling change each of its inputs, delete it, and check that the
build regenerates it, recompiles what includes it, and then has nothing to
do. Every release asset must carry the same full version
(`tools/check_dist.py`), and every exported function the symbol version of
its node in `src/libxxh3.map` (`tools/check_symbols.py`).

## Limits

- No RISC-V hardware is used: the RVV kernel is validated under QEMU only.
- GitHub's x86-64 runners vary in model. The AVX-512 kernel always runs under
  Intel SDE, and on real hardware only when the runner supports it.
- Only Linux is tested. The AArch64 and RISC-V kernels are built only for
  Linux, because their CPU queries use its interfaces (`getauxval`, `prctl`).
- Performance is measured but not validated: the benchmark job is
  informational.
