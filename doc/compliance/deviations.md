# Deviation register

This register records every place where libxxh3 knowingly departs from a
guideline of MISRA C:2025, BARR-C:2018 or SEI CERT C (2016 edition). Each
record follows the deviation-record content suggested by MISRA Compliance:2020:
the guideline, the scope, the reason, the risks and the measures that control
them. The memory-safety weaknesses (CWE) that MISRA C:2025 Addendum 5 associates
with a guideline are listed where they apply, so that each mitigation can be
checked against them.

Guideline texts are not reproduced: the guidelines are identified by number,
with a short description in our own words.

A deviation is approved by the maintainer when its pull request is merged.
Every suppression in an analyzer configuration or in the code names one of these
records or the analysis-scope reasons of [the MISRA enforcement plan](misra_c2025.md).

| ID | Guidelines | Scope |
| --- | --- | --- |
| DEV-01 | MISRA Rule 1.1 and Dir 1.1 (language edition), BARR 1.1.a | All sources |
| DEV-02 | MISRA Dir 1.2, Rule 21.15, Dir 4.6; BARR 5.2.b | SIMD kernels, `src/xxh3_cpu.c` |
| DEV-03 | BARR 5.2.a, 5.2.c | `inc/libxxh3/xxh3.h` types |
| DEV-04 | MISRA Rule 11.5 | `xxh3_core_as_bytes()` |
| DEV-05 | MISRA Dir 4.8 | `xxh3_stream_t` |
| DEV-06 | BARR 7.1.g | Specification constants |
| DEV-07 | MISRA (whole set), BARR 4.2.a, 5.2.b | Host programs in `test/`, `bench/`, `example/` |
| DEV-08 | MISRA Rule 8.9 | Specification constants in `src/xxh3_core.c` |
| DEV-09 | BARR 6.2.b | All sources |

## DEV-01: ISO C23 as the language edition

**Guidelines.** MISRA C:2025 applies to C90, C99 and C11/C18. Rule 1.1 and
Dir 1.1 are written for those editions. A project that uses a later edition is
outside the scope of the guidelines and must record it. BARR-C:2018 rule 1.1.a
asks for C99.

**Scope.** All sources. The library, the tests and the tools are written in
ISO C23 without extensions (`-std=c23`, `C_EXTENSIONS OFF`). The C23 features
in use are:
- `unsigned _BitInt(N)` types;
- `constexpr` objects;
- the `static_assert`, `bool`, `true` and `false` keywords;
- the `[[nodiscard]]` attribute.

**Reason.** The project requirements ask for strictly conforming C23 code. C23
brings exact-width unsigned arithmetic (`unsigned _BitInt(64)`) that every
conforming implementation provides. `uint64_t`, by contrast, is optional. C23 also brings typed compile-time constants
(`constexpr`) in place of macros, and `[[nodiscard]]`, which makes the compiler
enforce MISRA Dir 4.7 and Rule 17.7 for every status code.

**Risks.**
- Compilers are less mature for C23 than for C11.
- Analysis tools may parse C23 incompletely.
- Implementation-defined aspects of `_BitInt` (padding bits, maximum width) must
  not affect results.

Related CWEs (Addendum 5, via Dir 1.1): CWE-188 (reliance on data or memory
layout) and CWE-198 (incorrect byte ordering).

**Mitigation.**
- Two independent compilers (GCC 15 and Clang 21) build every configuration.
  Warnings are errors, and a portable-only build adds `-pedantic-errors`.
- The MISRA guidelines are applied to the C23 constructs by analogy: for
  example, `unsigned _BitInt(N)` is treated as essentially unsigned, and
  `constexpr` objects as constant objects.
- cppcheck 2.19 and clang-tidy 21 parse C23 (cppcheck with `--std=c23`). Their
  results are cross-checked by the GCC static analyzer and by run-time
  testing.
- cppcheck analyses no expression with a `_BitInt` operand: neither its
  MISRA addon (Rules 10.1 to 10.8 and 12.2) nor its own checks report on
  them, as the gate fixture `test/gates/misra_bitint.c` shows. On those
  operands, the compilers' `-Wconversion` and `-Wsign-conversion` cover
  part of Rules 10.3 and 10.4, UndefinedBehaviorSanitizer checks the
  shifts that the tests run, and review covers the rest (see *C23
  adaptations* in the [MISRA plan](misra_c2025.md)).
