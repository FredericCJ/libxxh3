# SEI CERT C compliance matrix

This matrix lists every rule of the *SEI CERT C Coding Standard*, 2016 edition:
how libxxh3 enforces it and the result. The recommendations (numbered 00 to 29
in each section) are not listed. Rule titles are not reproduced: each rule is
identified by its number and a short description in our own words.

## Scope

All the C sources of the repository, library and host programs. The rules on
memory, files and the environment concern only the host programs: the library
allocates no memory, does no input/output and reads no environment variables.

## Enforcement methods

| Code | Method |
| --- | --- |
| CC | GCC 15 and Clang 21 warnings, treated as errors |
| CP | cppcheck with its MISRA addon (MISRA C:2012 rule numbers in parentheses) |
| CT | clang-tidy 21 with the `cert-*`, `bugprone-*` and `clang-analyzer-*` checks |
| GA | GCC static analyzer (`-fanalyzer`) |
| RT | Run-time testing: AddressSanitizer, UndefinedBehaviorSanitizer, LeakSanitizer, Valgrind memcheck and the test suites |
| RV | Review of every change |

## Summary

| Status | Rules |
| --- | --- |
| Compliant | 42 |
| Compliant (feature not used) | 57 |
| **Total** | **99** |

No rule is deviated from. Where a rule allows an exception that the code uses,
the notes name it.

## Rules

