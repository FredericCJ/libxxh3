# BARR-C:2018 compliance matrix

This matrix lists every rule of the Barr Group *Embedded C Coding Standard*
(BARR-C:2018), how libxxh3 enforces it and the result. Rule texts are not
reproduced: each rule is identified by its number and a short description in
our own words. The deviations are recorded in the
[deviation register](deviations.md).

## Scope

All the C sources of the repository, library and host programs. Deviation
DEV-07 lists the exceptions for the host programs.

## Enforcement methods

| Code | Method |
| --- | --- |
| CC | GCC 15 and Clang 21 warnings, treated as errors (`cmake/Xxh3Warnings.cmake`) |
| CF | clang-format 21 (`.clang-format`): checked by the pre-commit hook and the CI `style` job |
| CP | cppcheck MISRA addon; the MISRA C:2012 rule numbers are given in parentheses |
| CT | clang-tidy 21 (`.clang-tidy`), including `readability-identifier-naming` |
| DX | Doxygen with `WARN_IF_UNDOCUMENTED` and warnings as errors |
| GA | GCC static analyzer (`-fanalyzer`) |
| RT | Run-time testing, including sanitizers and Valgrind |
| RV | Review of every change |
| ST | `tools/check_style.py`; `--list-rules` prints the rules it checks |

clang-format cannot place a `break` at the level of its `case` label (rule
8.3.a). The switch statements are therefore excluded from formatting by
`clang-format off` regions, and `tools/check_style.py` checks their layout
instead.

## Summary

| Status | Rules |
| --- | --- |
| Compliant | 121 |
| Compliant (feature not used) | 16 |
| Deviation | 6 (1.1.a, 5.2.a, 5.2.b, 5.2.c, 6.2.b, 7.1.g) |
| **Total** | **143** |

## Rules

