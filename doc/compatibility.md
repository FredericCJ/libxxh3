# Compatibility

This page states what a program built against one libxxh3 release can
expect from a later one, how the version number says it, and how CI checks
it. The version rules follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html);
[branching and releases](branching_and_release.md) describes how versions
are made.

## Source interface (API)

The API is what a program compiles against:

- the declarations, types and macros of `libxxh3/xxh3.h`,
  `libxxh3/xxh3_stream.h`, `libxxh3/xxh3_backend.h` and the generated
  `libxxh3/xxh3_version.h`;
- the documented behaviour of each function: its status codes, its
  outputs, and the rule that a failed call leaves its outputs unchanged;
- the C view (ISO C23) and the C++ view (C++17 or later) of the same
  headers.

Within a MAJOR version:

- functions keep their names, parameters, return types and behaviour;
- the algorithm sizes (`XXH3_MIN_SECRET_SIZE`, `XXH3_CANONICAL64_SIZE`
  and the others) never change: the specification fixes them;
- the version macros change with every release, as their name says;
- `xxh3_status_t` keeps its values. A new value comes only with the new
  functions that return it: an existing function never returns a status
  that the earlier releases of the same MAJOR version did not document
  for it;
- `xxh3_backend_t` may gain enumerators, after the existing ones, when a
  MINOR version adds a kernel. A program must not assume that the list
  is closed. `xxh3_backend_name()` and `xxh3_backend_is_available()`
  accept any value, so an older library answers "unknown" and false for
  a kernel it does not know.

## Binary interface (ABI)

The ABI is what a compiled program depends on, on each target:

- the SONAME, `libxxh3.so.<MAJOR>`;
- the exported functions and their symbol versions: the functions that
  version X.Y adds belong to the node `LIBXXH3_X.Y` of `src/libxxh3.map`,
  and nothing else is exported;
- the size, alignment and member offsets of every public type, and how
  values of these types are passed and returned. This covers
  `xxh3_hash128_t`, which functions take and return by value, the
  canonical forms, `xxh3_secret_t`, the two enumerations, and
  `xxh3_stream_t`. The stream is a complete type so that the caller can
  provide its storage (deviation DEV-05). Its size and layout are
  therefore part of the ABI, although its members are not part of the API.

Within a MAJOR version, a program linked with release X.Y runs with any
later release X.Z of the shared library without being rebuilt. The
reverse is not promised: a program that calls a function added in X.Z
needs X.Z or later, and the symbol version makes the loader say so.

The C++ view has the same ABI as the C view: deviation DEV-03 explains
why, and the `cxx.abi` test shows it on every CI target.

## Installed metadata

The installation is part of the interface too:

- the include directory, `include/libxxh3/`;
- the CMake package `libxxh3`, its targets `libxxh3::xxh3`,
  `libxxh3::xxh3_static` and `libxxh3::xxh3_shared`, and its components
  `static` and `shared`. Its version file accepts any request of the same
  MAJOR version (`find_package(libxxh3 1)` finds 1.4.0);
- the pkg-config module `libxxh3`, whose `Version` is MAJOR.MINOR.PATCH;
- the usage requirements: C23 for C consumers, C++17 for C++ consumers.

## Hash values

The hash of given input, seed and secret never changes. The XXH3
specification defines it, and libxxh3 gives the values of xxHash 0.8.3.
A different value would be a defect, not an evolution: the golden vectors
(`test/golden_vectors.c`) pin the values, and the reference test compares
them with libxxhash.

## Version rules

| Change | Version |
| --- | --- |
| Defect fixed, interface unchanged | PATCH |
| New function, in a new symbol node | MINOR |
| New macro, new enumerator of `xxh3_backend_t`, new CMake target or component | MINOR |
| New value of `xxh3_status_t`, returned by new functions only | MINOR |
| Function deprecated | MINOR |
| Function removed or renamed, signature changed | MAJOR |
| Size, alignment or layout of a public type changed, `xxh3_stream_t` included | MAJOR |
| Meaning of an existing value, status or parameter changed | MAJOR |
| CMake target, component or pkg-config module removed or renamed | MAJOR |
| Hash value changed | never |

A MAJOR version changes the SONAME, so programs built for the previous one
keep loading the library they were linked with.

### Deprecation

A function to be removed is first deprecated in a MINOR version. Its
declaration gets the `[[deprecated]]` attribute, its documentation names
the replacement, and the changelog lists it under "Deprecated". It is
removed in the next MAJOR version at the earliest.

## How it is checked

| Promise | Check | Where |
| --- | --- | --- |
| Exported functions, symbol versions, SONAME | `tools/check_symbols.py`: the shared library exports exactly the functions of the headers, each with the version of its node in `src/libxxh3.map`, and the SONAME of the MAJOR version | Package jobs |
| ABI of the previous release kept | `tools/check_abi.py`: `abidiff` compares the shared library of the latest stable release with the candidate, both built from source with debug information by the same compiler | `ABI` jobs: x86-64 and AArch64 natively, RV64 under QEMU |
| Programs of the previous release run | `ci/check_abi.sh`: the API test, regression test and example of that release, built from its sources against its installed package (`test/compat`), run against the candidate library alone | `ABI` jobs |
| C and C++ views agree | `cxx.abi`, `cxx.header.*` | Every test job, all targets |
| Installed metadata | The C and C++ examples built from each package through CMake (C++-only projects included) and pkg-config | Package jobs |
| Hash values | Golden vectors, differential test against xxHash 0.8.3 built from pinned sources | Every test job, `reference` |

`tools/check_abi.py` classifies the `abidiff` report:

- **identical**: no change;
- **compatible**: only additions, or changes that libabigail classifies
  as harmless and filters out, such as a new enumerator;
- **incompatible**: anything removed or changed, or a changed ELF
  property such as the SONAME. The summary lines of the report decide,
  because `abidiff` gives a changed structure layout the exit status of a
  compatible change. A report that the summary lines do not account for
  counts as incompatible.

An incompatible verdict fails the job unless the candidate's MAJOR version
is greater than the baseline's. The new MAJOR version also skips the run
of the old programs, which need the previous SONAME. The baseline is the
latest stable release tag before the commit under test, so a release
commit is compared with the release before it. The job keeps the
`abidiff` report as an artifact.

The old programs first pass against their own library. That library is
then deleted: the programs must fail to start without it, and pass with
the candidate's alone on `LD_LIBRARY_PATH`. So no test result can come
from the old library.

One result is expected to differ. The old API test checks that the
library reports the version of the headers it was built with, as
`xxh3_version_number()` and, from 1.1.0 on, `xxh3_version_string()`. A
later library reports its own version, so against a candidate of another
version these checks must fail, and only they may:
`test/compat/run_api.cmake` accepts no other failure, and requires the
test's own count of failures to match.

## Targets

| Target | Compatibility checked against releases | Tests, including the C++ view |
| --- | --- | --- |
| x86-64 Linux, GCC | Yes (`ABI x86_64`) | Native, QEMU, Intel SDE |
| AArch64 Linux, GCC | Yes (`ABI aarch64`, native) | Native and QEMU |
| RV64 Linux, Clang | Yes (`ABI riscv64`, QEMU) | QEMU |
| i686 Linux, GCC | No: no release package | QEMU |
| s390x Linux, Clang | No: no release package | QEMU |

Other combinations rest on reasoning, not on tests. On each processor ABI,
the C types of the interface have one layout, whatever the compiler.
Mixed compilers are tested: a library built by GCC with programs built by
Clang in the `limb` job and in the package jobs (x86-64 and AArch64), and
the reverse in the `scalar-clang` job (x86-64).
