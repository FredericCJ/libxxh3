# CI/CD

All builds run in GitHub Actions. Three workflows cover the testing, build,
documentation and release pipelines:

| Pipeline | Workflow | Trigger |
| --- | --- | --- |
| Testing and build | `.github/workflows/ci.yml` | Push to `main` or `release/**`, pull request, manual, and called by the release |
| Documentation | `ci.yml` job `docs` (gate), then `.github/workflows/docs.yml` (publication) | `docs.yml` runs after a successful CI run on a push to `main`, or manually |
| Release | `.github/workflows/release.yml` | Push of a version tag `vX.Y.Z` or `vX.Y.Z-rc.N` |

## Principles

- **The same commands everywhere.** Each job runs `ci/run_job.sh JOB` in an
  `ubuntu:26.04` container. `ci/install_deps.sh` installs exactly the
  packages the job needs. `ci/run_local.sh` runs the same script in the
  development image, built from `ci/docker/Dockerfile`, so a job that passes
  locally passes in CI.
- **The build is described once.** Every configuration is a CMake preset, and
  each job runs a workflow preset (`cmake --workflow --preset ci-NAME`) that
  configures, builds and tests.
- **Release what was tested.** The release workflow calls the CI workflow. It
  then publishes the packages and documentation that this CI run built and
  tested; nothing is rebuilt.
- **Least privilege.** Workflows default to read-only contents. Only the
  release job may write a release, and only the Pages job may deploy. Every
  third-party action is pinned to a full commit SHA, with its version in a
  comment. Checkouts keep no credentials.
- **One required check.** The `CI result` job (`ci-ok`) succeeds only when
  every other required job succeeds. A repository ruleset requires that
  single check, so the job matrix can change without changing the rules.

## CI workflow

| Job | Runner | What it checks |
| --- | --- | --- |
| Conformance | x86-64 | Conventional Commits and the SSH signature of every new commit (`tools/check_commits.py --signatures`); clang-format; BARR-C:2018 rules (`tools/check_style.py`); changelog format |
| Static analysis | x86-64 | clang-tidy, and cppcheck with the MISRA addon, on x86-64, AArch64 and RV64 builds |
| `gcc-release`, `clang-release` | x86-64 | Release builds and all tests with each compiler |
| `limb` | x86-64 | The 32-bit limb multiplication that replaces `unsigned _BitInt(128)` |
| `scalar-gcc`, `scalar-clang` | x86-64 | SIMD disabled, `-pedantic-errors`: the strictly conforming C23 subset |
| `asan-gcc`, `asan-clang` | x86-64 | AddressSanitizer and UndefinedBehaviorSanitizer |
| `valgrind` | x86-64 | Valgrind memcheck on every test |
| `reference` | x86-64 | Differential test against libxxhash, for each kernel; the committed golden vectors are regenerated and compared |
| `coverage` | x86-64 | Line coverage of at least 95 %; the report is kept as an artifact |
| `analyzer` | x86-64 | GCC static analyzer |
| `x86-sse2`, `x86-avx2` | x86-64 | QEMU CPU models `Nehalem` and `Haswell-noTSX`: the SSE2 and AVX2 kernels are required to run |
| `x86-avx512-skx`, `x86-avx512-spr` | x86-64 | Intel SDE Skylake-SP and Sapphire Rapids models: the AVX-512 kernel is required to run |
| `i686-gcc`, `i686-limb` | x86-64 | 32-bit x86 under QEMU |
| `s390x-clang` | x86-64 | Big-endian s390x under QEMU |
| `aarch64-gcc`, `aarch64-clang` | x86-64 | QEMU: NEON alone, then SVE2 with vector lengths of 128, 256, 384, 512 and 2048 bits |
| `riscv64-clang`, `riscv64-gcc` | x86-64 | QEMU: without the V extension, then RVV with VLEN 128, 256, 512 and 1024 |
| arm64 jobs | arm64 | Native AArch64: release builds with both compilers, sanitizers and the differential test |
| Documentation | x86-64 | Doxygen with warnings as errors; the HTML is kept as an artifact |
| Package | x86-64, arm64, x86-64 | Release builds that require every kernel of their architecture (x86-64, AArch64, RV64 cross-compiled). The tests run, then the archive is checked: exported symbols, and the example built against the installed CMake package and pkg-config file |
| Benchmark | x86-64 | On pushes to `main` only, informational |
| CI result | x86-64 | Aggregates the required jobs |

Emulated jobs set `XXH3_TEST_REQUIRE_BACKENDS`, so a test fails instead of
being skipped when the expected kernel does not run.

## Documentation workflow

The CI `docs` job builds the HTML documentation on every change. Any Doxygen
warning fails the job. After a successful CI run on a push to `main`,
`docs.yml` rebuilds the documentation of that exact commit and deploys it to
GitHub Pages. Releases also attach the documentation as an archive.

## Release workflow

`tools/release.py` prepares a release: it bumps the version, rolls the
changelog, and creates a signed commit and a signed annotated tag. Pushing the
tag starts `release.yml`:

1. **Verify** (`tools/check_release.py`). The tag must:
   - be a SemVer version;
   - match the header version;
   - have a changelog section;
   - carry a valid signature, and point to a commit with a valid signature,
     both by a key of `.github/allowed_signers`;
   - point to a commit of `main` or of `release/X.Y`.
2. **CI**: the whole CI workflow runs on the tagged commit.
3. **Publish** (needs both). The release carries:
   - the three packages built by CI;
   - the documentation archive and the source archive (`git archive`);
   - `SHA256SUMS`;
   - build-provenance attestations for every archive.

   Its notes are the changelog section. Versions with a pre-release suffix
   are marked as pre-releases.

| Asset | Content |
| --- | --- |
| `libxxh3-X.Y.Z-linux-x86_64.tar.gz` | Static and shared libraries (SSE2, AVX2 and AVX-512 kernels), headers, CMake package, pkg-config file, license and changelog |
| `libxxh3-X.Y.Z-linux-aarch64.tar.gz` | The same for AArch64 (NEON and SVE2 kernels) |
| `libxxh3-X.Y.Z-linux-riscv64.tar.gz` | The same for RISC-V 64 (RVV kernel) |
| `libxxh3-X.Y.Z-docs-html.tar.gz` | HTML documentation |
| `libxxh3-X.Y.Z-src.tar.gz` | Sources at the tag |
| `SHA256SUMS` | SHA-256 sums of the archives |

To check a downloaded archive:

```sh
sha256sum --check --ignore-missing SHA256SUMS
gh attestation verify libxxh3-X.Y.Z-linux-x86_64.tar.gz --repo FredericCJ/libxxh3
```

## Maintenance

- **Action versions.** The pinned actions are updated by hand: resolve the new
  tag to its commit SHA, and update the SHA and the version comment together.
- **Toolchains.** They come from the Ubuntu 26.04 archive: GCC 15 and 16 cross
  compilers, Clang 21, QEMU 10, Doxygen and cppcheck. Intel SDE is downloaded
  by `ci/install_sde.sh`, which checks its SHA-256 sum.
- **Runtime.** A complete CI run takes about 30 jobs. They run in parallel on
  standard GitHub-hosted runners, which are free for public repositories.
