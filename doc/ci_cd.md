# CI/CD

All builds run in GitHub Actions. Four workflows cover the testing, build,
documentation and release pipelines, and the lane that follows upstream
xxHash:

| Pipeline | Workflow | Trigger |
| --- | --- | --- |
| Testing and build | `.github/workflows/ci.yml` | Push to `main` or `release/**`, pull request, manual, and called by the release |
| Documentation | `ci.yml` job `docs` (gate), then `.github/workflows/docs.yml` (publication) | `docs.yml` runs after a successful CI run on a push to `main`, after a successful release, or manually on `main` |
| Release | `.github/workflows/release.yml` | Push of a version tag `vX.Y.Z` or `vX.Y.Z-rc.N` |
| Upstream | `.github/workflows/upstream.yml` | Every Monday, or manually; it does not gate changes |
| Metrics | `.github/workflows/metrics.yml` | The first day of each month, or manually; it does not gate changes |

## Principles

- **The same commands everywhere.** Each job runs `ci/run_job.sh JOB` in an
  `ubuntu:26.04` container; only the Dockerfile check runs on the runner
  itself, because it needs a Docker daemon. `ci/install_deps.sh` installs
  exactly the packages the job needs. `ci/run_local.sh` runs the same script in the
  development image, built from `ci/docker/Dockerfile`, so a job that passes
  locally passes in CI.
- **Pinned inputs.** The image is pinned by digest, and the packages come
  from a fixed snapshot of the Ubuntu archive, so a job installs the same
  tools whenever it runs. A weekly lane runs on the rolling inputs instead.
  See [reproducible builds](reproducibility.md).
- **The build is described once.** Every configuration is a CMake preset, and
  each job runs a workflow preset (`cmake --workflow --preset ci-NAME`) that
  configures, builds and tests.
- **Release what was tested.** The release workflow calls the CI workflow. It
  then publishes the archives that this CI run built and tested: the
  packages, the documentation and the sources. Nothing is built at
  publication, and CI has rebuilt each archive identically on another
  runner.
- **Least privilege.** Workflows default to read-only contents. Only the
  release job may write a release, and only the Pages job may deploy. Every
  third-party action is pinned to a full commit SHA, with its version in a
  comment. Checkouts keep no credentials.
- **One required check.** The `CI result` job (`ci-ok`) succeeds only when
  every other required job succeeds. A repository ruleset requires that
  single check, so the job matrix can change without changing the rules.
  `tools/tests/test_ci_workflow.py` checks that it needs every job except
  the benchmark, that it runs when a needed job fails, and that it rejects
  `failure`, `cancelled`, `skipped` and an empty result list.
- **The tooling is code.** The scripts, workflows, Dockerfile, CMake files
  and Python tools are linted and tested like the library, with pinned
  tools (see "Tooling checks" below).

## CI workflow