- The compilers check the `_BitInt` operands that cppcheck does not. The
  warnings gate shows Clang rejecting a signed value added to an
  `unsigned _BitInt(64)` (`test/gates/warning_faults.c`); GCC, which builds
  every configuration with the same warnings, rejects it too. The
  UndefinedBehaviorSanitizer of both compilers reports an out-of-range
  shift of an `unsigned _BitInt(64)`.
- C23 requires `BITINT_MAXWIDTH` to be at least `ULLONG_WIDTH`, hence at
  least 64, so `unsigned _BitInt(64)` exists on every conforming
  implementation. `unsigned _BitInt(128)` is used only when
  `BITINT_MAXWIDTH` allows it; otherwise a 32-bit limb multiplication gives
  the same results.
- The code never relies on object layout or byte order: values are read and
  written octet by octet.
- The tests run on big-endian s390x, on 32-bit i686, and with the 32-bit limb
  multiplication that replaces `unsigned _BitInt(128)`.

## DEV-02: Language extensions in the SIMD kernels and the CPU query

**Guidelines.**
- MISRA Dir 1.2: minimize language extensions.
- MISRA Rule 21.15: `memcpy` between pointers to compatible types.
- MISRA Dir 4.6: basic numerical types.
- BARR 5.2.b: no `long`. BARR 1.1.c, which allows hardware-specific extensions
  when they are localized, is met.

**Scope.**
- `src/x86/sse2_xxh3.c`, `avx2_xxh3.c` and `avx512_xxh3.c`;
- `src/arm/neon_xxh3.c` and `sve2_xxh3.c`;
- `src/riscv/rvv_xxh3.c`;
- `src/xxh3_cpu.c`.

None of these files is compiled when SIMD is disabled (`XXH3_ENABLE_SIMD=OFF`).
The scalar build is then plain ISO C23 and the `scalar-gcc`/`scalar-clang`
presets prove it with `-pedantic-errors`.

**Reason.** The vector kernels need the compilers' intrinsic functions and
vector types (`<immintrin.h>`, `<arm_neon.h>`, `<arm_sve.h>`,
`<riscv_vector.h>`). Choosing a kernel at run time needs the CPU query
interfaces of the toolchain and of Linux:
- `__builtin_cpu_supports` on x86-64;
- `getauxval` and `HWCAP` bits on AArch64 and RISC-V;
- `prctl` for the RISC-V vector state.

`getauxval` returns `unsigned long`, which is received in a variable of that
type before conversion. The kernels move octets in and out of vector registers
with `memcpy` between octet buffers and vector objects. This is the defined
alternative to casting pointers to vector types (MISRA Rule 11.3, CERT EXP36-C
and EXP39-C).

**Risks.**
- An instruction may execute on a CPU without it.
- A kernel may differ from the specification.
- A kernel may access memory outside its operands.

Related CWE: CWE-119.

**Mitigation.**
- Each kernel is a separate object library compiled with its own
  instruction-set options. Everything else is compiled for the baseline of the
  architecture, without LTO, so that no vector instruction leaks into common
  code.
- A kernel is called only after the CPU query has confirmed both its
  instructions and the operating-system support for its registers.
- `test/kernel_main.c` calls every compiled kernel directly and compares it
  with an independent scalar oracle (12,000 random cases per kernel). The golden
  vectors and the libxxhash differential test run for each forced kernel.
- CI runs these tests on real hardware and under emulation:
  - QEMU for SSE2, AVX2, NEON, five SVE vector lengths and four RVV vector
    lengths;
  - Intel SDE for AVX-512.
- Every `memcpy` length is a compile-time constant equal to the vector size.
  AddressSanitizer runs with exact-extent buffers.

## DEV-03: Integer types of the interface

**Guidelines.** BARR 5.2.a (use the `<stdint.h>` fixed-width types) and BARR
5.2.c (use `char` only for strings). MISRA Dir 4.6 is met: the typedefs state
size and signedness.