| Rule | Subject (paraphrased) | Enforcement | Status | Notes |
| --- | --- | --- | --- | --- |
| ARR30-C | No out-of-bounds pointers or subscripts | GA, RT, RV | Compliant | Bounds reasoning next to each access; exact-extent tests under AddressSanitizer and Valgrind. |
| ARR32-C | Variable-length array sizes are valid | CC | Compliant (not used) | No variable-length arrays (`-Wvla`). |
| ARR36-C | Pointers are subtracted or compared only within one array | RV | Compliant (not used) | No pointer subtraction or relational comparison. |
| ARR37-C | No pointer arithmetic on non-array objects | CP (18.4) | Compliant (not used) | Indexing only. |
| ARR38-C | Library functions do not form invalid pointers | RT, RV | Compliant | Every `memcpy` and `memset` length is bounded by its destination; stream lengths are re-validated first. |
| ARR39-C | No scaled integer added to a pointer | CT, CP (18.4) | Compliant (not used) | No pointer arithmetic. |
| CON30-C | Thread-specific storage is cleaned up | RV | Compliant (not used) | No threads. |
| CON31-C | No locked mutex is destroyed | RV | Compliant (not used) | No threads. |
| CON32-C | No data race on bit-fields | RV | Compliant (not used) | No threads. |
| CON33-C | No race through non-reentrant library functions | CT | Compliant | The library calls none; the single-threaded tests call `getenv` (DEV-07). |
| CON34-C | Shared objects have suitable storage duration | RV | Compliant (not used) | No threads. |
| CON35-C | Locks are taken in a fixed order | RV | Compliant (not used) | No threads. |
| CON36-C | Spuriously waking functions are wrapped in a loop | CT | Compliant (not used) | No threads. |
| CON37-C | No `signal` in a multithreaded program | RV | Compliant (not used) | No threads. |
| CON38-C | Condition variables keep thread safety and liveness | RV | Compliant (not used) | No threads. |
| CON39-C | Threads are joined or detached once | RV | Compliant (not used) | No threads. |
| CON40-C | An atomic variable appears once per expression | RV | Compliant (not used) | No atomics. |
| CON41-C | Spuriously failing functions are wrapped in a loop | RV | Compliant (not used) | No atomics. |
| DCL30-C | Objects have suitable storage durations | CC, GA | Compliant |  |
| DCL31-C | Identifiers are declared before use | CC | Compliant | C23 has no implicit declarations. |
| DCL36-C | No conflicting linkage for one identifier | CC | Compliant |  |
| DCL37-C | No reserved identifiers declared or defined | CT | Compliant | `cert-dcl37-c`, `bugprone-reserved-identifier`. |
| DCL38-C | Flexible array members use the standard syntax | RV | Compliant (not used) | No flexible array members. |
| DCL39-C | No information leak through structure padding across a trust boundary | RV | Compliant (not used) | The library runs in its caller's process; there is no trust boundary. |
| DCL40-C | No incompatible declarations of one function or object | CC | Compliant | `-Wmissing-prototypes`, `-Wredundant-decls`. |
| DCL41-C | No declarations in a `switch` before its first label | CC | Compliant |  |
| ENV30-C | Objects returned by `getenv` and similar are not modified | CP (21.19) | Compliant | Held through `char const *`. |
| ENV31-C | No environment pointer used after a change of environment | RV | Compliant (not used) | Not used. |
| ENV32-C | Exit handlers return normally | RV | Compliant (not used) | No exit handlers. |
| ENV33-C | No `system` | CT, CP (21.21) | Compliant (not used) | Not used. |
| ENV34-C | Pointers from `getenv` and similar are not stored | CP (21.20) | Compliant | Used at once. |
| ERR30-C | `errno` is cleared before errno-setting calls and checked after | CP (22.8, 22.9) | Compliant (not used) | No errno-setting call is checked through `errno`. |
| ERR32-C | No reliance on indeterminate `errno` | CP (22.10) | Compliant (not used) | `errno` is not used. |
| ERR33-C | Standard library errors are detected and handled | CT, CC | Compliant | Allocation, file and clock errors are handled; output results are discarded explicitly, as the rule's first exception allows. |
| EXP30-C | No dependence on evaluation order for side effects | CC, CP (13.2) | Compliant |  |
| EXP32-C | No access to a volatile object through a non-volatile reference | CC | Compliant | The only volatile object, the benchmark's result sink, is accessed directly (`-Wcast-qual`). |
| EXP33-C | No read of uninitialized memory | CC, GA, RT | Compliant | Valgrind memcheck. |
| EXP34-C | No null pointer dereference | GA, CT, RT | Compliant | Every pointer argument of the API is checked; tested by `test/api_main.c`. |
| EXP35-C | Objects with temporary lifetime are not modified | RV | Compliant (not used) | Not used. |
| EXP36-C | No cast to a more strictly aligned pointer type | CC, CP (11.3) | Compliant | The only pointer cast produces a character pointer (DEV-04). |
| EXP37-C | Functions get the right number and types of arguments | CC | Compliant | Prototypes everywhere (`-Wstrict-prototypes`). |
| EXP39-C | No access through an incompatible pointer type | CP (11.3), RV | Compliant | Octets through `unsigned char`; vectors through `memcpy` (DEV-02). |
| EXP40-C | Constant objects are not modified | CC, CP (11.8) | Compliant | `-Wcast-qual`. |
| EXP42-C | Padding is not compared | CT | Compliant (not used) | No structure comparison. |
| EXP43-C | No undefined behaviour with `restrict` pointers | CP (8.14) | Compliant (not used) | No `restrict`. |
| EXP44-C | No reliance on side effects in `sizeof`, `alignof` or generic selections | CP (13.6) | Compliant |  |
| EXP45-C | No assignments in selection statements | CC, CP (13.4) | Compliant |  |
| EXP46-C | No bitwise operator on Boolean-like operands | CP (10.1), RV | Compliant | cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| FIO30-C | User input is kept out of format strings | CC | Compliant | Every format is a literal (`-Wformat=2`). |
| FIO32-C | No file operations on devices | RV | Compliant (not used) | Not used. |
| FIO34-C | Characters read are distinguished from `EOF` | RV | Compliant (not used) | No character input. |
| FIO37-C | No assumption that `fgets` returns a non-empty string | RV | Compliant (not used) | Not used. |
| FIO38-C | `FILE` objects are not copied | CT | Compliant (not used) | Not used. |
| FIO39-C | Input and output on one stream are separated by a flush or seek | RV | Compliant (not used) | Not used. |
| FIO40-C | Strings are reset after an `fgets` failure | RV | Compliant (not used) | Not used. |
| FIO41-C | No `getc` or `putc` with a stream argument that has side effects | RV | Compliant (not used) | Not used. |
| FIO42-C | Files are closed when no longer needed | RT, RV | Compliant | The vector generator closes its file and checks the result. |
| FIO44-C | `fsetpos` gets only values from `fgetpos` | RV | Compliant (not used) | Not used. |
| FIO45-C | No time-of-check, time-of-use race on files | RV | Compliant (not used) | No check before an open. |
| FIO46-C | Closed files are not accessed | RV | Compliant |  |
| FIO47-C | Format strings are valid | CC | Compliant | `-Wformat=2`. |
| FLP30-C | No floating-point loop counters | CP (14.1) | Compliant (not used) | No floating point. |
| FLP32-C | Math function domain and range errors are prevented | RV | Compliant (not used) | No floating point. |
| FLP34-C | Floating-point conversions stay in range | RV | Compliant (not used) | No floating point. |
| FLP36-C | Integer to floating-point conversions keep precision | RV | Compliant (not used) | No floating point. |
| FLP37-C | No comparison of floating-point object representations | RV | Compliant (not used) | No floating point. |
| INT30-C | Unsigned operations do not wrap | RV, RT | Compliant | Hash arithmetic and the total stream length are modulo 2^64 by design (exception INT30-C-EX1), as documented on `xxh3_u64_t`. Buffer lengths are compared with the remaining room, so they cannot wrap. |
| INT31-C | Integer conversions lose or misinterpret no data | CC, CP (10.3), RV | Compliant | `-Wconversion`, `-Wsign-conversion`. cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| INT32-C | Signed operations do not overflow | CP (10.1), RT, RV | Compliant | No signed arithmetic in the library; UndefinedBehaviorSanitizer. cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| INT33-C | No division or remainder by zero | RV, RT | Compliant | Library divisors are non-zero constants; the benchmark checks its divisor. |
| INT34-C | Shift amounts are within the operand width | CP (12.2), RT, RV | Compliant | Rotation distances are constants below 64. cppcheck does not check `_BitInt` operands: see *C23 adaptations* in the [MISRA plan](misra_c2025.md). |
| INT35-C | Integer precisions are computed correctly | RV | Compliant | Exact-width `unsigned _BitInt(N)` types. |
| INT36-C | No conversions between pointers and integers | CP (11.4) | Compliant (not used) | Not used. |
| MEM30-C | Freed memory is not accessed | RT | Compliant | Host programs only; AddressSanitizer and Valgrind. |
| MEM31-C | Allocated memory is freed | RT | Compliant | Host programs only; LeakSanitizer and Valgrind. |
| MEM33-C | Structures with flexible array members are allocated and copied correctly | RV | Compliant (not used) | No flexible array members. |
| MEM34-C | Only allocated memory is freed | RT | Compliant | Host programs only. |
| MEM35-C | Allocations are large enough for their objects | RT | Compliant | Host programs only; AddressSanitizer. |
| MEM36-C | No change of alignment through `realloc` | RV | Compliant (not used) | No `realloc`. |
| MSC30-C | No `rand` for pseudorandom numbers | CT | Compliant (not used) | Not used. |
| MSC32-C | Pseudorandom generators are seeded properly | CT | Compliant (not used) | No library generator; the tests use a fixed-seed generator for reproducible cases, not for security. |
| MSC33-C | No invalid data passed to `asctime` | CT | Compliant (not used) | Not used. |
| MSC37-C | Control never reaches the end of a non-void function | CC | Compliant | `-Wreturn-type`. |
| MSC38-C | Predefined identifiers that may be macros are not used as objects | RV | Compliant (not used) | Not used. |
| MSC39-C | No `va_arg` on an indeterminate `va_list` | CP (17.1) | Compliant (not used) | No variadic functions. |
| MSC40-C | Language constraints are respected | CC | Compliant | `-pedantic-errors` in the portable builds. |
| PRE30-C | No universal character name made by concatenation | CP (20.10) | Compliant (not used) | No `##`. |
| PRE31-C | No side effects in arguments to unsafe macros | RV | Compliant (not used) | No function-like macros. |
| PRE32-C | No directives inside function-like macro invocations | RV | Compliant (not used) | No function-like macros. |
| SIG30-C | Signal handlers call only asynchronous-safe functions | CT | Compliant (not used) | No signal handlers. |
| SIG31-C | Signal handlers do not access shared objects | RV | Compliant (not used) | No signal handlers. |
| SIG34-C | No `signal` from within interruptible signal handlers | RV | Compliant (not used) | No signal handlers. |
| SIG35-C | No return from a computational exception handler | RV | Compliant (not used) | No signal handlers. |
| STR30-C | String literals are not modified | CC | Compliant | `-Wwrite-strings`. |
| STR31-C | String storage is large enough | RV | Compliant (not used) | No string is built in a buffer. |
| STR32-C | Library functions get null-terminated strings | RV | Compliant | `strlen` is applied only to string literals and to `getenv` results. |
| STR34-C | Characters are converted through `unsigned char` | CT | Compliant | `cert-str34-c`. |
| STR37-C | Character-handling arguments are representable as `unsigned char` | RV | Compliant (not used) | No `<ctype.h>`. |
| STR38-C | Narrow and wide strings are not confused | RV | Compliant (not used) | No wide characters. |

