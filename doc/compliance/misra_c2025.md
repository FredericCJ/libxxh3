# MISRA C:2025 guideline enforcement plan

This document lists every directive and rule of MISRA C:2025: how libxxh3
enforces it, and the result. It combines the guideline enforcement plan and
the guideline compliance summary described by MISRA Compliance:2020. The
deviations it cites are recorded in the [deviation register](deviations.md).

Guideline titles are not reproduced. Each guideline is identified by its number
and a short description in our own words. The licensed MISRA C:2025 document is
the reference for the exact wording.

> **No formal compliance claim.** The checks below use open-source tools.
> None of them is certified to cover MISRA C:2025, and cppcheck implements
> the MISRA C:2012 numbering. The project therefore makes no claim of MISRA
> compliance. This plan records the evidence and the deviations, so that an
> assessment with a qualified checker could start from it.

## Scope

- **Library:** the public headers in `inc/libxxh3/` and the sources in `src/`.
  Every guideline applies.
- **Host programs:** the tests, the vector generator, the benchmark and the
  example. They follow the same rules wherever practical. Deviation DEV-07
  records the exceptions: standard input/output, dynamic memory and the clock.
- **Language edition:** ISO C23, which is beyond the C90 to C18 editions
  that MISRA C:2025 addresses (deviation DEV-01). The guidelines are applied
  to the C23 features by analogy:
  - `unsigned _BitInt(N)` is essentially unsigned and has width N;
  - `constexpr` objects are constant objects;
  - `bool`, `true` and `false` are essentially Boolean;
  - the `static_assert` keyword is treated like `_Static_assert`.
- **Categories:** no guideline is re-categorized. Advisory guidelines are
  followed like required ones: every departure is a recorded deviation.
  Nothing is disregarded silently.

## Enforcement methods

| Code | Method | Configuration | When |
| --- | --- | --- | --- |
| CC | GCC 15 and Clang 21, `-std=c23`, extensions off, warnings as errors | `cmake/Xxh3Warnings.cmake` | Every build |
| CP | cppcheck 2.19 with its MISRA addon, on three targets: x86-64, AArch64 and RISC-V | `tools/run_cppcheck.py`, `tools/analysis/cppcheck_suppressions.txt` | CI `lint` job |
| CT | clang-tidy 21: CERT, bugprone, clang-analyzer, misc, readability | `.clang-tidy` | CI `lint` job |
| GA | GCC static analyzer (`-fanalyzer`) | `analyzer` preset | CI `analyzer` job |
| ST | clang-format 21 (layout) and `tools/check_style.py` (BARR-C:2018 rules) | `.clang-format` | pre-commit hook, CI `style` job |
| RT | Run-time testing: golden vectors, kernel oracle, API contract, libxxhash differential test, AddressSanitizer, UndefinedBehaviorSanitizer, Valgrind, line coverage of at least 95 % | `test/` | CI test jobs |
| RV | Review of every change against this plan | pull-request template | Every pull request |

The tools of CC, CP, CT and ST are themselves tested in CI. Each one must
report the faults seeded into a fixture of `test/gates/`, with exactly the
expected diagnostics, and nothing on a compliant twin; for CP, the fixture
breaks Rules 15.5, 15.6 and 17.8. A second CP fixture records a limit of
the tool: it breaks Rules 10.4 and 12.2 on `unsigned _BitInt(64)`
operands, which cppcheck does not report, and on `unsigned long long`
ones, which it reports (see *C23 adaptations*). These gate tests show that each tool runs
with its configuration; they do not qualify the tool (see the "Gate tests"
section of `doc/ci_cd.md`).

Run-time testing covers:
- x86-64, natively and under QEMU (SSE2 and AVX2 CPU models) and Intel SDE
  (AVX-512 CPU models);
- AArch64, natively and under QEMU, with NEON and five SVE vector lengths;
- RISC-V 64, under QEMU, without the vector extension and with four vector
  lengths;
- big-endian s390x and 32-bit i686, under QEMU.

### cppcheck rule numbers

cppcheck reports MISRA C:2012 numbers. Where the number differs in
MISRA C:2025, this plan reads the cppcheck result as follows:

| MISRA C:2025 | cppcheck (MISRA C:2012) |
| --- | --- |
| Dir 1.2 | Rule 1.2 |
| Rule 5.10 | Rule 21.2 |
| Rule 11.4 | Rules 11.4 and 11.7 |
| Rule 17.5 | Rule 17.6 |
| Rule 20.15 | Rule 21.1 |

Guidelines that cppcheck does not implement are enforced by the other methods
in the table. Most of them are new in MISRA C:2025 or cover features that the
code does not use.

### Analysis-scope suppressions

The following suppressions are not deviations. The code complies, but the
analysis cannot see it. Each one is written, with its reason, in
`tools/analysis/cppcheck_suppressions.txt`.