| Job | Runner | What it checks |
| --- | --- | --- |
| Conformance | x86-64 | Conventional Commits and the SSH signature of every new commit (`tools/check_commits.py --signatures`); clang-format; BARR-C:2018 rules (`tools/check_style.py`); changelog format |
| Tooling | x86-64 | Shell scripts, workflows, Dockerfile, CMake files and Python tools (see "Tooling checks" below) |
| Dockerfile | x86-64 runner | BuildKit checks of `ci/docker/Dockerfile` (`docker build --check`) |
| Static analysis | x86-64 | clang-tidy, and cppcheck with the MISRA addon, on x86-64, AArch64 and RV64 builds; the gate tests of the analysis tools (see "Gate tests" below) |
| `gcc-release`, `clang-release` | x86-64 | Release builds and all tests with each compiler, including the C++ consumer tests in C++17 to C++26 |
| `cmake-minimum` | x86-64 | The GCC release build and its tests with CMake 3.25, the oldest version that `CMakeLists.txt` accepts, pinned in `ci/cmake.lock`. CMake 3.25 knows C++ standards up to C++23, so the header tests stop there. Then `ninja -t missingdeps` checks that every use of a generated file depends on the rule that generates it |
| `limb` | x86-64 | The 32-bit limb multiplication that replaces `unsigned _BitInt(128)`; the C++ tests use Clang++ against the GCC library |
| `scalar-gcc`, `scalar-clang` | x86-64 | SIMD disabled, `-pedantic-errors`: the strictly conforming C23 subset; in `scalar-clang`, the C++ tests use G++ against the Clang library |
| `asan-gcc`, `asan-clang` | x86-64 | AddressSanitizer and UndefinedBehaviorSanitizer |
| `valgrind` | x86-64 | Valgrind memcheck on every test |
| `reference` | x86-64 | Differential test against xxHash 0.8.3, built from pinned sources (see [validation](validation.md)), for each kernel; the committed golden vectors are regenerated and compared |
| `coverage` | x86-64 | Line coverage of at least 95 %; the report is kept as an artifact |
| `analyzer` | x86-64 | GCC static analyzer |
| `x86-sse2`, `x86-avx2` | x86-64 | QEMU CPU models `Nehalem` and `Haswell-noTSX`: the SSE2 and AVX2 kernels are required to run |
| `x86-avx512-skx`, `x86-avx512-spr` | x86-64 | Intel SDE Skylake-SP and Sapphire Rapids models: the AVX-512 kernel is required to run |
| `i686-gcc`, `i686-limb` | x86-64 | 32-bit x86 under QEMU |
| `s390x-clang` | x86-64 | Big-endian s390x under QEMU |
| `aarch64-gcc`, `aarch64-clang` | x86-64 | QEMU: NEON alone, then SVE2 with vector lengths of 128, 256, 384, 512 and 2048 bits |
| `riscv64-clang`, `riscv64-gcc` | x86-64 | QEMU: without the V extension, then RVV with VLEN 128, 256, 512 and 1024 |
| arm64 jobs | arm64 | Native AArch64: release builds with both compilers, sanitizers and the differential test |
| Documentation | x86-64 | Doxygen with warnings as errors, and its gate test; the HTML is kept as an artifact. `tools/check_api_inventory.py` compares the API reference, from Doxygen's XML output, with the public headers and the version script: every public function, macro, type and enumerator must be documented in a group of the public interface, nothing else may be, and each function added after 1.0.0 must give the version of its node of the version script (`@since`). The job also writes the documentation and source archives of a release, and its compliance summary (`tools/compliance_summary.py`; `package-noarch`) |
| Package | x86-64, arm64, x86-64 | Release builds that require every kernel of their architecture (x86-64, AArch64, RV64 cross-compiled). The tests run, then the archive is normalized (`tools/repro_archive.py`) and checked: its name, root directory and version fields (`tools/check_dist.py`), exported symbols, and the C and C++ examples built against the installed CMake package and pkg-config file (natively with G++ and Clang++) |
| Reproducible | x86-64, arm64, x86-64 | Rebuilds the package of each architecture, and on x86-64 the documentation and source archives, on another runner, from a copy of the committed sources at another path, under another umask, time zone and locale. Each archive must be identical to the one of the package or documentation job; diffoscope explains a difference, kept as an artifact. See [reproducible builds](reproducibility.md) |
| SBOM | x86-64 | The SPDX 2.3 inventory of the archives of the package and documentation jobs (`tools/make_sbom.py`): every file of the sources and packages with its digests, the licenses of what ships, and, without a license claim, what built and tested it: the compilers and CMake from the evidence of each package job, Doxygen, the container image and the xxHash release of the reference tests. The SPDX project's validator (`pyspdxtools`, pinned in `tools/uv.lock`) must accept it, and `tools/check_dist.py` must find it true to the archives. It is kept as `package-sbom`, which the release publishes |
| ABI | x86-64, arm64, x86-64 | Binary compatibility with the latest stable release, on x86-64 and AArch64 natively and RV64 under QEMU (`ci/check_abi.sh`). `abidiff` compares the two shared libraries, built from source with debug information; an incompatible change fails without a MAJOR version. The release's own API test, regression test and example then run against the new library alone. The `abidiff` report is kept as an artifact. See [compatibility](compatibility.md) |
| Validation report | x86-64 | Renders the evidence that the test, arm64 and package jobs collected into one table: what ran where, which kernel each run selected and exercised, and the test counts. It fails when a test failed, when the jobs tested different commits, or when a compiled kernel was exercised by no run. The report goes to the run summary and to the `package-validation` artifact, as `libxxh3-X.Y.Z-validation.md`, which the release publishes. See [validation](validation.md) |
| Benchmark | x86-64 | On pushes to `main` only, informational |
| CI result | x86-64 | Aggregates the required jobs |

