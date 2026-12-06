# Coding standard

libxxh3 applies three standards to its C code:

- **MISRA C:2025** for the language subset. See the
  [enforcement plan](compliance/misra_c2025.md).
- **BARR-C:2018** for layout, naming and structure. See the
  [compliance matrix](compliance/barr_c2018.md).
- **SEI CERT C** (2016 edition) for secure coding. See the
  [compliance matrix](compliance/cert_c2016.md).

Every departure from a guideline is a deviation, recorded with its reason and
its mitigation in the [deviation register](compliance/deviations.md). An
analyzer suppression always names the deviation, or the analysis-scope
reason, that justifies it.

## Language

- ISO C23 (`-std=c23`, no GNU extensions), compiled by GCC 15 and Clang 21 with
  warnings as errors (`cmake/Xxh3Warnings.cmake`).
- C23 features in use: `unsigned _BitInt(N)`, `constexpr`, `static_assert`,
  `bool`, and `[[nodiscard]]` (deviation DEV-01).
- Intrinsics, built-in functions and operating-system calls appear only in the
  SIMD kernels and in `src/xxh3_cpu.c` (deviation DEV-02).
- The library uses no dynamic memory, input/output, `errno`, floating point,
  threads, atomics, unions, bit-fields, variable-length arrays, recursion,
  function pointers, `restrict`, function-like macros, or `#` and `##`
  operators. No C source uses `goto` or `continue`.

## C++ consumer code

The library has no C++ source. The C++ tests (`test/cxx/`) and example
(`example/cxx/`) show how a C++17 program uses it, and follow these rules:

- ISO C++17 without extensions, compiled at the standard that each target
  sets, with the C warnings plus `-Wold-style-cast`, `-Wuseless-cast`,
  `-Wzero-as-null-pointer-constant` and `-Wextra-semi`, as errors.
- The layout and the naming rules of the C code (`.clang-format`, the
  `g_`, `p_` and `b_` prefixes, `_t` types), and a Doxygen comment on every
  function.
- clang-tidy adds the `cppcoreguidelines-*`, `modernize-*` and
  `performance-*` checks for these directories (their `.clang-tidy`). Its
  advice about C++ style is not applied to the C headers, which C++ code
  only includes.
- cppcheck analyses them as C++17, without the MISRA C addon, like the
  other programs (deviation DEV-07).
- In the public headers, the C++ view is confined to `#ifdef __cplusplus`
  blocks: the C++17 check, `<cstdint>`, the two integer typedefs and the
  `extern "C"` block. `IndentExternBlock: NoIndent` keeps the declarations
  inside that block at the left margin.

## Layout

`.clang-format` defines the layout, and clang-format 21 applies it:
- Allman braces, always present;
- four-space indentation and no tabs;
- 80 columns and LF line endings;
- aligned declarations and assignments;
- one space before the parameter list in function declarations and
  definitions only.

clang-format cannot align a `break` with its `case`, so switch statements sit
in `clang-format off` regions that `tools/check_style.py` checks instead.

Each file starts with the license header and a Doxygen `@file` block. It ends
with the comment `/*** end of file ***/` followed by a blank line. The
templates in `doc/templates/` show the order of the sections.

## Naming

| Entity | Rule | Example |
| --- | --- | --- |
| Public function | Lowercase with underscores, module prefix | `xxh3_stream_update` |
| Private function | Lowercase with underscores; `static` | `absorb` |
| Kernel function | Kernel prefix | `avx2_xxh3_accumulate` |
| Type | Lowercase, `_t` suffix, module prefix if public | `xxh3_status_t` |
| Macro, enumeration constant | Uppercase, module prefix | `XXH3_MIN_SECRET_SIZE` |
| Object with static storage | `g_` prefix | `g_default_secret` |
| Pointer | `p_` prefix (`pp_` for a pointer to a pointer) | `p_stream` |
| Boolean | `b_` prefix, type `bool` | `b_long_mode` |

Names are 3 to 31 characters long. Module names are unique in their first
eight characters, and every file that defines `main()` has "main" in its
name.

## Statements and expressions

- Constants on the left of `==`: `NULL == p_data`. Pointers are always
  compared with `NULL` explicitly.
- Each operand of `&&` and `||` is parenthesized unless it is a single
  identifier or constant.
- Every `if ... else if` chain ends with `else`. Every `switch` has a `default`
  and no fall-through.
- Loops have at most one `break`. Their bounds are named constants, never
  magic numbers.
- Each function has a single `return`, at the end, and at most 100 lines.
  `if` statements nest at most two levels deep.
- Indexing, not pointer arithmetic.
- Every integer constant has a `U` suffix where its type is unsigned.
- Every cast other than `(void)` has a comment explaining why it is safe. A
  discarded return value is cast to `(void)`.
- Unsigned arithmetic on hash values wraps modulo 2^64 by design (CERT INT30-C,
  exception 1). Lengths and offsets are compared with the remaining room, so
  they cannot wrap.

## Errors

- Public functions validate every argument before using it and return an
  `xxh3_status_t`, marked `[[nodiscard]]`.
- Outputs are written only on success.
- Compile-time invariants use `static_assert`. The library contains no `assert`
  and never aborts.

## Comments

- Doxygen comments use `@` commands. Every file, type, macro, function,
  parameter and return value is documented; Doxygen fails on any omission.
- Comments are complete sentences. They contain no comment opener, no line
  comment marker and no backslash, so they contain no URL scheme: full links
  live in the Markdown documents.
- Algorithm steps cite the section of the xxHash specification v0.2.0 that
  they implement.
- `WARNING:` and `NOTE:` mark the facts that a maintainer must not miss.

## Checks

| Check | Command | Where |
| --- | --- | --- |
| Layout | `clang-format --dry-run -Werror` | pre-commit hook, CI `style` |
| BARR-C:2018 rules | `python3 tools/check_style.py` | pre-commit hook, CI `style` |
| clang-tidy and cppcheck MISRA | `ci/run_job.sh lint` | CI `lint` |
| GCC static analyzer | `cmake --workflow --preset ci-analyzer` | CI |
| Commit messages | `.githooks/commit-msg` (`tools/check_commits.py`) | hook, CI `conformance` |
| Exported symbols | `tools/check_symbols.py` | CI packages |

Enable the hooks once per clone with `git config core.hooksPath .githooks`.
The [local testing guide](local_testing.md) shows how to run every CI check
in the development container.
