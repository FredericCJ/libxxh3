# Integration guide

This guide is for developers who use libxxh3 in a C or C++ program. It
covers choosing and checking a package, linking, the contract of the
functions, and keeping a program compatible with later versions. The API
reference gives each function in detail.

## Before you start

XXH3 is a fast **non-cryptographic** hash. Use it for hash tables, checksums
of data at rest, deduplication or change detection. Do not use it where an
adversary chooses the input or must not find collisions, as a message
authentication code, or to store passwords: use a cryptographic hash there.

| Consumer | Needs |
| --- | --- |
| C | A C23 compiler with `_BitInt` and `constexpr`, such as GCC 15 or Clang 21 |
| C++ | A C++17 or later compiler; the headers stop the build before C++17 |
| CMake package | CMake 3.25 or later |
| pkg-config | Any pkg-config |

The library itself is C: a C compiler builds it, and a C++ program links it.
A C++ program needs no C compiler.

## Get the library

**Release packages.** Each release provides packages for Linux on x86-64,
AArch64 and RISC-V 64, each with the static and shared libraries, the
headers, the CMake package and the pkg-config file. Verify a download before
you use it: [SECURITY.md](../SECURITY.md#verifying-releases) gives the
commands that check its digest and its attestations.

**From the sources.** The presets configure, build and test in one command:

```sh
cmake --preset release && cmake --build --preset release
ctest --preset release
cmake --install build/release --prefix /opt/libxxh3
```

Use the source archive of a release, `libxxh3-X.Y.Z-src.tar.gz`, or a clone
at a signed tag, rather than the archives that GitHub generates.

## Link

### With CMake

```cmake
find_package(libxxh3 1 REQUIRED)
target_link_libraries(app PRIVATE libxxh3::xxh3)
```

| Target | Library |
| --- | --- |
| `libxxh3::xxh3` | The shared library if it is installed, else the static one |
| `libxxh3::xxh3_shared` | The shared library |
| `libxxh3::xxh3_static` | The static library |

`find_package(libxxh3 1)` accepts any 1.y.z version, and refuses 2.0.0: a
new major version may break the interface. To require a function that a
minor version added, ask for that version, such as
`find_package(libxxh3 1.1 REQUIRED)` for `xxh3_version_string()`.

The targets require C23 of C consumers and C++17 of C++ consumers. A project
that enables C++ alone, with `project(app LANGUAGES CXX)`, can link them.

### With pkg-config

```sh
cc -std=c23 app.c $(pkg-config --cflags --libs libxxh3)
c++ -std=c++17 app.cpp $(pkg-config --cflags --libs libxxh3)
```

This links the shared library. To link the static library instead, keep
`--cflags` and replace `--libs` with
`-L<libdir> -Wl,-Bstatic -lxxh3 -Wl,-Bdynamic`. `ci/check_package.sh` builds
the C and C++ examples in each of these ways against the native packages,
and with the CMake package against every package.

### Static or shared

Both have the same interface and give the same hashes. The shared library,
`libxxh3.so.1`, versions each exported function by the minor version that
added it, so the dynamic loader refuses a library that is too old for the
program. A static library is checked only when the program is built.

## Use the interface

Include the headers by their installed path:

```c
#include <libxxh3/xxh3.h>        /* one-shot hashes, canonical forms */
#include <libxxh3/xxh3_stream.h> /* data that arrives in pieces */
#include <libxxh3/xxh3_backend.h> /* which kernel runs, for diagnostics */
```

`libxxh3/xxh3.h` includes the version header, `libxxh3/xxh3_version.h`.

### Check every status

Every function that can fail returns an `xxh3_status_t`, and the compiler
warns when a program ignores it (`[[nodiscard]]`). A failed call writes
nothing: its outputs keep their previous contents, and so does a stream.
`xxh3_status_name()` gives a short description for a log.

| Status | Cause |
| --- | --- |
| `XXH3_STATUS_NULL_POINTER` | A required pointer was NULL. Input data may be NULL only when its length is 0 |
| `XXH3_STATUS_SECRET_TOO_SHORT` | A custom secret had fewer than `XXH3_MIN_SECRET_SIZE` (136) octets |
| `XXH3_STATUS_INVALID_STATE` | A stream was not initialized, or its contents are not those of a valid stream |

### Choose a variant

| Need | Use |
| --- | --- |
| A hash of the data | `xxh3_hash64()`, `xxh3_hash128()` |
| Separate hash families, such as one per table | The `_seeded` variants, with a different seed per family |
| A custom secret | The `_secret` variants, with a secret of at least 136 octets that looks random, such as one from `xxh3_derive_secret()` |
| A secret for long inputs and a seed for short ones | The `_secret_seeded` variants |

A zero seed gives the same hash as the default variant. The 64-bit and
128-bit hashes of the same data are unrelated: store which one you use.

### Hash data that arrives in pieces

```c
xxh3_stream_t stream;
xxh3_u64_t    hash   = 0U;
xxh3_status_t status = xxh3_stream_init(&stream);

/* For each piece, while status is XXH3_STATUS_OK: */
status = xxh3_stream_update(&stream, p_piece, piece_size);

if (XXH3_STATUS_OK == status)
{
    status = xxh3_stream_digest64(&stream, &hash);
}
```

- The result equals the one-shot hash of all the pieces, however they are
  split.
- A digest does not change the stream: more data may follow, and both widths
  may be read from one stream.
- A stream can be copied by assignment, to fork a computation.
- The stream object has a fixed size: it can live on the stack, in static
  storage or in memory that the program allocates. The library allocates
  nothing.
- A stream initialized with a custom secret **borrows** it: keep the secret
  readable and unchanged while the stream, or a copy of it, is in use.

### Threads

The library has no global state. Calls on different objects may run in
different threads at the same time. Several digests may read one stream at
once, but no other call may use a stream while it is initialized or
updated: protect a shared stream with a lock, or give each thread its own.

### Store and transmit hashes

A hash is an integer, whose bytes in memory depend on the processor. To
write a hash to a file or send it over a network, convert it to its
canonical form, big-endian, with `xxh3_canonical64_from_hash()` or
`xxh3_canonical128_from_hash()`, and read it back with the `_to_hash`
functions. The canonical forms match those of the xxHash reference library,
so the two can exchange hashes.

### Check the version

The headers and the library each give their version:

| | Headers (compile time) | Library (run time) |
| --- | --- | --- |
| Number | `XXH3_VERSION_NUMBER` | `xxh3_version_number()` |
| Full version | `XXH3_VERSION_STRING` | `xxh3_version_string()`, since 1.1.0 |

A program built against version X.Y runs with any library X.Z where Z is at
least Y. To report a mismatch, compare the two:

```c
if (xxh3_version_number() < XXH3_VERSION_NUMBER)
{
    /* The library is older than the headers that the program used. */
}
```

The number cannot tell a release candidate from its release; the full
version can.

## From C++

The headers declare the functions with C linkage. C++ sees `xxh3_u64_t` and
`xxh3_u32_t` as `std::uint64_t` and `std::uint32_t`, which have the same
size, alignment and calling convention as the bit-precise types that C sees;
the ABI tests check it on every target of the CI. The functions never throw.
Every other type is the same in both languages.

There is no C++ wrapper. A program that prefers exceptions can check each
status in one place, as `example/cxx/example_main.cpp` does:

```cpp
void require (xxh3_status_t status, char const * p_call)
{
    if (XXH3_STATUS_OK != status)
    {
        throw std::runtime_error{ std::string{ p_call }
                                  + " failed: " + xxh3_status_name(status) };
    }
}
```

## Compatibility

Within one major version, a new version keeps every function, type, macro
and status code, and every hash value: a program built against 1.0 runs,
unchanged, with any 1.y library. [Compatibility](compatibility.md) gives the
complete policy, including the layout of `xxh3_stream_t` and the
deprecation rules. The changelog lists the changes of each version.