Emulated jobs set `XXH3_TEST_REQUIRE_BACKENDS`, so a test fails instead of
being skipped when the expected kernel does not run.

Every job that builds the tests also builds and runs the C++ consumer tests
(`cxx.*`, `example.cxx`). The cross-compiled jobs use the C++ compiler of
their toolchain file, so the C and C++ views of the headers are compared on
i686, s390x, AArch64 and RV64 as well as on x86-64.

### Tooling checks

`ci/run_job.sh tooling` checks everything that is not C:

| Files | Checks | Configuration |
| --- | --- | --- |
| Shell scripts, found by their `#!` line | shellcheck, which takes the dialect from that line; shfmt | `.editorconfig` (POSIX sh, 4 spaces, operators first) |
| Workflows | actionlint, which also runs shellcheck on every `run:` script; zizmor with its pedantic persona, and its online audits when a token is available | Inline `zizmor: ignore` comments, each with its reason |
| `ci/docker/Dockerfile` | hadolint; BuildKit checks in the Dockerfile job | |
| CMake files | gersemi | `.gersemirc` |
| `tools/*.py` | ruff (PEP 8, PEP 257, bugbear, the bandit rules for subprocess, input and temporary files, pylint, mccabe complexity at most 10), `ruff format`, `mypy --strict` and pytest | `tools/pyproject.toml` |

The tools are pinned. `ci/install_tools.sh` downloads the binaries listed in
`ci/tools.lock` and checks each one against its SHA-256 and its reported
version. The Python checkers are locked with their hashes in
`tools/uv.lock`, and `uv sync --locked` refuses a lock that no longer matches
`tools/pyproject.toml`. Both are installed under `build/tooling`, so the
sources stay read-only and a local run reuses them. The Python tools
themselves use the standard library only.

The pytest suite in `tools/tests/` covers the checkers and the release
script, `ci-ok`, the policy shared by all workflows (read-only default
permissions, timeouts, actions pinned to a commit, checkouts without
credentials) and the failure paths of the CI scripts. It also runs CMake
on the version source, to compare its grammar with that of
`tools/version_source.py`, and builds the library with GCC, to check that
the version header is regenerated after an input changes or the header is
deleted, and that a build with nothing to do does nothing. Its tests use
temporary repositories, throwaway SSH keys, and fake `gh` and `curl`
commands. They never use the network or the user's git configuration.

Three zizmor findings are accepted:

- `dangerous-triggers` on the `workflow_run` trigger of `docs.yml`. The job
  runs only after a successful CI run of a push to `main`, or a successful
  release, of this repository. It checks out `main`, never the code of the
  run that started it, writes no environment file, and does not run what it
  downloads.
- `self-repository` on the CI call in `release.yml`. A local reusable
  workflow is read from the commit that triggered the run, which is what the
  `$/` form also does. actionlint does not support that form yet.
- `unpinned-images` on the rolling lane of `upstream.yml`, which follows the
  `ubuntu:26.04` tag on purpose.

### Gate tests

A gate that reports nothing on the sources may be working, or may have
stopped checking: a tool missing from the image, a check turned off by a
configuration change, a file filter that no longer matches. The gate tests
tell the two apart. Each gate checks a fixture into which known faults are
seeded and must reject it with exactly the expected diagnostics. It must
also accept a compliant twin with none.