| Rule | Subject (paraphrased) | Enforcement | Status | Notes |
| --- | --- | --- | --- | --- |
| 1.1.a | Programs conform to ISO C99 | CC | Deviation DEV-01 | ISO C23, required by the project. |
| 1.1.b | A C++ compiler is restricted to ISO C | CC | Compliant (not used) | Only C compilers are used. |
| 1.1.c | Compiler extensions are minimal and localized | CC, RV | Compliant | Localized in the kernels and the CPU query (DEV-02). |
| 1.1.d | `#define` does not rename keywords or language features | CP (20.4), RV | Compliant |  |
| 1.2.a | Lines are at most 80 characters | CF, ST | Compliant |  |
| 1.3.a | Braces surround every controlled block | CF, CP (15.6) | Compliant | clang-format `InsertBraces`. |
| 1.3.b | Braces stand on their own lines, aligned | CF | Compliant | Allman style. |
| 1.4.a | Precedence is made explicit with parentheses | CP (12.1), RV | Compliant |  |
| 1.4.b | Operands of logical AND and OR are parenthesized | ST | Compliant |  |
| 1.5.a | Abbreviations are avoided unless widely understood | RV | Compliant |  |
| 1.5.b | A table of project abbreviations is maintained | RV | Compliant | [Abbreviations](../abbreviations.md). |
| 1.6.a | Each cast has a comment explaining why it is safe | ST | Compliant | Casts to `void` need none. |
| 1.7.a | No `auto` keyword | ST | Compliant |  |
| 1.7.b | No `register` keyword | ST | Compliant |  |
| 1.7.c | No `goto` | ST | Compliant |  |
| 1.7.d | No `continue` | ST | Compliant |  |
| 1.8.a | Names that need no external visibility are `static` | CC, CP (8.7, 8.8) | Compliant |  |
| 1.8.b | `const` is used wherever appropriate | CP (8.13), CT | Compliant |  |
| 1.8.c | `volatile` is used wherever appropriate | RV | Compliant | The library has no memory-mapped registers, interrupt handlers or shared variables. The benchmark keeps its results in a volatile sink, so that no measured call can be optimized away. |
| 2.1.a | Line comments are acceptable | — | Compliant | Block comments are used throughout. |
| 2.1.b | No comment opener, line-comment marker or backslash in comments | ST | Compliant |  |
| 2.1.c | No commented-out code | RV | Compliant |  |
| 2.2.a | Comments are clear, complete sentences | RV | Compliant |  |
| 2.2.b | Comments precede the block they describe | RV | Compliant |  |
| 2.2.c | Comments do not explain the obvious | RV | Compliant |  |
| 2.2.d | Comment volume follows code complexity | RV | Compliant |  |
| 2.2.e | External references are cited | RV | Compliant | The xxHash specification v0.2.0, by section. |
| 2.2.f | Diagrams live in the documentation | RV | Compliant | `doc/diagrams/`. |
| 2.2.g | All assumptions are stated | RV | Compliant |  |
| 2.2.h | Modules and functions have documentation comments | ST, DX | Compliant | Doxygen fails on any undocumented entity. |
| 2.2.i | WARNING, NOTE and TODO markers flag important issues | RV | Compliant |  |
| 3.1.a | One space after `if`, `while`, `for`, `switch`, `return` | CF | Compliant |  |
| 3.1.b | Spaces around assignment operators | CF | Compliant |  |
| 3.1.c | Spaces around binary operators | CF | Compliant |  |
| 3.1.d | No space between a unary operator and its operand | CF | Compliant |  |
| 3.1.e | Spaces around `*` and `&` in declarations only | CF | Compliant |  |
| 3.1.f | Spaces around `?` and `:` | CF | Compliant |  |
| 3.1.g | No spaces around `->` and `.` | CF | Compliant |  |
| 3.1.h | No spaces around array brackets | CF | Compliant |  |
| 3.1.i | No spaces inside parentheses | CF | Compliant |  |
| 3.1.j | No spaces around call parentheses, except in declarations | CF | Compliant |  |
| 3.1.k | One space after each separating comma | CF | Compliant |  |
| 3.1.l | One space after each semicolon in a `for` | CF | Compliant |  |
| 3.1.m | No space before a semicolon | CF | Compliant |  |
| 3.2.a | Names in a series of declarations are aligned | CF | Compliant |  |
| 3.2.b | Structure member names are aligned | CF | Compliant |  |
| 3.2.c | Adjacent assignments are aligned | CF | Compliant |  |
| 3.2.d | `#` starts the line of a directive | CF | Compliant |  |
| 3.3.a | One statement per line | CF | Compliant |  |
| 3.3.b | Blank lines around natural blocks of code | CF, RV | Compliant |  |
| 3.3.c | Files end with an end-of-file comment and a blank line | ST | Compliant |  |
| 3.4.a | Indentation in multiples of four | CF | Compliant |  |
| 3.4.b | Case labels aligned, case contents indented | CF, ST | Compliant |  |
| 3.4.c | Continuation lines are indented | CF | Compliant |  |
| 3.5.a | No tab characters | CF, ST | Compliant |  |
| 3.6.a | Lines end with LF only | ST | Compliant | Also enforced by `.gitattributes`. |
| 3.6.b | No other non-printable character than form feed | ST | Compliant | Sources are plain ASCII. |
| 4.1.a | Module names use lowercase letters, digits and underscores | ST | Compliant |  |
| 4.1.b | Module names are unique in their first 8 characters | ST | Compliant |  |
| 4.1.c | No module named like a standard C or C++ header | ST | Compliant |  |
| 4.1.d | Modules defining `main()` have "main" in their name | ST | Compliant |  |
| 4.2.a | Each source file has a header of the same name | ST | Compliant | Modules that only define `main()`: DEV-07. |
| 4.2.b | Headers are guarded against repeated inclusion | ST | Compliant |  |
| 4.2.c | Headers declare only what other modules need | RV | Compliant | Private declarations live in private headers under `src/`. |
| 4.2.d | Public headers include no private header | ST | Compliant |  |
| 4.3.a | Each source file controls one entity | RV | Compliant | See [Architecture](../architecture.md). |
| 4.3.b | Source files follow the standard section order | RV | Compliant | Templates in `doc/templates/`; public bodies precede private ones in every file. |
| 4.3.c | Each source file includes its own header | ST | Compliant |  |
| 4.3.d | No absolute include paths | ST | Compliant |  |
| 4.3.e | No unused includes | RV | Compliant |  |
| 4.3.f | No source file includes another source file | ST | Compliant |  |
| 4.4.a | Templates for header and source files are maintained | RV | Compliant | `doc/templates/template.h` and `template.c`. |
| 5.1.a | New type names are lowercase and end with `_t` | CT | Compliant |  |
| 5.1.b | Structures and enumerations are named through a typedef | RV | Compliant |  |
| 5.1.c | Public type names carry the module prefix | RV | Compliant | `xxh3_`, `xxh3_stream_`, `xxh3_backend_`. |
| 5.2.a | Fixed-width types where the width matters | RV | Deviation DEV-03 | `unsigned _BitInt(N)` instead of the optional `<stdint.h>` types. |
| 5.2.b | No `short` or `long` | ST | Deviation DEV-02 | `getauxval` result; host programs: DEV-07. |
| 5.2.c | `char` only for strings | RV | Deviation DEV-03 | `unsigned char` for octet access. |
| 5.3.a | No signed bit-fields | CP (6.1) | Compliant (not used) | No bit-fields. |
| 5.3.b | No bitwise operators on signed integers | CP (10.1), RV | Compliant | cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| 5.3.c | No mixing of signed and unsigned integers | CC, CP (10.4), RV | Compliant | `-Wsign-conversion`. cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| 5.4.a | Floating point is avoided | CC, RV | Compliant | No floating point. |
| 5.4.b | Rules for necessary floating point | RV | Compliant (not used) | No floating point. |
| 5.5.a | No padding in structures used for external data | RV | Compliant (not used) | No structure is mapped onto external data; canonical forms are written octet by octet. |
| 5.5.b | Bit order in bit-fields is controlled | RV | Compliant (not used) | No bit-fields. |
| 5.6.a | Boolean variables have type `bool` | RV | Compliant |  |
| 5.6.b | Non-Boolean values become Boolean through relational operators | CP (14.4, 10.1) | Compliant |  |
| 6.1.a | No function named like a C or C++ keyword | CC, RV | Compliant |  |
| 6.1.b | No function named like a standard library function | RV | Compliant | Every external name carries a libxxh3 prefix (`tools/check_symbols.py`). |
| 6.1.c | No function name begins with an underscore | CT | Compliant | `bugprone-reserved-identifier`, `cert-dcl37-c`. |
| 6.1.d | Function names are at most 31 characters | ST | Compliant |  |
| 6.1.e | No uppercase letters in function names | CT | Compliant |  |
| 6.1.f | No lowercase letters in macro names | CT | Compliant |  |
| 6.1.g | Underscores separate words in function names | CT | Compliant |  |
| 6.1.h | Function names describe their purpose | RV | Compliant |  |
| 6.1.i | Public functions carry the module prefix | RV | Compliant |  |
| 6.2.a | Functions are at most one printed page (100 lines) | ST | Compliant |  |
| 6.2.b | Functions start at the top of a printed page | RV | Deviation DEV-09 | Listings are not printed. |
| 6.2.c | Functions have a single exit, a `return` at the end | ST | Compliant |  |
| 6.2.d | Each public function has a prototype in the module header | CC | Compliant | `-Wmissing-prototypes`. |
| 6.2.e | Private functions are `static` | CC, CP (8.7) | Compliant |  |
| 6.2.f | Parameters are declared explicitly and named meaningfully | CC, CT, RV | Compliant | `-Wstrict-prototypes`. |
| 6.3.a | No function-like macro where a function would do | ST | Compliant | No function-like macro at all. |
| 6.3.b | Rules for function-like macros | RV | Compliant (not used) | No function-like macro. |
| 6.4.a | Thread functions end with `_thread` | RV | Compliant (not used) | No threads. |
| 6.5.a | Interrupt handlers are declared as such | RV | Compliant (not used) | No interrupt handlers. |
| 6.5.b | Interrupt handler names end with `_isr` | RV | Compliant (not used) | No interrupt handlers. |
| 6.5.c | Interrupt handlers cannot be called from other code | RV | Compliant (not used) | No interrupt handlers. |
| 6.5.d | Unused interrupt vectors have a default handler | RV | Compliant (not used) | No interrupt handlers. |
| 7.1.a | No variable named like a C or C++ keyword | CC, RV | Compliant |  |
| 7.1.b | No variable named like a standard library variable | RV | Compliant |  |
| 7.1.c | No variable name begins with an underscore | CT | Compliant |  |
| 7.1.d | Variable names are at most 31 characters | ST | Compliant |  |
| 7.1.e | Variable names are at least 3 characters | CT | Compliant | `readability-identifier-length`. |
| 7.1.f | No uppercase letters in variable names | CT | Compliant |  |
| 7.1.g | No numerals in names that duplicate a value stated elsewhere | RV | Deviation DEV-06 | Specification constants. |
| 7.1.h | Underscores separate words in variable names | CT | Compliant |  |
| 7.1.i | Variable names describe their purpose | RV | Compliant |  |
| 7.1.j | Global variable names start with `g_` | CT | Compliant |  |
| 7.1.k | Pointer variable names start with `p_` | CT | Compliant |  |
| 7.1.l | Pointer-to-pointer variable names start with `pp_` | CT | Compliant (not used) | No pointer-to-pointer variables. |
| 7.1.m | Boolean variable names start with `b_` | ST | Compliant |  |
| 7.1.n | Handle variable names start with `h_` | RV | Compliant (not used) | No handles. |
| 7.1.o | Combined prefixes follow the order g, p or pp, b, h | ST | Compliant |  |
| 7.2.a | Variables are initialized before use | CC, GA, RT | Compliant |  |
| 7.2.b | Local variables are defined where needed | RV | Compliant | A preferred practice, followed where practical. |
| 7.2.c | File-scope variable definitions are grouped at the top | RV | Compliant |  |
| 7.2.d | Pointers without an initial address are set to `NULL` | RV | Compliant |  |
| 8.1.a | No comma operator in declarations | CT | Compliant | `readability-isolate-declaration`. |
| 8.2.a | The shortest `if` clause comes first | RV | Compliant | A preferred practice: error clauses come first. |
| 8.2.b | `if` statements nest at most two levels | ST | Compliant |  |
| 8.2.c | No assignment in an `if` condition | CC, CP (13.4) | Compliant |  |
| 8.2.d | `if ... else if` chains end with `else` | CP (15.7) | Compliant |  |
| 8.3.a | Each `break` is aligned with its `case` | ST | Compliant |  |
| 8.3.b | Every `switch` has a `default` | CC, CP (16.4) | Compliant | `-Wswitch-default`. |
| 8.3.c | Fall-through is commented | CC | Compliant (not used) | No fall-through (MISRA Rule 16.3). |
| 8.4.a | No magic numbers in loop start or end values | ST | Compliant |  |
| 8.4.b | No assignment in loop controlling expressions | ST | Compliant |  |
| 8.4.c | Infinite loops are written `for (;;)` | ST | Compliant (not used) | No infinite loop. |
| 8.4.d | Empty loop bodies hold a comment in braces | RV | Compliant (not used) | No empty loop body. |
| 8.5.a | `goto` follows rule 1.7.c | ST | Compliant | No `goto`. |
| 8.5.b | No `abort`, `exit`, `setjmp` or `longjmp` | CP (21.4, 21.8) | Compliant | Also in the host programs. |
| 8.6.a | Constants are on the left of `==` | ST | Compliant |  |
