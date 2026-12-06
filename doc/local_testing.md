# Local testing

Every CI job can run on a workstation, with the same tools and the same
commands as in GitHub Actions.

## With Docker (recommended)

Requirements: Docker, and an x86-64 host for the x86 emulation jobs.

```sh
ci/run_local.sh style tooling lint        # conformance and static analysis
ci/run_local.sh gcc-release asan-clang    # some test jobs
ci/run_local.sh aarch64-gcc riscv64-clang # emulated AArch64 and RV64
ci/run_local.sh package-x86_64            # release archive and its checks
ci/run_local.sh abi-x86_64                # compatibility with the last release
ci/run_local.sh all                       # everything an x86-64 host can run
```

The first run builds the image `libxxh3-ci:HASH` from
`ci/docker/Dockerfile`, where HASH derives from the files it is built from.
The image has the base image and the Ubuntu package snapshot of CI (see
[reproducible builds](reproducibility.md)), and contains:
- the toolchains;
- the QEMU user-mode emulators;
- Intel SDE;
- Doxygen and the analyzers.

A change to the Dockerfile, to `ci/apt-snapshot.txt` or to a script that
the image runs changes HASH, so the next run builds a new image. Remove the
old ones with `docker image ls libxxh3-ci` and `docker image rm`.

The sources are mounted read-only. Build trees go to `build/` in the
repository, or to the directory given with `-b`.

A job name is either:
- one of `style`, `tooling`, `dockerfile`, `lint`, `cmake-minimum`,
  `package-x86_64`,
  `package-aarch64`, `package-riscv64`, `reproducible-x86_64`,
  `reproducible-aarch64`, `reproducible-riscv64`, `abi-x86_64`,
  `abi-aarch64`, `abi-riscv64`, `upstream-oracle` and `sbom` (see
  `ci/run_job.sh`);
- a CMake workflow preset without its `ci-` prefix.

`reproducible-ARCH` compares its rebuild with the archives that
`package-ARCH`, and on x86-64 `docs`, left in `build/packages/`, so run
those first: `ci/run_local.sh package-x86_64 docs reproducible-x86_64`. It
rebuilds the committed sources (`HEAD`), so commit your changes first.
`package-aarch64`, `reproducible-aarch64` and `abi-aarch64` need an
AArch64 host. `sbom` inventories every archive of a release, so it needs
the three packages and the `docs` archives in `build/packages/`, and the
evidence of the package jobs in `build/validation/`: build the AArch64
package on an AArch64 host, or take the `package-*` and
`validation-package-*` artifacts of a CI run. The `abi-*` jobs
need the release tags in the clone. `dockerfile` runs on the host,
because it needs Docker. `tooling` downloads its pinned tools into
`build/tooling` on its first run. `reference` and `lint` download the pinned
xxHash tarball, the test oracle, into their build trees when they first
configure; without a network, configure them with
`-DXXH3_ORACLE_ARCHIVE=<copy of the tarball>` (see
[validation](validation.md)).

## Without Docker

The presets work directly with CMake 3.30 or later, Ninja and the tools that
`ci/install_deps.sh` lists for each profile. They require the header tests
in C++26, which CMake knows from 3.30 on; with CMake 3.25 to 3.29, use the
`cmake-minimum` preset, or configure without a preset, which tests the C++
standards that CMake and the compiler both know:

```sh
cmake --list-presets=all                  # every preset
cmake --workflow --preset ci-gcc-release  # configure, build, test
cmake --preset dev && cmake --build --preset dev && ctest --preset dev
```

The tests and the examples include C++ consumers, so a top-level build
needs a C++17 compiler as well (G++ 15 or Clang++ 21 in the presets).
`-DXXH3_BUILD_CXX=OFF` leaves them out, and `ctest -L cxx` runs the C++
tests.
`XXH3_CXX_STANDARDS` selects the C++ standards of the header tests; empty,
it takes those of 17, 20, 23 and 26 that the compiler supports.

Some useful presets:

| Preset | Purpose |
| --- | --- |
| `dev` | Debug build with the benchmarks, for development |
| `asan-gcc`, `asan-clang` | AddressSanitizer and UndefinedBehaviorSanitizer |
| `coverage` | Coverage instrumentation; the `coverage-report` build preset writes the HTML report to `build/coverage/coverage/` |
| `docs` | HTML documentation in `build/docs/doc/html/`, with the `docs-html` build preset |
| `lint` | The analysis database of the lint job. With `docs`, its test preset (`lint-gates`, `docs-gates`) runs the gate tests of `test/gates/` |
| `bench` | Benchmarks; the `bench-run` build preset prints the throughput table |
| `x86-avx512-skx` | AVX-512 under Intel SDE (`sde64` on `PATH`) |
| `aarch64-gcc`, `riscv64-clang` | Cross builds that run under QEMU. The test presets select the emulated CPU, for example `ctest --preset aarch64-gcc-sve256` |

## Emulated processors

| Target | Emulator | CPU models used |
| --- | --- | --- |
| x86-64 SSE2, AVX2 | `qemu-x86_64` | `Nehalem`, `Haswell-noTSX` |
| x86-64 AVX-512 | Intel SDE `sde64` | `-skx` (Skylake-SP), `-spr` (Sapphire Rapids) |
| AArch64 | `qemu-aarch64` | `max,sve=off` (NEON), `max,sve-default-vector-length=16/32/48/64/256` |
| RISC-V 64 | `qemu-riscv64` | `max,v=false`, `max,vlen=128/256/512/1024` |
| s390x, i686 | `qemu-s390x`, `qemu-i386` | Default |

Each test job leaves the evidence of its runs in
`build/validation/JOB-MACHINE.json`. To render them as one table:

```sh
python3 tools/validation_report.py render --output validation.md \
    build/validation/*.json
```

The cross toolchain files pass `QEMU_CPU` to QEMU through the environment.
The test presets set it, together with `XXH3_TEST_REQUIRE_BACKENDS`, so that
a test fails instead of being skipped when the expected kernel does not
run.

## Hooks

Enable the repository hooks once per clone:

```sh
git config core.hooksPath .githooks
```

- `pre-commit` checks the staged C files with clang-format and
  `tools/check_style.py`, rejects whitespace errors, and checks the
  changelog when it is staged.
- `commit-msg` checks the Conventional Commits format.