| Gate | Job | Tool, run as its job runs it | Seeded faults in `test/gates/` |
| --- | --- | --- | --- |
| `format` | Static analysis | `clang-format --dry-run -Werror` | `format_faults.c`: pointer spacing, brace placement, a space before a semicolon |
| `style` | Static analysis | `tools/check_style.py` | `style_faults.c`: a cast without a comment, `continue`, a tab |
| `warnings` | Static analysis | The compiler, with the options and warnings of the library | `warning_faults.c`: a cast that drops `const`, a signed value added to an unsigned `size_t` and to an `unsigned _BitInt(64)`, a function without a prototype |
| `tidy` | Static analysis | clang-tidy, with `.clang-tidy` and the options of the library | `tidy_faults.c`: a name in the wrong case, the same operand on both sides of `&&`, a loop body without braces |
| `misra` | Static analysis | cppcheck with the MISRA addon, through `tools/run_cppcheck.py`, together with the library sources and `caller_main.c` | `misra_faults.c`: MISRA C:2012 Rules 15.5, 15.6 and 17.8. `misra_bitint.c` records a limit: Rules 10.4 and 12.2 broken on `unsigned long long` operands are reported, and the same faults on `unsigned _BitInt(64)` operands are not, since cppcheck analyses no expression with a `_BitInt` operand |
| `docs` | Documentation | Doxygen, with the Doxyfile of the build | `doc_faults.h`: an undocumented parameter, a description of a parameter that does not exist, an undocumented function |
| `commit` | Static analysis | `tools/check_commits.py`, as the commit-msg hook runs it | `commit_faults.txt`: unknown type and scope, a final period, no blank line after the header, a malformed breaking-change footer |

The compliant twin is `compliant.h` and `compliant.c`, a module made from
`doc/templates/`, with `caller_main.c` and `compliant_commit.txt`. Every gate
that applies to a file runs on it.

The expected diagnostics are listed in `FIXTURE.expect`, one per line:
`ID @ TEXT` for a diagnostic about the line that contains TEXT, or `ID`
alone for one about the whole file, like a commit message problem.
`tools/check_gates.py GATE FIXTURE` runs one gate and compares. A missing
diagnostic means that a check stopped working; an unexpected one means that
the tool or the fixture changed. Either fails the test.

The CMake cache variable `XXH3_GATES` lists the gates to register as tests
with the label `gate`. The `lint` preset tests every gate but `docs`, and
the `docs` preset tests `docs`. Their test presets, `lint-gates` and
`docs-gates`, are the last step of the `ci-lint` and `ci-docs` workflows.
Configuration fails when the tool of a chosen gate is missing.

The checks of the sources leave the fixtures out: the `style` job, the
pre-commit hook, `tools/check_style.py` without arguments and Doxygen's
input. `.gitattributes` allows the tab that `style_faults.c` seeds into its
indentation.

## Upstream workflow

