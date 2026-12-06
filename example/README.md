# libxxh3 usage examples

`example_main.c` hashes the five ASCII octets of `hello`:

- once with the one-shot functions;
- once in two pieces with a stream.

It prints both hashes in canonical (big-endian) form and checks them
against the published values:

| Function | Canonical hash of `hello` |
|---|---|
| XXH3-64 | `9555e8555c62dcfd` |
| XXH3-128 | `b5e9c1ad071b3e7fc779cfaa5e523818` |

It exits with a failure status if any call fails or any hash differs.

## Inside the libxxh3 tree

The example is built and registered as the `example` test whenever
`XXH3_BUILD_EXAMPLES` is on, which is the default for a top-level build:

```sh
cmake --preset dev
cmake --build --preset dev
ctest --preset dev -L example
```

## Against an installed library

### With CMake

Install libxxh3, then point `CMAKE_PREFIX_PATH` at the installation:

```sh
cmake -S . -B build -DCMAKE_PREFIX_PATH=/path/to/prefix
cmake --build build
ctest --test-dir build
```

The `XXH3_EXAMPLE_LINK` cache variable selects the library to link:

| Value | Target linked |
|---|---|
| `default` | `libxxh3::xxh3` (the shared library when installed) |
| `static` | `libxxh3::xxh3_static` |
| `shared` | `libxxh3::xxh3_shared` |

### With pkg-config

```sh
export PKG_CONFIG_PATH=/path/to/prefix/lib/pkgconfig
cc -std=c23 example_main.c $(pkg-config --cflags --libs libxxh3) -o example
```

To link statically, use `pkg-config --static` and the linker's static
selection, for example
`-Wl,-Bstatic $(pkg-config --libs libxxh3) -Wl,-Bdynamic`.

The compiler must support ISO C23 (GCC 15, Clang 21 or later): the public
headers use `_BitInt`, `bool`, `[[nodiscard]]` and `static_assert`.

## From C++

`cxx/example_main.cpp` does the same in C++17, and turns a failed status
into an exception. In the libxxh3 tree, it is the `example.cxx` test of a
build with `XXH3_BUILD_CXX` on (the default). Against an installed library,
`cxx/` is a project that enables C++ only, with the same
`XXH3_EXAMPLE_LINK` choices:

```sh
cmake -S cxx -B build-cxx -DCMAKE_PREFIX_PATH=/path/to/prefix
cmake --build build-cxx
ctest --test-dir build-cxx
```

With pkg-config:

```sh
c++ -std=c++17 cxx/example_main.cpp $(pkg-config --cflags --libs libxxh3) \
    -o example-cxx
```

The package asks CMake for C++17 or later. The headers are tested with
G++ 15 and Clang++ 21, in C++17, 20, 23 and 26.
