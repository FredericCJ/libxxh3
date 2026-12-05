# libxxh3 usage example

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
