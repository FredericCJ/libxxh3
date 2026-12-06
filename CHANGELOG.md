# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html). The public
API is made of the headers under `inc/libxxh3/` and the generated
`libxxh3/xxh3_version.h`. The ABI is made of the symbols exported by the
shared library together with the layout of the public types, among them
`xxh3_stream_t`. See `doc/compatibility.md`.

## [Unreleased]

## [1.1.0] - 2026-12-06

### Added

- `xxh3_version_string()` returns the full version of the linked library,
  such as `1.1.0` or, for a release candidate, `1.1.0-rc.1`. The
  `XXH3_VERSION_STRING` macro gives the version of the headers. The
  function has the new symbol version `LIBXXH3_1.1`.
- C++17 and later programs can use the library through the same headers.
  Their declarations have C linkage, and C++ sees `xxh3_u64_t` and
  `xxh3_u32_t` as `std::uint64_t` and `std::uint32_t`, with the same ABI
  as the C types. The CMake package requires C++17 of C++ consumers, and a
  project that enables C++ alone can link it. A C++ example is in
  `example/cxx/`. A header read by a compiler older than C++17 stops with
  an error.
- A written compatibility policy, `doc/compatibility.md`: what each kind
  of version keeps of the API, the ABI and the installed files, and how
  functions are deprecated.
- CI checks every change against the latest release, on x86-64, AArch64
  and RV64. abidiff compares the shared libraries, and an incompatible
  change fails without a new MAJOR version. The release's own tests and
  example must pass against the new library.
- The release archives are reproducible. Built again from the tag, with
  the image and the Ubuntu packages that CI pins, each one is identical to
  the published one; CI rebuilds every archive on another runner and
  compares. `doc/reproducibility.md` explains how to check a release.
- CI builds and tests the library with CMake 3.25, the oldest version that
  it accepts.
- Each release publishes an SPDX 2.3 inventory,
  `libxxh3-X.Y.Z.spdx.json`: every file of the sources and packages with
  its digests, the licenses of what ships (MPL-2.0, and MIT for the
  jQuery and Doxygen scripts of the documentation), and the compilers,
  tools and test oracle that built and tested the release. Its attestation
  binds it to each archive.
- Each release publishes its compliance summary,
  `libxxh3-X.Y.Z-compliance.md`: for MISRA C:2025, BARR-C:2018 and SEI
  CERT C, the status of every guideline and the open findings, which
  guidelines are checked automatically, by review or both, the MISRA
  guidelines applied to C23 by analogy, and the deviations. It also
  publishes the validation report of its CI run,
  `libxxh3-X.Y.Z-validation.md`.
- After publishing, the release workflow verifies the release as a
  consumer, on a fresh runner: the digests, the attestations of every
  asset for the release workflow, the tag and the commit, GitHub's own
  attestation of the release, its immutability, and the examples built
  against the published package. SECURITY.md gives the same commands.
- The documentation site keeps every release: `/stable/` is the latest
  release, `/dev/` follows `main`, `/vX.Y.Z/` holds each release, and
  `versions.json` lists them. The site publishes the documentation that
  CI built and tested, and the archives that the releases published,
  after checking their digests and attestations; it no longer rebuilds
  it.
- A monthly workflow measures the delivery process: branch age, the time
  from a pull request ready for review to its first CI result and to its
  passing final gate, CI run durations and job failures, and the defects
  that escaped into a release. `doc/metrics.md` defines each measure, with
  its population and its reporting rules, and gives the baseline of the
  1.1.0 iteration.
- `doc/compliance/vulnerability_classes.md` maps every vulnerability class
  of ISO/IEC 24772-1:2024 to the checks of the library, the host programs
  and the tooling, with its open finding. The SEI CERT C matrix records
  the online revision that it was compared with, and assesses the six
  portable rules added since the 2016 edition.
- An integration guide, `doc/integration_guide.md`, explains how to get,
  verify and link the library from C and C++, choose a variant, check
  statuses, use streams safely with threads and borrowed secrets, store
  hashes in canonical form, check versions, and stay compatible.
- The API reference groups the functions by task: one-shot hashing,
  canonical forms, streaming, backends, status and version. A page states
  the contract that every function follows, and the groups show code from
  the C and C++ examples, which the tests build and run.