| Guideline | Files | Reason |
| --- | --- | --- |
| Rule 8.7 | `src/xxh3.c`, `src/xxh3_stream.c`, `src/xxh3_backend.c` | These functions are the public interface, called by client code that the analysis does not see. |
| Rule 17.3 | All | cppcheck does not read the system headers, so it cannot see the declarations of standard and intrinsic functions. C23 has no implicit declarations, and both compilers reject them. |
| Rule 2.5 | ISA kernel headers, `src/xxh3_cpu.c`, `src/xxh3_dispatch.c` | These macros are used by a configuration other than the one analysed, such as another ISA or a build without SIMD. |
| Rule 5.9 | `src/xxh3_core.h` | The guideline allows inline functions with internal linkage to be defined in a header. cppcheck does not implement that exception. |

All other suppressions are inline, and each one names a deviation:
- Rule 11.5 in `src/xxh3_core.h` (DEV-04);
- Rule 8.9 in `src/xxh3_core.c` (DEV-08).

## C23 adaptations

MISRA C:2025 addresses C90 to C18 (deviation DEV-01). The guidelines below
meet a C23 construct of the library, and are applied to it by analogy, as
*Scope* states. For each one, the table says how it is applied, and which
automatic checks see the C23 construct. `tools/compliance_summary.py`
lists them in the compliance summary of each release.

| Guideline | C23 construct | Applied as | Automatic checks of the construct |
| --- | --- | --- | --- |
| Rule 1.1 | The C23 edition | Deviation DEV-01 | CC: `-std=c23` without extensions; `-pedantic-errors` in the portable builds |
| Dir 1.1 | `unsigned _BitInt(N)` | Its padding bits and `BITINT_MAXWIDTH` are implementation-defined: see *Implementation-defined behaviour* | RT: big-endian s390x, 32-bit i686, and the limb multiplication that replaces `unsigned _BitInt(128)` |
| Dir 4.6 | `unsigned _BitInt(N)` | A type of explicit width and signedness, like the `<stdint.h>` types; `xxh3_u64_t` and `xxh3_u32_t` name it (DEV-03) | None: review |
| Dir 4.7, Rule 17.7 | `[[nodiscard]]` | Every function that returns a status code is `[[nodiscard]]` | CC: the compilers reject an unused status code |
| Rule 10.1, Rule 10.3, Rule 10.4, Rule 10.5, Rule 10.6, Rule 10.7, Rule 10.8 | `unsigned _BitInt(N)`; `bool` | `unsigned _BitInt(N)` is essentially unsigned, of width N; `bool` is essentially Boolean | CP analyses no expression with a `_BitInt` operand, and reports nothing on them (gate fixture `test/gates/misra_bitint.c`). CC: `-Wconversion` and `-Wsign-conversion` report implicit conversions that may change a value or its sign, which covers part of Rules 10.3 and 10.4. The rest is review |
| Rule 12.2 | `unsigned _BitInt(N)` | The shift amount is below N | CP does not check these shifts (gate fixture `test/gates/misra_bitint.c`). RT: UndefinedBehaviorSanitizer reports an out-of-range shift of an `unsigned _BitInt(N)`, on the paths that the tests run. Review: every shift amount is a constant or is masked below N |
| Rule 14.4, Rule 16.7 | `bool`, `true`, `false` | Keywords of type `bool`, essentially Boolean like the `<stdbool.h>` macros of C99 | CP |
| Rule 8.9 | `constexpr` | A `constexpr` object is a constant object; the specification constants are `constexpr` at file scope (DEV-08) | CP |

## Implementation-defined behaviour (Dir 1.1)

