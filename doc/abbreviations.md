# Abbreviations

BARR-C:2018 rule 1.5.b asks for a table of the abbreviations and acronyms used
in the project. This page lists those used in identifiers, comments and
documents. Prefixes of identifiers are described in the
[coding standard](coding_standard.md).

## In identifiers

| Abbreviation | Meaning |
| --- | --- |
| `acc` | Accumulator: one of the eight 64-bit lanes of the long-input state |
| `api` | Application programming interface |
| `auxval` | Value of the ELF auxiliary vector |
| `avx2`, `avx512` | x86-64 vector extensions AVX2 and AVX-512 |
| `b_` | Prefix of Boolean variables |
| `be32`, `be64` | Big-endian 32-bit and 64-bit values |
| `bench` | Benchmark |
| `cpu` | Central processing unit, the processor |
| `g_` | Prefix of objects with static storage duration |
| `hi`, `lo` | High and low halves of a value |
| `hwcap` | Hardware capability bits of the auxiliary vector |
| `le32`, `le64` | Little-endian 32-bit and 64-bit values |
| `lhs`, `rhs` | Left-hand and right-hand operands |
| `mul128` | Multiplication with a 128-bit product |
| `mx1`, `mx2` | The mixing primes `PRIME_MX1` and `PRIME_MX2` of the specification |
| `neon` | Advanced SIMD extension of AArch64 |
| `p_`, `pp_` | Prefix of pointers and of pointers to pointers |
| `rotl32`, `rotl64` | Left rotation of a 32-bit or 64-bit value |
| `rrmxmx` | The "rrmxmx" mixing step of the specification, named after its rotate, rotate, multiply, xor-shift, multiply, xor-shift operations |
| `rvv` | RISC-V vector extension "V" |
| `sse2` | x86-64 vector extension SSE2 |
| `sve2` | Scalable Vector Extension 2 of AArch64 |
| `u8`, `u32`, `u64` | Unsigned integers of 8, 32 and 64 bits |
| `xor32`, `xor64` | Exclusive or of 32-bit or 64-bit values |
| `xxh3` | XXH3, the hash algorithm |

## In documents

| Abbreviation | Meaning |
| --- | --- |
| ABI | Application binary interface |
| ASan | AddressSanitizer |
| BARR-C | Barr Group *Embedded C Coding Standard* |
| CERT C | SEI CERT C Coding Standard |
| CI/CD | Continuous integration and continuous delivery |
| CWE | Common Weakness Enumeration |
| DEV-nn | A deviation recorded in the [deviation register](compliance/deviations.md) |
| GEP | Guideline enforcement plan (MISRA Compliance:2020) |
| ISA | Instruction set architecture |
| LF | Line feed, the end-of-line character |
| LTO | Link-time optimization |
| MISRA | Motor Industry Software Reliability Association; MISRA C is its C guidelines |
| PIC | Position-independent code |
| QEMU | Quick Emulator, used in user mode to run foreign binaries |
| SDE | Intel Software Development Emulator |
| SemVer | Semantic Versioning 2.0.0 |
| SIMD | Single instruction, multiple data |
| SONAME | Shared-object name recorded in a shared library |
| TU | Translation unit |
| UBSan | UndefinedBehaviorSanitizer |
| VL, VLEN | Vector length of SVE and of RVV |