### Changed

- The README states what the compliance claims cover: BARR-C:2018 and
  SEI CERT C are followed, MISRA C:2025 is applied to C23 by analogy
  without a formal compliance claim, and each release publishes its
  compliance summary. It no longer calls the selected kernel the fastest:
  the kernel is chosen in a fixed order, and no speed is claimed.
- The release workflow publishes through a draft. It publishes the draft
  only once it holds exactly the expected assets, so a failed publication
  can be rerun without a new version. Published releases are immutable.
- A release is now a pull request: CI must pass on the exact release commit
  before it is tagged, and the release workflow checks that again. Release
  candidates add no changelog section; their notes are the changes listed
  under `[Unreleased]`.
- Release tags are signed by the keys of `.github/release_signers`, which
  may differ from the keys that sign commits, and no key of
  `.github/revoked_signers` is accepted. `SECURITY.md` shows how to verify a
  tag, and `doc/signing_keys.md` how keys are rotated and revoked.
- The version macros moved to `libxxh3/xxh3_version.h`, a header that the
  build generates from the version source and installs with the others.
  `libxxh3/xxh3.h` includes it, so existing code compiles unchanged.

### Fixed

- The API reference did not document `xxh3_u32_t` and `xxh3_u64_t`:
  Doxygen read their declarations as a typedef named `_BitInt`, without
  any warning. Both now have their own entry, and a check of the docs job
  compares the reference with the headers and the version script.
- The API documentation said that every function may be called
  concurrently from several threads. Only calls on different objects may:
  a stream must not be initialized or updated while another call uses it.
- The compliance records said that cppcheck checks the essential-type and
  shift rules (MISRA C:2025 Rules 10.1 to 10.8 and 12.2, and the BARR-C
  and CERT C rules that rely on them) everywhere. It analyses no
  expression with an `unsigned _BitInt(N)` operand; a new gate test shows
  it. For those operands, the records now name the compiler warnings,
  sanitizer and review that check them, and list every MISRA guideline
  applied to C23 by analogy.
- The binary packages and the documentation of a release candidate carry
  its full version, such as `1.1.0-rc.1`, in their names and contents:
  they used to say `1.1.0`.
- The documentation pages of the test structures no longer show the
  directory where the documentation was built.
- The documentation said that the CMake presets work with CMake 3.25. They
  need CMake 3.30, because they test the headers in C++26. A build without
  a preset, and the new `cmake-minimum` preset, need CMake 3.25.

## [1.0.0] - 2026-12-06

### Added

- XXH3-64 and XXH3-128 hashing (xxHash specification v0.2.0) in strictly
  conforming ISO C23. Each width has a default, a seeded, a custom-secret
  and a secret-and-seed variant, in one call or streamed.
- Status codes (`xxh3_status_t`) for every fallible function. Outputs are
  written only on success.
- Streams that are complete types, can be copied, and give digests at any
  point without being consumed. Their invariants are checked before every
  operation.
- Secret derivation and canonical (big-endian) forms.
- Runtime selection between a scalar kernel and SSE2, AVX2, AVX-512,
  NEON, SVE2 and RVV kernels, with `xxh3_backend_active()`,
  `xxh3_backend_is_available()` and `xxh3_backend_name()`.
- Static and shared libraries (SONAME `libxxh3.so.1`, exports restricted
  by a version script), a CMake package (`libxxh3::xxh3`,
  `libxxh3::xxh3_static`, `libxxh3::xxh3_shared`), a pkg-config file and
  CPack archives.
- Tests:
  - golden vectors generated with libxxhash;
  - API contract tests;
  - direct kernel tests against an oracle;
  - a differential test against libxxhash.
- A usage example and a throughput benchmark.
- Doxygen documentation and compliance records for MISRA C:2025,
  BARR-C:2018 and SEI CERT C (2016 edition), with a deviation register.
- GitHub Actions pipelines (`ci.yml`, `docs.yml` and `release.yml`).
  Together they cover conformance, static analysis, native, emulated and
  cross-architecture tests, packaging, documentation and releases.

[unreleased]: https://github.com/FredericCJ/libxxh3/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/FredericCJ/libxxh3/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/FredericCJ/libxxh3/releases/tag/v1.0.0