The behaviour of the compilers is documented in the GCC manual, chapter
[C Implementation-Defined Behavior](https://gcc.gnu.org/onlinedocs/gcc/C-Implementation.html).
Clang follows the same choices on the supported targets. The library depends on
the following implementation-defined aspects.

| Aspect | Dependence | Control |
| --- | --- | --- |
| `BITINT_MAXWIDTH` | `unsigned _BitInt(128)` is used for the 64×64→128 product only when `BITINT_MAXWIDTH >= 128`. | Otherwise, or with `XXH3_FORCE_LIMB_MULTIPLICATION`, four 32-bit limb products compute the same value. The `limb` and `i686-limb` presets test that path. |
| `CHAR_BIT` | The portable code takes the eight low-order bits of each `unsigned char` as an octet, so it works for any `CHAR_BIT`. | The SIMD kernels stop the build unless `CHAR_BIT` is 8. |
| Padding bits of `unsigned _BitInt(64)` | The portable code never reads object representations. | Each SIMD kernel asserts at compile time that a 64-bit lane occupies exactly eight octets. |
| Byte order | The portable code composes values from octets with shifts. | The SIMD kernels, and the CMake probe that enables them, stop the build on a big-endian target. The s390x tests check the portable code on a big-endian target. |
| Integer type compatible with each enumeration | Only the enumerator values are used, all small and non-negative. | The counts derived from the last enumerator are checked by `static_assert`. |
| Width of `size_t` | Lengths are converted to `xxh3_u64_t`. The specification hashes lengths modulo 2^64. | The conversion is exact on every target where `SIZE_MAX` does not exceed 2^64 − 1, which includes all supported targets. |
| CPU query | `__builtin_cpu_supports`, `getauxval`, `prctl` and the Linux `HWCAP` bits (DEV-02). | Each kernel is enabled only after both its instructions and the operating-system support for its registers are confirmed. |
| Intrinsic functions and vector types | Compiler-specific (DEV-02). | Isolated in the kernel files and compiled with kernel-specific options. |

## Summary

| Category | Guidelines |
| --- | --- |
| Mandatory | 22 |
| Required | 154 |
| Advisory | 46 |
| Disapplied | 1 |
| **Total** | **223** |

| Status | Guidelines |
| --- | --- |
| Compliant | 143 |
| Compliant (feature not used) | 72 |
| Deviation | 7 (Dir 1.2, Dir 4.6, Dir 4.8, Rule 1.1, Rule 8.9, Rule 11.5, Rule 21.15) |
| Disapplied | 1 (Rule 15.5) |

**Compliant (not used)** means that the code contains no construct to which the
guideline applies, such as threads, unions, bit-fields or `goto`. The enforcing
tools still report any construct that would bring the guideline into play.

## Guidelines

The analysis column gives the decidability and the scope of each rule, as
MISRA C:2025 classifies them: D (decidable), U (undecidable), TU (single
translation unit), Sys (system).

| Guideline | Category | Analysis | Subject (paraphrased) | Enforcement | Status | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| Dir 1.1 | Required | — | Implementation-defined behaviour that affects the output is documented | RV | Compliant | See *Implementation-defined behaviour* below. C23: see *C23 adaptations*. |
| Dir 1.2 | Advisory | — | Language extensions kept to a minimum | CP (1.2), RV | Deviation DEV-02 | Only in the SIMD kernels and the CPU query. |
| Dir 2.1 | Required | — | Every source file compiles without errors | CC | Compliant |  |
| Dir 3.1 | Required | — | Code is traceable to documented requirements | RV, RT | Compliant | Requirements: the xxHash specification v0.2.0 and the API contract of the public headers. |
| Dir 4.1 | Required | — | Run-time failures are minimized | RT, GA, CT, CP | Compliant | Status codes, validated arguments and streams. |
| Dir 4.2 | Advisory | — | Assembly language is documented | RV | Compliant (not used) | No assembly language. |
| Dir 4.3 | Required | — | Assembly language is encapsulated and isolated | RV | Compliant (not used) | No assembly language. |
| Dir 4.4 | Advisory | — | No code is disabled by commenting it out | RV | Compliant |  |
| Dir 4.5 | Advisory | — | Identifiers visible together are typographically distinct | CT, RV | Compliant |  |
| Dir 4.6 | Advisory | — | Size- and signedness-specific typedefs replace basic numeric types | RV | Deviation DEV-02 | `unsigned long` and `int` results of `getauxval` and `prctl` only. C23: see *C23 adaptations*. |
| Dir 4.7 | Required | — | Returned error information is tested | CC, CP (17.7) | Compliant | `[[nodiscard]]` on every status code. C23: see *C23 adaptations*. |
| Dir 4.8 | Advisory | — | Structures never dereferenced in a unit have hidden layouts | RV | Deviation DEV-05 | `xxh3_stream_t` is complete. |
| Dir 4.9 | Advisory | — | Functions are preferred to function-like macros | ST, RV | Compliant | No function-like macro. |
| Dir 4.10 | Required | — | Headers are protected against repeated inclusion | ST | Compliant |  |
| Dir 4.11 | Required | — | Arguments passed to library functions are valid | RV, GA, RT | Compliant | Every `memcpy` length is bounded by its destination. |
| Dir 4.12 | Required | — | No dynamic memory allocation | CP (21.3), RV | Compliant | Host programs: DEV-07. |
| Dir 4.13 | Advisory | — | Resource operations are called in the intended sequence | RT, RV | Compliant | Streams are initialized before use (marker). |
| Dir 4.14 | Required | — | Values from external sources are validated | RT, RV | Compliant | Every API argument and stream is checked. |
| Dir 4.15 | Required | — | Floating-point evaluation cannot silently produce infinities or NaNs | RV | Compliant (not used) | No floating point. |
| Dir 5.1 | Required | — | No data races between threads | CT, RV | Compliant | No writable static storage; all state belongs to the caller. |
| Dir 5.2 | Required | — | No deadlocks between threads | RV | Compliant (not used) | No locks. |
| Dir 5.3 | Required | — | No dynamic thread creation | RV | Compliant (not used) | No threads. |
| Rule 1.1 | Required | D, TU | Standard syntax, constraints and translation limits are respected | CC | Deviation DEV-01 | ISO C23, beyond the C11 scope of the guidelines. C23: see *C23 adaptations*. |
| Rule 1.3 | Required | U, Sys | No undefined or critical unspecified behaviour | RT, GA, CT, CP | Compliant |  |
| Rule 1.4 | Required | D, TU | No emergent language features | CP, RV | Compliant | No Annex K interface. |
| Rule 1.5 | Required | U, Sys | No obsolescent language features | CC, CP, RV | Compliant |  |
| Rule 2.1 | Required | U, Sys | No unreachable code | CC, CT, RV | Compliant |  |
| Rule 2.2 | Required | U, Sys | No dead code | CP | Compliant |  |
| Rule 2.3 | Advisory | D, Sys | No unused type declarations | CP | Compliant |  |
| Rule 2.4 | Advisory | D, Sys | No unused tag declarations | CP | Compliant |  |
| Rule 2.5 | Advisory | D, Sys | No unused macro definitions | CP | Compliant | Analysis-scope suppressions: see below. |
| Rule 2.6 | Advisory | D, TU | No unused labels | CC | Compliant |  |
| Rule 2.7 | Advisory | D, TU | No unused parameters | CC, CP | Compliant |  |
| Rule 2.8 | Advisory | D, Sys | No unused object definitions | CC, RV | Compliant |  |
| Rule 3.1 | Required | D, TU | No comment opener inside a comment | ST, CP | Compliant |  |
| Rule 3.2 | Required | D, TU | No line splicing in line comments | CC | Compliant |  |
| Rule 4.1 | Required | D, TU | Octal and hexadecimal escape sequences are terminated | CP | Compliant |  |
| Rule 4.2 | Advisory | D, TU | No trigraphs | CP | Compliant |  |
| Rule 5.1 | Required | D, Sys | External identifiers are distinct | CP, ST | Compliant |  |
| Rule 5.2 | Required | D, TU | Identifiers in one scope and name space are distinct | CP | Compliant |  |
| Rule 5.3 | Required | D, TU | Inner-scope identifiers do not hide outer ones | CC, CT | Compliant |  |
| Rule 5.4 | Required | D, TU | Macro identifiers are distinct | CP | Compliant |  |
| Rule 5.5 | Required | D, TU | Identifiers are distinct from macro names | CP | Compliant |  |
| Rule 5.6 | Required | D, Sys | Typedef names are unique | CP | Compliant |  |
| Rule 5.7 | Required | D, Sys | Tag names are unique | CP | Compliant |  |
| Rule 5.8 | Required | D, Sys | Identifiers with external linkage are unique | CP | Compliant |  |
| Rule 5.9 | Advisory | D, Sys | Identifiers with internal linkage are unique | CP | Compliant | Inline functions of `xxh3_core.h` use the exception for header inline functions. |
| Rule 5.10 | Required | D, TU | No reserved identifier or macro name is declared | CT, CP (21.2) | Compliant |  |
| Rule 6.1 | Required | D, TU | Bit-fields have appropriate types | CP | Compliant (not used) | No bit-fields. |
| Rule 6.2 | Required | D, TU | No single-bit signed bit-fields | CP | Compliant (not used) | No bit-fields. |
| Rule 6.3 | Required | D, TU | No bit-fields in unions | RV | Compliant (not used) | No bit-fields. |
| Rule 7.1 | Required | D, TU | No octal constants | CP | Compliant |  |
| Rule 7.2 | Required | D, TU | Unsigned integer constants have a `U` suffix | CP | Compliant |  |
| Rule 7.3 | Required | D, TU | No lowercase `l` in literal suffixes | CP | Compliant |  |
| Rule 7.4 | Required | D, TU | String literals go only to pointers to const char | CC, CP | Compliant |  |
| Rule 7.5 | Mandatory | D, TU | Integer-constant macro arguments have the proper form | RV | Compliant (not used) | Not used. |
| Rule 7.6 | Required | D, TU | No small-integer minimum-width constant macros | RV | Compliant (not used) | Not used. |
| Rule 8.1 | Required | D, TU | Types are stated explicitly | CC, CP | Compliant |  |
| Rule 8.2 | Required | D, TU | Function types are prototypes with named parameters | CC, CP | Compliant |  |
| Rule 8.3 | Required | D, Sys | All declarations use the same names and qualifiers | CT, CC | Compliant |  |
| Rule 8.4 | Required | D, TU | A compatible declaration is visible at each external definition | CC, CP | Compliant |  |
| Rule 8.5 | Required | D, Sys | Each external object or function is declared once, in one file | CP, CC | Compliant |  |
| Rule 8.6 | Required | D, Sys | Each external identifier has exactly one definition | CP, CC | Compliant |  |
| Rule 8.7 | Advisory | D, Sys | Objects and functions used by one unit have internal linkage | CP | Compliant | Analysis-scope suppressions: see below. |
| Rule 8.8 | Required | D, TU | Internal linkage is declared with `static` everywhere | CP | Compliant |  |
| Rule 8.9 | Advisory | D, Sys | Objects used by one function are defined in it | CP | Deviation DEV-08 | Specification constants only. C23: see *C23 adaptations*. |
| Rule 8.10 | Required | D, TU | Inline functions have internal linkage | CP | Compliant |  |
| Rule 8.11 | Advisory | D, TU | External arrays have an explicit size | CP | Compliant |  |
| Rule 8.12 | Required | D, TU | Implicit enumerator values are unique | CP | Compliant |  |
| Rule 8.13 | Advisory | U, Sys | Pointers point to const-qualified types when possible | CP, CT | Compliant |  |
| Rule 8.14 | Required | D, TU | No `restrict` qualifier | CP | Compliant |  |
| Rule 8.15 | Required | D, Sys | Explicit alignments agree across declarations | RV | Compliant (not used) | No alignment specifier. |
| Rule 8.16 | Advisory | D, TU | No alignment specification of zero | RV | Compliant (not used) | No alignment specifier. |
| Rule 8.17 | Advisory | D, TU | At most one alignment specifier per declaration | RV | Compliant (not used) | No alignment specifier. |
| Rule 8.18 | Required | D, TU | No tentative definitions in headers | CC, RV | Compliant |  |
| Rule 8.19 | Advisory | D, TU | No external declarations in source files | CC, RV | Compliant |  |
| Rule 9.1 | Mandatory | U, Sys | Automatic objects are set before being read | CC, GA, RT | Compliant |  |
| Rule 9.2 | Required | D, TU | Aggregate initializers are enclosed in braces | CP | Compliant |  |
| Rule 9.3 | Required | D, TU | Arrays are not partially initialized | CP | Compliant | `{ 0 }` is the only short form, as the rule allows. |
| Rule 9.4 | Required | D, TU | Each element is initialized at most once | CP | Compliant |  |
| Rule 9.5 | Required | D, TU | Arrays with designated initializers state their size | CP | Compliant |  |
| Rule 9.6 | Required | D, TU | Chained designators are used throughout an initializer | RV | Compliant (not used) | Not used. |
| Rule 9.7 | Mandatory | U, Sys | Atomic objects are initialized before access | RV | Compliant (not used) | No atomics. |
| Rule 10.1 | Required | D, TU | Operands have appropriate essential types | CP, CC, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.2 | Required | D, TU | Character arithmetic is appropriate | CP | Compliant |  |
| Rule 10.3 | Required | D, TU | No assignment to a narrower or different essential type | CP, CC, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.4 | Required | D, TU | Arithmetic operands share an essential type category | CP, CC, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.5 | Advisory | D, TU | Casts go to appropriate essential types | CP, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.6 | Required | D, TU | Composite expressions are not assigned to wider types | CP, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.7 | Required | D, TU | Composite operands are not widened implicitly | CP, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 10.8 | Required | D, TU | Composite expressions are not cast to other categories or wider types | CP, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 11.1 | Required | D, TU | No conversions involving function pointers | CP | Compliant (not used) | No function pointers in the library. |
| Rule 11.2 | Required | D, TU | No conversions involving pointers to incomplete types | CP | Compliant |  |
| Rule 11.3 | Required | D, TU | No casts between pointers to different object types | CP | Compliant | Vector data moves through `memcpy` (DEV-02). |
| Rule 11.4 | Required | D, TU | No conversions between object pointers and arithmetic types | CP (11.4, 11.7) | Compliant |  |
| Rule 11.5 | Advisory | D, TU | No conversion from pointer to void to pointer to object | CP | Deviation DEV-04 | One function. |
| Rule 11.6 | Required | D, TU | No casts between pointer to void and arithmetic types | CP | Compliant |  |
| Rule 11.8 | Required | D, TU | Casts do not remove const or volatile | CC, CP | Compliant |  |
| Rule 11.9 | Required | D, TU | `NULL` is the only integer null pointer constant | CP | Compliant |  |
| Rule 11.10 | Required | D, TU | No `_Atomic` on `void` | RV | Compliant (not used) | No atomics. |
| Rule 11.11 | Required | D, TU | Pointers are compared with NULL explicitly | CP (10.1, 14.4), RV | Compliant |  |
| Rule 12.1 | Advisory | D, TU | Operator precedence is explicit | CP, ST | Compliant |  |
| Rule 12.2 | Required | U, Sys | Shift amounts are within the operand width | CP, RT, RV | Compliant | C23: see *C23 adaptations*. |
| Rule 12.3 | Advisory | D, TU | No comma operator | CP, CC | Compliant |  |
| Rule 12.4 | Advisory | D, TU | Constant expressions do not wrap around | CP | Compliant |  |
| Rule 12.5 | Mandatory | D, TU | `sizeof` is not applied to array parameters | CC | Compliant |  |
| Rule 12.6 | Required | D, TU | Members of atomic aggregates are not accessed directly | RV | Compliant (not used) | No atomics. |
| Rule 13.1 | Required | U, Sys | Initializer lists have no persistent side effects | CP | Compliant |  |
| Rule 13.2 | Required | U, Sys | Results do not depend on evaluation order | CC, RV | Compliant |  |
| Rule 13.3 | Advisory | D, TU | `++` and `--` have no other side effect in their expression | CP | Compliant |  |
| Rule 13.4 | Advisory | D, TU | Results of assignments are not used | CP, CC | Compliant |  |
| Rule 13.5 | Required | U, Sys | Right operands of logical AND and OR have no persistent side effects | CP | Compliant | Host programs: DEV-07. |
| Rule 13.6 | Required | D, TU | Operands of `sizeof` have no side effects | CP | Compliant |  |
| Rule 14.1 | Required | U, Sys | Loop counters are not floating-point | CP | Compliant |  |
| Rule 14.2 | Required | U, Sys | `for` loops are well-formed | CP | Compliant |  |
| Rule 14.3 | Required | U, Sys | Controlling expressions are not invariant | CC, CP, RV | Compliant |  |
| Rule 14.4 | Required | D, TU | Controlling expressions are essentially Boolean | CP | Compliant | C23: see *C23 adaptations*. |
| Rule 15.1 | Advisory | D, TU | No `goto` | ST, CP | Compliant |  |
| Rule 15.2 | Required | D, TU | `goto` jumps forward in the same function | CP | Compliant (not used) | No `goto`. |
| Rule 15.3 | Required | D, TU | `goto` targets a label in an enclosing block | CP | Compliant (not used) | No `goto`. |
| Rule 15.4 | Advisory | D, TU | At most one `break` or `goto` ends a loop | CP | Compliant |  |
| Rule 15.5 | Disapplied | D, TU | Single point of exit | ST (BARR 6.2.c) | Disapplied | Disapplied by MISRA C:2025; every function still has one exit. |
| Rule 15.6 | Required | D, TU | Bodies are compound statements | CP, ST | Compliant | clang-format inserts the braces. |
| Rule 15.7 | Required | D, TU | `if ... else if` chains end with `else` | CP | Compliant |  |
| Rule 16.1 | Required | D, TU | `switch` statements are well-formed | CP | Compliant |  |
| Rule 16.2 | Required | D, TU | Case labels are directly in the `switch` body | CP | Compliant |  |
| Rule 16.3 | Required | D, TU | Every clause ends with `break` | CP, CC | Compliant |  |
| Rule 16.4 | Required | D, TU | Every `switch` has a `default` label | CP, CC | Compliant |  |
| Rule 16.5 | Required | D, TU | `default` is the first or last label | CP | Compliant |  |
| Rule 16.6 | Required | D, TU | Every `switch` has at least two clauses | CP | Compliant |  |
| Rule 16.7 | Required | D, TU | `switch` expressions are not essentially Boolean | CP | Compliant | C23: see *C23 adaptations*. |
| Rule 17.1 | Required | D, TU | No `<stdarg.h>` features | CP | Compliant |  |
| Rule 17.2 | Required | U, Sys | No recursion | CP, CT | Compliant |  |
| Rule 17.3 | Mandatory | D, TU | No implicit function declarations | CC | Compliant | Analysis-scope suppressions: see below. |
| Rule 17.4 | Mandatory | D, TU | Non-void functions return a value on every path | CC | Compliant |  |
| Rule 17.5 | Required | U, Sys | Array arguments have enough elements | CP (17.6), RV | Compliant | No array parameters in the interface. |
| Rule 17.7 | Required | D, TU | Return values of non-void functions are used | CC, CP | Compliant | C23: see *C23 adaptations*. |
| Rule 17.8 | Advisory | U, Sys | Parameters are not modified | CP | Compliant |  |
| Rule 17.9 | Mandatory | U, Sys | `_Noreturn` functions do not return | RV | Compliant (not used) | Not used. |
| Rule 17.10 | Required | D, TU | `_Noreturn` functions return `void` | RV | Compliant (not used) | Not used. |
| Rule 17.11 | Advisory | U, Sys | Functions that never return are declared `_Noreturn` | RV | Compliant (not used) | Every function returns. |
| Rule 17.12 | Advisory | D, TU | Function identifiers appear only with `&` or a call | RV | Compliant |  |
| Rule 17.13 | Required | D, TU | No qualified function types | RV | Compliant (not used) | Not used. |
| Rule 18.1 | Required | U, Sys | Pointer arithmetic stays within one array | RT, RV | Compliant | Indexing only, checked by AddressSanitizer. |
| Rule 18.2 | Required | U, Sys | Pointer subtraction only within one array | RV | Compliant (not used) | Not used. |
| Rule 18.3 | Required | U, Sys | Relational pointer comparison only within one object | RV | Compliant (not used) | Not used. |
| Rule 18.4 | Advisory | D, TU | No `+`, `-`, `+=` or `-=` on pointers | CP | Compliant |  |
| Rule 18.5 | Advisory | D, TU | At most two levels of pointer nesting | CP | Compliant |  |
| Rule 18.6 | Required | U, Sys | Addresses of automatic objects do not outlive them | CC, GA | Compliant |  |
| Rule 18.7 | Required | D, TU | No flexible array members | CP | Compliant (not used) | Not used. |
| Rule 18.8 | Required | D, TU | No variable-length arrays | CC, CP | Compliant |  |
| Rule 18.9 | Required | D, TU | No array-to-pointer conversion of temporary objects | RV | Compliant (not used) | Not used. |
| Rule 18.10 | Mandatory | D, TU | No pointers to variably-modified array types | CC | Compliant (not used) | Not used. |
| Rule 19.1 | Mandatory | U, Sys | No copy or assignment to overlapping objects | RT, RV | Compliant |  |
| Rule 19.2 | Advisory | D, TU | No `union` keyword | CP | Compliant (not used) | No unions. |
| Rule 19.3 | Required | U, Sys | Union members are read only after being set | RV | Compliant (not used) | No unions. |
| Rule 20.1 | Advisory | D, TU | `#include` follows only directives and comments | CP | Compliant |  |
| Rule 20.2 | Required | D, TU | No quote, backslash or comment opener in header names | CP | Compliant |  |
| Rule 20.3 | Required | D, TU | `#include` names `<file>` or `"file"` | CP | Compliant |  |
| Rule 20.4 | Required | D, TU | No macro named like a keyword | CP | Compliant |  |
| Rule 20.5 | Advisory | D, TU | No `#undef` | CP | Compliant |  |
| Rule 20.6 | Required | D, TU | No directive-like tokens in macro arguments | RV | Compliant (not used) | No function-like macro. |
| Rule 20.7 | Required | D, TU | Macro parameters are parenthesized in expansions | CP | Compliant (not used) | No function-like macro. |
| Rule 20.8 | Required | D, TU | `#if` and `#elif` conditions are 0 or 1 | CP | Compliant |  |
| Rule 20.9 | Required | D, TU | Identifiers in `#if` and `#elif` are defined | CC, CP | Compliant |  |
| Rule 20.10 | Advisory | D, TU | No `#` or `##` operators | CP | Compliant |  |
| Rule 20.11 | Required | D, TU | A `#` operand is not followed by `##` | CP | Compliant (not used) | Not used. |
| Rule 20.12 | Required | D, TU | Parameters used with `#` or `##` are not also expanded | CP | Compliant (not used) | Not used. |
| Rule 20.13 | Required | D, TU | Lines starting with `#` are valid directives | CP, CC | Compliant |  |
| Rule 20.14 | Required | D, TU | Conditional directives stay in the file of their `#if` | CP | Compliant |  |
| Rule 20.15 | Required | D, TU | No `#define` or `#undef` of reserved identifiers | CP (21.1), CT | Compliant |  |
| Rule 21.3 | Required | D, TU | No `<stdlib.h>` memory allocation | CP | Compliant | Host programs: DEV-07. |
| Rule 21.4 | Required | D, TU | No `<setjmp.h>` | CP | Compliant |  |
| Rule 21.5 | Required | D, TU | No `<signal.h>` | CP | Compliant |  |
| Rule 21.6 | Required | D, TU | No standard input/output functions | CP | Compliant | Host programs: DEV-07. |
| Rule 21.7 | Required | D, TU | No `atof`, `atoi`, `atol` or `atoll` | CP | Compliant |  |
| Rule 21.8 | Required | D, TU | No `<stdlib.h>` termination functions | CP | Compliant |  |
| Rule 21.9 | Required | D, TU | No `bsearch` or `qsort` | CP | Compliant |  |
| Rule 21.10 | Required | D, TU | No `<time.h>` date and time functions | CP | Compliant | Benchmark: DEV-07. |
| Rule 21.11 | Advisory | D, TU | No `<tgmath.h>` | CP | Compliant |  |
| Rule 21.12 | Required | D, TU | No `<fenv.h>` exception handling | CP | Compliant |  |
| Rule 21.13 | Mandatory | U, Sys | `<ctype.h>` arguments are valid | RV | Compliant (not used) | Not used. |
| Rule 21.14 | Required | U, Sys | `memcmp` does not compare strings | CP | Compliant (not used) | Not used in the library. |
| Rule 21.15 | Required | D, TU | `memcpy`, `memmove` and `memcmp` take compatible pointer types | CP | Deviation DEV-02 | Octets to and from vector objects in the kernels. |
| Rule 21.16 | Required | D, TU | `memcmp` compares only suitable essential types | CP | Compliant (not used) | Not used in the library. |
| Rule 21.17 | Mandatory | U, Sys | `<string.h>` functions stay within their objects | RT, RV | Compliant |  |
| Rule 21.18 | Mandatory | U, Sys | `size_t` arguments of `<string.h>` functions are valid | RT, RV | Compliant |  |
| Rule 21.19 | Mandatory | U, Sys | Pointers from `getenv` and similar functions are treated as const | CP | Compliant (not used) | Host programs: DEV-07. |
| Rule 21.20 | Mandatory | U, Sys | Pointers from certain library functions are not reused after the next call | CP | Compliant (not used) | Host programs: DEV-07. |
| Rule 21.21 | Required | D, TU | No `system` | CP | Compliant |  |
| Rule 21.22 | Mandatory | D, TU | `<tgmath.h>` operands have appropriate essential types | RV | Compliant (not used) | Not used. |
| Rule 21.23 | Required | D, TU | `<tgmath.h>` operands share one type | RV | Compliant (not used) | Not used. |
| Rule 21.24 | Required | D, TU | No `rand` or `srand` | RV | Compliant |  |
| Rule 21.25 | Required | D, TU | Memory synchronization is sequentially consistent | RV | Compliant (not used) | No atomics. |
| Rule 21.26 | Required | U, Sys | `mtx_timedlock` only on timed mutexes | RV | Compliant (not used) | No threads. |
| Rule 22.1 | Required | U, Sys | Dynamically obtained resources are released | RT | Compliant (not used) | Library: none. Host programs: DEV-07. |
| Rule 22.2 | Mandatory | U, Sys | Only allocated memory is freed, once | RT | Compliant (not used) | Library: none. Host programs: DEV-07. |
| Rule 22.3 | Required | U, Sys | A file is not open for reading and writing on two streams | RV | Compliant (not used) | Not used. |
| Rule 22.4 | Mandatory | U, Sys | No writes to read-only streams | RV | Compliant (not used) | Not used. |
| Rule 22.5 | Mandatory | U, Sys | `FILE` objects are not dereferenced | CP | Compliant (not used) | Not used in the library. |
| Rule 22.6 | Mandatory | U, Sys | Streams are not used after closing | RV | Compliant (not used) | Not used in the library. |
| Rule 22.7 | Required | U, Sys | `EOF` is compared only with unmodified return values | CP | Compliant (not used) | Not used. |
| Rule 22.8 | Required | U, Sys | `errno` is cleared before errno-setting calls | CP | Compliant (not used) | Not used. |
| Rule 22.9 | Required | U, Sys | `errno` is tested after errno-setting calls | CP | Compliant (not used) | Not used. |
| Rule 22.10 | Required | U, Sys | `errno` is tested only after errno-setting calls | CP | Compliant (not used) | Not used. |
| Rule 22.11 | Required | U, Sys | Threads are joined or detached once | RV | Compliant (not used) | No threads. |
| Rule 22.12 | Mandatory | U, Sys | Thread objects are accessed only through library functions | RV | Compliant (not used) | No threads. |
| Rule 22.13 | Required | D, TU | Thread objects have appropriate storage duration | RV | Compliant (not used) | No threads. |
| Rule 22.14 | Mandatory | U, Sys | Synchronization objects are initialized before use | RV | Compliant (not used) | No threads. |
| Rule 22.15 | Required | U, Sys | Synchronization objects outlive their threads | RV | Compliant (not used) | No threads. |
| Rule 22.16 | Required | U, Sys | Threads unlock the mutexes they lock | RV | Compliant (not used) | No threads. |
| Rule 22.17 | Required | U, Sys | Only locked mutexes are unlocked or waited on | RV | Compliant (not used) | No threads. |
| Rule 22.18 | Required | U, Sys | No recursive locking of non-recursive mutexes | RV | Compliant (not used) | No threads. |
| Rule 22.19 | Required | U, Sys | A condition variable is used with one mutex | RV | Compliant (not used) | No threads. |
| Rule 22.20 | Mandatory | U, Sys | Thread-specific storage is created before use | RV | Compliant (not used) | No threads. |
| Rule 23.1 | Advisory | D, TU | Generic selections come from macro expansions | RV | Compliant (not used) | No generic selection. |
| Rule 23.2 | Required | D, TU | Generic selections outside macros have no side effects | RV | Compliant (not used) | No generic selection. |
| Rule 23.3 | Advisory | D, TU | Generic selections have a non-default association | RV | Compliant (not used) | No generic selection. |
| Rule 23.4 | Required | D, TU | Generic associations list appropriate types | RV | Compliant (not used) | No generic selection. |
| Rule 23.5 | Advisory | D, TU | Generic selections avoid implicit pointer conversions | RV | Compliant (not used) | No generic selection. |
| Rule 23.6 | Required | D, TU | Controlling expressions match their standard type | RV | Compliant (not used) | No generic selection. |
| Rule 23.7 | Advisory | D, TU | Macro generic selections evaluate the argument once | RV | Compliant (not used) | No generic selection. |
| Rule 23.8 | Required | D, TU | `default` is the first or last association | RV | Compliant (not used) | No generic selection. |