CI compares libxxh3 with a pinned xxHash release, so a change upstream never
changes a CI result by itself. `upstream.yml` runs the reference tests
against the head of xxHash's `dev` branch instead (`ci/run_job.sh
upstream-oracle`), every week. The test output names the commit. A failure
does not block anything, but it is investigated: either upstream changed a
hash value, which the specification forbids and which is reported upstream,
or it changed an interface that the tests use. The pin in
`cmake/Xxh3Oracle.cmake` moves only through a reviewed change.

The same workflow runs the static analysis, the GCC and Clang release builds
and the documentation on the rolling inputs: the `ubuntu:26.04` tag and the
live Ubuntu archive, instead of the pinned digest and snapshot. It shows
whether the next refresh of the pins will pass (see
[reproducible builds](reproducibility.md)).

## Documentation workflow

The CI `docs` job builds the HTML documentation on every change. Any Doxygen
warning, or any gap between the API reference and the headers, fails the
job. The job keeps the HTML as the `docs-html` artifact for 90 days, with
`build-info.json`, the record of its build: commit, version and CI run. The
record is added after the documentation archive is made, so the archive stays
reproducible. Releases publish that archive.

`docs.yml` publishes the site. It builds nothing: it promotes what CI and the
releases built. It starts after a successful CI run of a push to `main`, after
a successful release, or by hand on `main`, and only for runs of this
repository. `ci/docs_site.sh`, with the pinned GitHub CLI:

1. reads the tip of `main`, and finds the successful CI run of a push of that
   commit. If there is none yet, it stops without publishing: the end of that
   run starts the publication again. An older run never replaces the site of
   a newer commit;
2. downloads the `docs-html` artifact of that run, whose `build-info.json`
   must name the tip, and hold only its commit, its version and the address
   of its CI run;
3. downloads the documentation archive of each published release, and checks
   it against the `SHA256SUMS` of the release, against its build provenance
   attestation (`release.yml` of this repository, for its tag, on a
   GitHub-hosted runner), and with `tools/check_dist.py`;
4. assembles the site with `tools/docs_site.py`. The downloads are extracted
   under the runner's temporary directory and copied, never run: only
   regular files and directories are accepted, under the root directory of
   each archive.

| Path | Content |
| --- | --- |
| `/` | Redirection to `/stable/`, or to `/dev/` while no release is stable |
| `/stable/` | The latest release that is not a release candidate |
| `/dev/` | `main`, as CI built it; `build-info.json` names its commit and run |
| `/vX.Y.Z/`, `/vX.Y.Z-rc.N/` | Each published release |
| `/versions.json`, `/versions.html` | Every version, newest first, and the stable one |

Every page shows its full version, which Doxygen writes in the page header.
GitHub Pages limits a site to 1 GB, about 30 versions of 35 MB each.

## Metrics workflow

`metrics.yml` measures the delivery process over a window: by default the
previous calendar month, or the dates given when it is started by hand. It
reads pull requests, CI runs and their jobs, bug reports and releases, with
read-only permissions, through `ci/delivery_metrics.sh` and the pinned
GitHub CLI; `tools/delivery_metrics.py` computes the measures. The report
goes to the job summary, and the report with its data to the
`delivery-metrics` artifact. The workflow commits nothing and gates
nothing. [Delivery metrics](metrics.md) defines each measure and its
reporting rules.

## Release workflow

`tools/release.py prepare` opens a release pull request, whose single commit
sets the version and rolls the changelog. Once `CI result` has passed on that
commit, `tools/release.py finish` signs a tag on it and pushes the branch and
the tag together (see [branching and releases](branching_and_release.md)).
The tag starts `release.yml`:

1. **Verify** (`tools/check_release.py --require-ci`). The tag must:
   - be `v` followed by a version that the version source accepts;
   - be the version of `cmake/Xxh3Version.cmake`, pre-release included;
   - have release notes: its changelog section, or the `[Unreleased]`
     section for a release candidate;
   - carry a valid signature by a key of `.github/release_signers`, and
     point to a commit with a valid signature by a key of
     `.github/allowed_signers`, neither key being revoked
     (see [signing keys](signing_keys.md));
   - point to a commit of `main` or of `release/X.Y`;
   - point to a commit on which `CI result` of `ci.yml` passed, as GitHub
     reports it (`tools/github_ci.py`). Only this job may read the checks
     and the workflow runs.
2. **CI**: the whole CI workflow runs on the tagged commit.
3. **Publish** (needs both). `tools/check_dist.py --release` must find the
   same full version in the name, the root directory and the version fields
   of every asset, and the right digests in `SHA256SUMS`. The release
   carries:
   - the three packages built by CI;
   - the documentation and source archives built by CI (`git archive` for
     the sources);
   - their SPDX inventory, built by the SBOM job of CI;
   - the compliance summary and the validation report of the CI run;
   - `SHA256SUMS`;
   - build-provenance attestations for every other asset, and an SPDX
     attestation that binds the inventory to each archive.

   Its notes are the changelog section, or the `[Unreleased]` section for a
   release candidate. Versions with a pre-release suffix are marked as
   pre-releases. A stable version becomes the latest release only when it
   is above every other stable release, so a patch of an older line does
   not.

   `tools/publish_release.py` publishes through a draft, with the GitHub CLI
   pinned in `ci/gh.lock`. It uploads the assets to a draft, which nobody
   can download, reads the draft back, and publishes it only if it holds
   exactly the expected assets, by name and SHA-256 digest. Then it reads
   the published release back. When a run stops half-way, rerunning the
   failed jobs completes the draft: wrong or incomplete assets are replaced,
   and nothing is uploaded twice. A rerun after the publication succeeds
   only if the published assets are exactly the expected ones. The
   repository makes releases immutable once published: their assets and tag
   can never change, and the tag name can never be reused. A faulty release
   is therefore superseded by a new version, never changed.

   GitHub can hold a draft under a placeholder tag, `untagged-` and a
   hash, instead of the version tag, and publishing such a draft creates a
   tag of that name: v1.1.0-rc.1 was published that way. So every update
   of the draft names the tag, the draft is read back after each change
   and attached to the tag again while it is not, and a draft is never
   published under another tag. The published release is read back by its
   identifier, and the run fails if it is not under the version tag.
4. **Verify the release** (needs Publish), on a fresh runner, as a consumer
   would (`ci/verify_release.sh`), with the pinned GitHub CLI:
   - it downloads every asset, and checks them against `SHA256SUMS` and
     with `tools/check_dist.py --release`;
   - it verifies the build-provenance attestation of every asset and the
     SPDX attestation of every archive: each must be signed for
     `.github/workflows/release.yml` of this repository, run for the tag,
     on the tagged commit, by a GitHub-hosted runner. This needs the
     GitHub CLI 2.102.0 or later, which the script checks;
   - it verifies GitHub's attestation of the release and of each asset
     (`gh release verify`, `gh release verify-asset`), and that the
     release is immutable;
   - it builds and runs the C and C++ examples of the published source
     archive against the published x86-64 package
     (`ci/check_package.sh` of that archive).

   This job only reads, so a failure of the network or of a GitHub service
   is handled by rerunning it. A failed check comes after the publication,
   which cannot be undone: the release is then withdrawn and superseded by
   a new version (see [branching and releases](branching_and_release.md)).

| Asset | Content |
| --- | --- |
| `libxxh3-X.Y.Z-linux-x86_64.tar.gz` | Static and shared libraries (SSE2, AVX2 and AVX-512 kernels), headers, CMake package, pkg-config file, license and changelog |
| `libxxh3-X.Y.Z-linux-aarch64.tar.gz` | The same for AArch64 (NEON and SVE2 kernels) |
| `libxxh3-X.Y.Z-linux-riscv64.tar.gz` | The same for RISC-V 64 (RVV kernel) |
| `libxxh3-X.Y.Z-docs-html.tar.gz` | HTML documentation |
| `libxxh3-X.Y.Z-src.tar.gz` | Sources at the tag |
| `libxxh3-X.Y.Z.spdx.json` | SPDX 2.3 inventory: the files of each archive, the licenses of what ships, and what built and tested it |
| `libxxh3-X.Y.Z-compliance.md` | Compliance summary: for MISRA C:2025, BARR-C:2018 and SEI CERT C, the status of each guideline, the open findings, which guidelines are checked automatically, by review or both, the MISRA guidelines applied to C23 by analogy, and the deviations |
| `libxxh3-X.Y.Z-validation.md` | Validation report: every test run of the release's CI run, where it ran, and which kernels it exercised |
| `SHA256SUMS` | SHA-256 sums of the other assets |

X.Y.Z stands for the full version, such as `1.1.0` or `1.1.0-rc.1`.

[SECURITY.md](../SECURITY.md#verifying-releases) gives the commands that
check a downloaded release.

## Maintenance

- **Action versions.** The pinned actions are updated by hand: resolve the new
  tag to its commit SHA, and update the SHA and the version comment together.
- **Tool versions.** To update a linter, take the SHA-256 that GitHub
  records for each release asset (`gh api
  repos/OWNER/REPO/releases/tags/TAG --jq '.assets[] | [.name, .digest]'`)
  and update `ci/tools.lock`. For a Python checker, change its pin in
  `tools/pyproject.toml`, then run `uv lock --project tools`. Fix the new
  findings in the same pull request.
- **Toolchains.** They come from the Ubuntu 26.04 archive: GCC 15 and 16 cross
  compilers, Clang 21, QEMU 10, Doxygen and cppcheck. Intel SDE is downloaded
  by `ci/install_sde.sh`, which checks its SHA-256 sum.
- **Image and packages.** The image digest and the archive snapshot are
  refreshed together, at least every month: see
  [reproducible builds](reproducibility.md).
- **Runtime.** A complete CI run takes about 30 jobs. They run in parallel on
  standard GitHub-hosted runners, which are free for public repositories.