## Online revision

The SEI maintains the standard online, and has added rules since the 2016
edition. This matrix was compared with the online rules at commit
`a7f1665d31d680dd52719db10cdf0502df4327e3` of `cmu-sei/secure-coding-standards`,
retrieved on 2026-12-06. Every rule number of the matrix is still there. The
revision adds six rules for portable C, assessed below, sixteen POSIX rules
(POS) and one Windows rule (WIN30-C).

| Online rule | Subject (paraphrased) | Enforcement | Status | Notes |
| --- | --- | --- | --- | --- |
| CON43-C | No data race between threads | RV | Compliant | The library has no writable static storage; the host programs start no thread; the interface says which calls on one stream may run at once. |
| DCL42-C | The C23 `[[unsequenced]]` and `[[reproducible]]` attributes are used only when they hold | RV | Compliant (not used) | Neither attribute is used. |
| ERR34-C | Conversions from strings to numbers detect errors | RV | Compliant (not used) | No such conversion. |
| EXP47-C | `va_arg` gets the type of the argument | CP (17.1) | Compliant (not used) | No variadic functions. |
| FLP38-C | Type-generic macros get arguments that they accept | RV | Compliant (not used) | No `<tgmath.h>`. |
| MSC41-C | No sensitive information in the code | RV | Compliant | No credential or key. The default secret of XXH3 is a public constant of the specification, not sensitive data. |

Of the POSIX rules, only POS54-C, on detecting the errors of POSIX
functions, concerns this code. `src/xxh3_cpu.c` reads the auxiliary vector
with `getauxval` and asks `prctl` for the vector policy of the thread: a
missing entry reads as zero, which means the feature is absent, and a failed
`prctl` leaves the auxiliary vector to decide. The other POSIX rules concern
links, the environment, file status, privileges, `fork`, network byte order,
signals and threads, which no source uses. WIN30-C concerns Windows only.

The [ISO/IEC 24772 map](vulnerability_classes.md) gives the same evidence
by class of vulnerability.