**Scope.** `xxh3_u64_t` and `xxh3_u32_t` (`unsigned _BitInt(64)` and
`unsigned _BitInt(32)` in C), and `xxh3_byte_t` (`unsigned char`), in
`inc/libxxh3/xxh3.h`.

**Reason.**
- The exact-width types of `<stdint.h>` are optional in ISO C. A conforming
  implementation without a padding-free 64-bit type has no `uint64_t`, but it
  has `unsigned _BitInt(64)`, whose arithmetic is exactly modulo 2^64 as the
  specification requires.
- Bytes are accessed through `unsigned char` because the character types are
  the only ones that may access any object (C23 6.5). They also keep the code
  correct where `CHAR_BIT` is greater than 8: the specification's octets are
  taken from the low eight bits.

**Risks.** Readers may expect `uint64_t`, and clients may mix the types.

**Mitigation.**
- The typedefs are documented as exact-width, modulo-2^N types.
- `unsigned _BitInt(64)` converts to and from `uint64_t` without loss where
  `uint64_t` exists.
- The example and the tests use the interface types only.

**C++ view.** C++ has no bit-precise integers, so under `__cplusplus` the
same typedefs name `std::uint64_t` and `std::uint32_t` from `<cstdint>`, as
BARR 5.2.a asks. The two views must agree in size, alignment, value range
and calling convention on every target. The psABIs of the supported targets
say that they do: they give `unsigned _BitInt(N)`, for N of 32 and 64, the
layout and the argument passing of the fundamental unsigned type of the same
width. The C++ ABI test (`test/cxx/abi_main.cpp` with `test/abi_c.c`)
checks it on every CI target: it compares the size, alignment and member
offsets of every public type in both views, and calls across the boundary
in both directions with twelve arguments, high bits set, some on the stack.
A C++ program that relies on these typedefs therefore has the same ABI as a
C program. The C view is unchanged.

## DEV-04: Conversion from `void const *` to `xxh3_byte_t const *`

**Guideline.** MISRA Rule 11.5 (advisory): a pointer to `void` should not be
converted to a pointer to an object type.

**Scope.** The single function `xxh3_core_as_bytes()` in `src/xxh3_core.h`.
Every public function converts its input pointer there and nowhere else. The
statement carries an inline cppcheck suppression that names this record.

**Reason.** As with `memcpy`, the interface takes the input to hash as
`void const *`, so that any object can be hashed without a cast in the client.
The hash reads the object's octets through a character type, which C23 defines
for every object type.

**Risks.** Through a converted pointer, code could read outside the object or
through an incompatible type. Related CWEs (Addendum 5, via Rules 11.1 to
11.6): CWE-119, CWE-680 and CWE-822.

**Mitigation.**
- Only a character type is produced, so there is no aliasing issue.
- Every function checks the pointer before the conversion: `NULL` is rejected
  unless the length is zero.
- Every access is bounded by the length argument. The bounds reasoning is
  written next to each access, and the exact-extent tests run under
  AddressSanitizer and Valgrind.

## DEV-05: Complete type for the stream state

**Guideline.** MISRA Dir 4.8 (advisory): hide the implementation of a
structure that a translation unit never dereferences.

**Scope.** `xxh3_stream_t` in `inc/libxxh3/xxh3_stream.h`.

**Reason.** The library allocates no memory (MISRA Dir 4.12), so the client
provides the storage of a stream: on the stack, in static storage or inside its
own objects. That requires a complete type.

**Risks.** Clients may read or modify the members, and changing the layout
changes the ABI.

**Mitigation.**
- The members are documented as private.
- Every function checks the stream before use. It verifies the initialization
  marker and the invariants of the buffered lengths, and returns
  `XXH3_STATUS_INVALID_STATE` on a mismatch. `test/api_main.c` corrupts each
  member and checks the rejection.
- The layout is part of the ABI: a change requires a new major version and a new
  SONAME (see the [release process](../branching_and_release.md)).

## DEV-06: Numerals in the names of specification constants

**Guideline.** BARR 7.1.g: no numbers in variable names that duplicate a value
stated elsewhere.

**Scope.** `g_prime32_1` to `g_prime32_3`, `g_prime64_1` to `g_prime64_5`,
`g_prime_mx1` and `g_prime_mx2` in `src/xxh3_core.c`, and the matching macros.

**Reason.** The names repeat those of the xxHash specification (`PRIME32_1`,
`PRIME64_1`, `PRIME_MX1`, and so on), so that each use can be traced to the
specification by name.

**Risks.** None at run time. A reader could take a numeral for a size.

**Mitigation.** Each constant is documented as the specification constant it
reproduces.

## DEV-07: Host programs

**Guidelines.**
- MISRA C:2025: the Guideline Enforcement Plan covers the library only. In
  particular:
  - Dir 4.12 and Rule 21.3 (dynamic memory);
  - Rule 21.6 (standard input/output);
  - Rule 21.10 (`<time.h>`);
  - Rules 21.19 and 21.20 (`getenv`);
  - Rules 22.1 to 22.6 (files);
  - Rule 13.5 (side effects in the right operand of `&&` and `||`).
- BARR 4.2.a: no header for modules that only define `main()`.
- BARR 5.2.b: `unsigned long long` for `printf` conversions.

**Scope.** The test programs (`test/`), the vector generator
(`test/tools/`), the benchmark (`bench/`) and the example (`example/`). None of
them is part of the library or of a release package, except the example's
source, which is documented as a client program.

**Reason.**
- The programs report through standard output and read their configuration
  from the environment (`XXH3_TEST_REQUIRE_BACKENDS`).
- The vector generator writes a file.
- The benchmark measures time with `clock()`.
- The exact-extent tests allocate buffers of the exact input size with
  `malloc`, so that AddressSanitizer catches a read one octet past the end. A
  static buffer would hide that read.
- The API tests deliberately pass invalid enumeration values. Each such line
  carries an inline clang-tidy suppression naming this record.

**Risks.** Memory leaks or misuse, format-string errors and file-handling
errors in the programs. These would only make a test wrong; they cannot reach
the library. Related CWEs (Addendum 5): CWE-244, CWE-401, CWE-415, CWE-416 and
CWE-789 (dynamic memory), and CWE-119 to CWE-127 and CWE-134 (input/output).

**Mitigation.**
- The programs are compiled with the library's warnings as errors, including
  `-Wformat=2`. Every format string is a literal.
- They pass clang-tidy, including the CERT C checks, and cppcheck without the
  MISRA addon.
- They run under AddressSanitizer with leak detection, under
  UndefinedBehaviorSanitizer, and under Valgrind memcheck with
  `--leak-check=full --errors-for-leak-kinds=all`.
- Every allocation is checked and freed. Every file is closed, and the result of
  closing it is checked.
- No program calls `exit` or `abort`: each one returns from `main()` (BARR
  8.5.b).

## DEV-08: Specification constants at file scope

**Guideline.** MISRA Rule 8.9 (advisory): define an object at block scope when
a single function uses it.

**Scope.** The block of specification constants (`g_prime32_1` to
`g_prime_mx2`) at the top of `src/xxh3_core.c`. A pair of
`cppcheck-suppress-begin`/`-end` comments that names this record encloses the
block.

**Reason.** The specification defines these constants together, and they are
kept as one table that can be compared with it line by line. Moving each
constant into the only function that uses it would scatter the table across the
file.

**Risks.** The constants are visible to the whole file. They are `constexpr`,
so they cannot be modified.

**Mitigation.** The constants have internal linkage and are read-only. Their
values are checked against the specification by the golden vectors and by the
libxxhash differential test.

## DEV-09: Functions and printed pages

**Guideline.** BARR 6.2.b: start each function at the top of a printed page
whenever possible.

**Scope.** All sources.

**Reason.** The code is reviewed on screen, in pull requests and in the
generated documentation. Listings are not printed. Form feeds before each
function would add nothing on screen, and some tools display them as stray
characters.

**Risks.** None at run time.

**Mitigation.**
- Each function starts after a blank line and its Doxygen comment block, which
  separates functions clearly on screen.
- Functions are short: at most 100 lines (BARR 6.2.a, checked by
  `tools/check_style.py`).
