#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check the BARR-C:2018 rules that clang-format and clang-tidy cannot.

Usage: tools/check_style.py [--list-rules] [FILE ...]

Without FILE arguments, every C source and header known to git (tracked
or new, not ignored) is checked, and so is every header template, such
as inc/libxxh3/xxh3_version.h.in, which CMake turns into the header of
the same name without .in. Each finding names the BARR-C:2018 rule
it breaks; the exit status is 1 when there is any finding.

clang-format enforces the layout rules (braces, indentation, spacing,
alignment, line endings) and clang-tidy the naming rules it can express.
This script covers the rest: file, module and comment rules, keywords,
switch and loop layout, operand parentheses and comparison order. The
documented deviations of doc/compliance/deviations.md are applied by path
in EXEMPTIONS; there is no inline suppression.
"""

import argparse
import dataclasses
import fnmatch
import pathlib
import re
import subprocess
import sys
from collections.abc import Sequence
from collections.abc import Set as AbstractSet

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("inc", "src", "test", "bench", "example", "doc")
# The suffix of a header template, which CMake configures into a header.
TEMPLATE_SUFFIX = ".in"
# Seeded-fault fixtures of the gate tests: deliberately noncompliant, they
# are checked only when named on the command line (test/gates/).
FIXTURE_DIRS = (("test", "gates"),)
USAGE_ERROR = 2
LINE_LIMIT = 80
FUNCTION_LIMIT = 100
IF_DEPTH_LIMIT = 2
NAME_LIMIT = 31
# Module names must differ in their first characters.
NAME_PREFIX = 8
# Names that libxxh3 does not choose: reserved implementation names
# (compiler intrinsics) and the libxxhash API used by the reference tests.
FOREIGN_PREFIXES = (
    "_",
    "XXH3_64bits",
    "XXH3_128bits",
    "XXH64",
    "XXH128",
    "XXH_",
)
END_OF_FILE = "/*** end of file ***/"

RULES = {
    "1.2.a": "line longer than 80 characters",
    "1.4.b": "operand of && or || is neither a single identifier or "
    "constant nor parenthesized",
    "1.6.a": "cast without a comment on its line or before its statement",
    "1.7.a": "auto keyword",
    "1.7.b": "register keyword",
    "1.7.c": "goto keyword",
    "1.7.d": "continue keyword",
    "2.1.b": "comment contains /*, // or a backslash",
    "2.2.h": "file without a Doxygen @file comment",
    "3.3.c": "file does not end with the end-of-file comment and a blank line",
    "3.5.a": "tab character",
    "3.6.a": "carriage return",
    "3.6.b": "non-printable or non-ASCII character",
    "4.1.a": "module name is not lowercase letters, digits and underscores",
    "4.1.b": "module name not unique in its first 8 characters",
    "4.1.c": "header name of a C or C++ standard library header",
    "4.1.d": "main() and the word main not both in the module name",
    "4.2.a": "source file without a header of the same name",
    "4.2.b": "header without a guard against multiple inclusion",
    "4.2.d": "public header includes a private header",
    "4.3.c": "source file does not include its own header first",
    "4.3.d": "absolute path in an include directive",
    "4.3.f": "source file included",
    "5.2.b": "short or long keyword",
    "6.1.d": "identifier longer than 31 characters",
    "6.2.a": "function longer than 100 lines",
    "6.2.c": "function with more than one return statement",
    "6.3.a": "function-like macro",
    "7.1.m": "Boolean variable name does not start with b_",
    "8.2.b": "if statements nested deeper than two levels",
    "8.3.a": "break not aligned with its case label",
    "8.4.a": "magic number as loop initial value or endpoint",
    "8.4.b": "assignment in a loop condition",
    "8.4.c": "infinite loop not written as for (;;)",
    "8.6.a": "constant on the right of ==",
    "license": "missing SPDX MPL-2.0 license header",
}

# Rules a path is exempt from, with the deviation that allows it.
EXEMPTIONS = (
    # getauxval() returns unsigned long; isolated CPU query.
    ("5.2.b", "src/xxh3_cpu.c", "DEV-02"),
    # Host programs print 64-bit values with %llX conversions.
    ("5.2.b", "test/*", "DEV-07"),
    ("5.2.b", "bench/*", "DEV-07"),
    # A program module only defines main(): it has no interface to declare.
    ("4.2.a", "*_main.c", "DEV-07"),
)

# x86 vector types (__m128i, __m256d, __m512 ...); the Arm and RISC-V
# vector types end in _t like other type names.
X86_VECTOR_TYPE = re.compile(r"__m[0-9]+[a-z]?")

STANDARD_HEADERS = {
    "assert",
    "complex",
    "ctype",
    "errno",
    "fenv",
    "float",
    "inttypes",
    "iso646",
    "limits",
    "locale",
    "math",
    "setjmp",
    "signal",
    "stdalign",
    "stdarg",
    "stdatomic",
    "stdbit",
    "stdbool",
    "stdckdint",
    "stddef",
    "stdint",
    "stdio",
    "stdlib",
    "stdnoreturn",
    "string",
    "tgmath",
    "threads",
    "time",
    "uchar",
    "wchar",
    "wctype",
    "algorithm",
    "array",
    "atomic",
    "bitset",
    "chrono",
    "iostream",
    "list",
    "map",
    "memory",
    "new",
    "set",
    "vector",
}

TOKEN = re.compile(
    r"""
    (?P<id>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<num>\.?[0-9](?:[eEpP][+-]|[A-Za-z0-9_.'])*)
  | (?P<str>"(?:\\.|[^"\\\n])*")
  | (?P<chr>'(?:\\.|[^'\\\n])+')
  | (?P<op><<=|>>=|\.\.\.|->|\+\+|--|<<|>>|<=|>=|==|!=|&&|\|\||[-+*/%&|^]=
         |[][(){}.,;:?~!<>=+\-*/%&|^#])
  | (?P<space>\s+)
""",
    re.VERBOSE,
)

ASSIGNMENTS = {
    "=",
    "+=",
    "-=",
    "*=",
    "/=",
    "%=",
    "&=",
    "|=",
    "^=",
    "<<=",
    ">>=",
}
OPERAND_STOPS = ASSIGNMENTS | {
    ",",
    ";",
    "?",
    ":",
    "return",
    "&&",
    "||",
    "{",
    "}",
}
COMPARISON_STOPS = OPERAND_STOPS | {"==", "!=", "<", ">", "<=", ">="}
OPENING = {"(": ")", "[": "]", "{": "}"}
CLOSING = {value: key for key, value in OPENING.items()}
TYPE_WORDS = {
    "bool",
    "char",
    "const",
    "double",
    "float",
    "int",
    "long",
    "short",
    "signed",
    "unsigned",
    "void",
    "volatile",
    "_BitInt",
}
# The statements whose body a break leaves, when no switch is nearer.
LOOP_KEYWORDS = ("for", "while", "do")
# The keywords whose rule is broken by their mere use.
KEYWORD_RULES = {
    "auto": "1.7.a",
    "register": "1.7.b",
    "goto": "1.7.c",
    "continue": "1.7.d",
    "short": "5.2.b",
    "long": "5.2.b",
}
# Tokens that may follow the parentheses of a cast.
CAST_FOLLOWERS = ("(", "-", "~", "!", "*", "&", "++", "--")
# The kinds of token that are an operand by themselves.
OPERAND_KINDS = ("id", "num", "str", "chr")
# A header guard: #ifndef NAME_H, #define NAME_H and, last, #endif.
GUARD_DIRECTIVES = 3
# A for statement has three clauses, separated by two semicolons.
FOR_CLAUSES = 3
# The license header: it must be within the first characters of a file.
LICENSE_HEAD = 600
LICENSE_IDENTIFIER = "SPDX-License-Identifier: MPL-2.0"
LICENSE_COPYRIGHT = re.compile(
    r"Copyright \(c\) [0-9]{4}(-[0-9]{4})? FredericCJF"
)
LICENSE_NOTICE = (
    "This Source Code Form is subject to the terms of the Mozilla Public"
)
DESCRIPTION = (__doc__ or "").partition("\n")[0]

# A comment or a directive, with the number of its first line.
Comment = tuple[int, str]
Directive = tuple[int, str]


class Options(argparse.Namespace):
    """The parsed command line."""

    list_rules: bool
    files: list[pathlib.Path]


@dataclasses.dataclass(frozen=True, slots=True)
class Token:
    """A lexical token with its line and column (both from 1)."""

    kind: str
    text: str
    line: int
    column: int

    def is_constant(self) -> bool:
        """Tell whether the token is a literal, NULL, true, false or CONST."""
        if self.kind in ("num", "str", "chr"):
            return True
        return self.kind == "id" and (
            self.text in ("NULL", "true", "false")
            or re.fullmatch(r"[A-Z][A-Z0-9_]*", self.text) is not None
        )


@dataclasses.dataclass
class Block:
    """An open brace of a switch: its kind and the column of its labels."""

    kind: str
    label_column: int | None = None


def split_comments(
    text: str, *, keep_literals: bool = False
) -> tuple[str, list[Comment]]:
    """Return the code with comments and literals blanked, and comments.

    Blanking keeps every newline and column; string and character
    literals keep their quotes so that they stay single tokens, and their
    contents too when keep_literals is set.
    """
    code = []
    comments = []
    index = 0
    line = 1
    length = len(text)
    while index < length:
        char = text[index]
        pair = text[index : index + 2]
        if pair in ("/*", "//"):
            if pair == "/*":
                end = text.find("*/", index + 2)
                end = length if end < 0 else end + 2
                body = text[index + 2 : end - 2]
            else:
                end = text.find("\n", index)
                end = length if end < 0 else end
                body = text[index + 2 : end]
            comment = text[index:end]
            comments.append((line, body))
            code.append(re.sub(r"[^\n]", " ", comment))
            line += comment.count("\n")
            index = end
        elif char in "\"'":
            end = index + 1
            while end < length and text[end] not in (char, "\n"):
                end += 2 if text[end] == "\\" else 1
            end = min(end + 1, length)
            literal = text[index:end]
            if keep_literals:
                code.append(literal)
            else:
                code.append(
                    char
                    + " " * max(len(literal) - 2, 0)
                    + (char if len(literal) > 1 else "")
                )
            index = end
        else:
            code.append(char)
            line += char == "\n"
            index += 1
    return "".join(code), comments


def tokenize(code: str, original: str) -> tuple[list[Token], list[Directive]]:
    """Split blanked code into tokens, and list the directives.

    Directives come from original, the text with comments blanked but
    literals kept, and their lines are not tokenized.
    """
    tokens = []
    directives: list[Directive] = []
    lines = original.split("\n")
    continued = False
    for number, text in enumerate(code.split("\n"), start=1):
        if continued or text.lstrip().startswith("#"):
            if continued:
                directives[-1] = (
                    directives[-1][0],
                    directives[-1][1] + " " + lines[number - 1].strip(),
                )
            else:
                directives.append((number, lines[number - 1].strip()))
            continued = text.rstrip().endswith("\\")
            continue
        position = 0
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:
                position += 1
                continue
            kind = match.lastgroup
            if kind is not None and kind != "space":
                tokens.append(Token(kind, match.group(), number, position + 1))
            position = match.end()
    return tokens, directives


def matching(tokens: Sequence[Token], index: int, step: int) -> int:
    """Return the index of the bracket matching tokens[index].

    The search goes forwards when step is positive, backwards otherwise.
    """
    depth = 0
    pairs = OPENING if step > 0 else CLOSING
    while 0 <= index < len(tokens):
        text = tokens[index].text
        if text in pairs:
            depth += 1
        elif text in pairs.values():
            depth -= 1
            if depth == 0:
                return index
        index += step
    return index


def operand(
    tokens: Sequence[Token], index: int, step: int, stops: AbstractSet[str]
) -> list[Token]:
    """Return the tokens of the operand next to the operator at index."""
    result: list[Token] = []
    position = index + step
    opening = OPENING if step > 0 else CLOSING
    while 0 <= position < len(tokens):
        text = tokens[position].text
        if text in stops or text in opening.values():
            break
        if text in opening:
            end = matching(tokens, position, step)
            group = list(tokens[min(position, end) : max(position, end) + 1])
            result = [*result, *group] if step > 0 else [*group, *result]
            position = end + step
            continue
        result = (
            [*result, tokens[position]]
            if step > 0
            else [tokens[position], *result]
        )
        position += step
    return result


def is_simple(tokens: Sequence[Token]) -> bool:
    """Tell whether tokens are one name or constant, or one group."""
    if len(tokens) == 1:
        return tokens[0].kind in OPERAND_KINDS
    return (
        len(tokens) > 1
        and tokens[0].text == "("
        and matching(tokens, 0, 1) == len(tokens) - 1
    )


def is_constant_expression(tokens: Sequence[Token]) -> bool:
    """Tell whether every name in the operand is a constant."""
    names = [token for token in tokens if token.kind == "id"]
    return (
        bool(tokens)
        and all(token.is_constant() for token in names)
        and "sizeof" not in (token.text for token in tokens)
    )


def is_type_word(word: str) -> bool:
    """Tell whether a word of a parenthesized group names a type."""
    return (
        word in TYPE_WORDS
        or word.endswith("_t")
        or X86_VECTOR_TYPE.fullmatch(word) is not None
    )


def cast_group(tokens: Sequence[Token], index: int) -> int | None:
    """Return the end of a group at index placed as a cast, or None.

    A cast's parentheses do not follow a name (other than return) or a
    closing bracket, are not empty, and are followed by a token.
    """
    if tokens[index].text != "(" or index + 1 >= len(tokens):
        return None
    previous = tokens[index - 1] if index > 0 else None
    if previous is not None and (
        (previous.kind == "id" and previous.text != "return")
        or previous.text in (")", "]")
    ):
        return None
    end = matching(tokens, index, 1)
    if not tokens[index + 1 : end] or end + 1 >= len(tokens):
        return None
    return end


def cast_type(tokens: Sequence[Token], index: int) -> list[str] | None:
    """Return the type words of a cast that opens at index, or None.

    A cast is a group placed as one (see cast_group) that holds type
    words, other than (void), and that an operand follows.
    """
    end = cast_group(tokens, index)
    if end is None:
        return None
    words = [
        item.text
        for item in tokens[index + 1 : end]
        if item.text not in ("*", "(", ")") and item.kind != "num"
    ]
    if (
        not words
        or not all(is_type_word(word) for word in words)
        or words == ["void"]
    ):
        return None
    follower = tokens[end + 1]
    if follower.kind in OPERAND_KINDS or follower.text in CAST_FOLLOWERS:
        return words
    return None


def if_depth(ifs: list[bool]) -> int:
    """Return the number of if blocks that enclose the innermost block."""
    depth = 0
    for entry in reversed(ifs):
        if not entry:
            break
        depth += 1
    return depth


def opens_if(tokens: Sequence[Token], index: int) -> bool:
    """Tell whether the brace at index opens the block of an if or else."""
    previous = tokens[index - 1].text
    return previous == "else" or (
        previous == ")"
        and tokens[matching(tokens, index - 1, -1) - 1].text == "if"
    )


def block_kind(tokens: Sequence[Token], index: int) -> str:
    """Return the statement whose block the brace at index opens.

    The result is switch, for, while or do, else block.
    """
    if index > 0 and tokens[index - 1].text == ")":
        opener = matching(tokens, index - 1, -1)
        if opener > 0 and tokens[opener - 1].text in (
            "switch",
            "for",
            "while",
        ):
            return tokens[opener - 1].text
    elif index > 0 and tokens[index - 1].text == "do":
        return "do"
    return "block"


def loop_clauses(
    token: Token, inside: list[Token]
) -> tuple[list[list[Token]], list[Token]]:
    """Return the clauses of a loop header to check, and its condition.

    The initial value and the condition of a for loop are checked, if it
    has three clauses; the whole condition of a while loop is.
    """
    if token.text != "for":
        return [inside], inside
    clauses: list[list[Token]] = [[]]
    depth = 0
    for item in inside:
        depth += item.text in OPENING
        depth -= item.text in CLOSING
        if item.text == ";" and depth == 0:
            clauses.append([])
        else:
            clauses[-1].append(item)
    if len(clauses) != FOR_CLAUSES:
        return [], []
    return clauses[:2], clauses[1]


def is_magic_number(item: Token) -> bool:
    """Tell whether a token is a number other than 0 or 1 in decimal."""
    if item.kind != "num":
        return False
    value = re.match(r"[0-9]+", item.text)
    return (
        value is None
        or int(value.group()) > 1
        or re.match(r"0[xX]", item.text) is not None
    )


def has_license(text: str) -> bool:
    """Tell whether the head of a file carries the license header."""
    head = text[:LICENSE_HEAD]
    return (
        LICENSE_IDENTIFIER in head
        and LICENSE_COPYRIGHT.search(head) is not None
        and LICENSE_NOTICE in head
    )


def has_guard(directives: list[Directive], text: str) -> bool:
    """Tell whether the directives guard a header against reinclusion."""
    names = [directive for _, directive in directives]
    guard = (
        re.match(r"#\s*ifndef\s+([A-Z0-9_]+_H)$", names[0]) if names else None
    )
    return not (
        guard is None
        or len(names) < GUARD_DIRECTIVES
        or names[1].split() != ["#define", guard.group(1)]
        or names[-1].split() != ["#endif"]
        or not re.search(
            rf"^#endif /\* {guard.group(1)} \*/$", text, re.MULTILINE
        )
    )


class Checker:
    """Collects the findings of one run."""

    def __init__(self) -> None:
        """Start with no finding."""
        self.findings: list[str] = []

    def report(
        self, path: pathlib.Path, line: int, rule: str, detail: str = ""
    ) -> None:
        """Record a finding unless a documented deviation exempts it."""
        relative = path.as_posix()
        for exempt_rule, pattern, _ in EXEMPTIONS:
            if exempt_rule == rule and (
                fnmatch.fnmatch(relative, pattern)
                or fnmatch.fnmatch(path.name, pattern)
            ):
                return
        message = RULES[rule] + (f": {detail}" if detail else "")
        self.findings.append(f"{relative}:{line}: BARR {rule}: {message}")

    def check_text(self, path: pathlib.Path, text: str) -> None:
        """Check the file rules: characters, width, header and ending."""
        for number, line in enumerate(text.split("\n"), start=1):
            if "\r" in line:
                self.report(path, number, "3.6.a")
            if "\t" in line:
                self.report(path, number, "3.5.a")
            if re.search(r"[^\x20-\x7e\t\r\f]", line):
                self.report(path, number, "3.6.b")
            if len(line) > LINE_LIMIT:
                self.report(path, number, "1.2.a", f"{len(line)} columns")
        if not has_license(text):
            self.report(path, 1, "license")
        if "@file" not in text:
            self.report(path, 1, "2.2.h")
        if not text.endswith("\n\n" + END_OF_FILE + "\n\n") or text.endswith(
            "\n\n\n" + END_OF_FILE + "\n\n"
        ):
            self.report(path, text.count("\n"), "3.3.c")

    def check_comments(
        self, path: pathlib.Path, comments: list[Comment]
    ) -> None:
        """Check comment contents (MISRA C:2025 Rule 3.1 as well)."""
        for line, body in comments:
            if "/*" in body or "//" in body or "\\" in body:
                self.report(path, line, "2.1.b")

    def check_includes(
        self, path: pathlib.Path, directives: list[Directive]
    ) -> None:
        """Check the include and macro rules of the directives."""
        for line, directive in directives:
            include = re.match(r'#\s*include\s*([<"])([^>"]+)[>"]', directive)
            if include:
                delimiter, target = include.group(1, 2)
                if target.startswith("/") or re.match(r"[A-Za-z]:", target):
                    self.report(path, line, "4.3.d", target)
                # Headers end in .h, except the C++ standard headers, such
                # as <cstdint>, which the C++ view of a header may include.
                standard_cxx = delimiter == "<" and "." not in target
                if not target.endswith(".h") and not standard_cxx:
                    self.report(path, line, "4.3.f", target)
                if (
                    path.parts[0] == "inc"
                    and delimiter == '"'
                    and not is_public_header(path.parent / target)
                    and not is_public_header(pathlib.Path("inc") / target)
                ):
                    self.report(path, line, "4.2.d", target)
            if re.match(r"#\s*define\s+[A-Za-z_][A-Za-z0-9_]*\(", directive):
                self.report(path, line, "6.3.a")

    def check_guard(
        self, path: pathlib.Path, directives: list[Directive], text: str
    ) -> None:
        """Check that a header has a guard against multiple inclusion."""
        if not has_guard(directives, text):
            self.report(path, 1, "4.2.b")

    def check_casts(
        self, path: pathlib.Path, tokens: list[Token], text: str
    ) -> None:
        """Check that each cast other than (void) has a comment (1.6.a).

        The comment is on the line of the cast or in the comment lines just
        before the statement that contains it.
        """
        lines = text.split("\n")
        for index, token in enumerate(tokens):
            words = cast_type(tokens, index)
            if words is not None and not self.cast_is_commented(
                lines, token.line
            ):
                self.report(
                    path, token.line, "1.6.a", "(" + " ".join(words) + ")"
                )

    @staticmethod
    def cast_is_commented(lines: list[str], number: int) -> bool:
        """Tell whether a comment explains the cast on line number.

        The comment is on the same line, or heads the block of code (the
        lines up to the previous blank line, BARR 2.2.b) without crossing
        a brace line.
        """
        if "/*" in lines[number - 1] or "//" in lines[number - 1]:
            return True
        position = number - 2
        while position >= 0:
            line = lines[position].strip()
            if line.endswith("*/") or line.startswith(("/*", "*", "//")):
                return True
            if not line or line.startswith(("{", "}")):
                return False
            position -= 1
        return False

    def check_operators(
        self, path: pathlib.Path, tokens: list[Token], index: int
    ) -> None:
        """Check the operands of && and || (1.4.b) and of == (8.6.a)."""
        token = tokens[index]
        if token.text in ("&&", "||"):
            for side in (-1, 1):
                if not is_simple(operand(tokens, index, side, OPERAND_STOPS)):
                    self.report(
                        path,
                        token.line,
                        "1.4.b",
                        "left" if side < 0 else "right",
                    )
        if token.text == "==":
            left = operand(tokens, index, -1, COMPARISON_STOPS)
            right = operand(tokens, index, 1, COMPARISON_STOPS)
            if is_constant_expression(right) and not is_constant_expression(
                left
            ):
                self.report(path, token.line, "8.6.a")

    def check_tokens(self, path: pathlib.Path, tokens: list[Token]) -> None:
        """Check the keyword, expression, loop and switch rules."""
        for index, token in enumerate(tokens):
            if token.kind == "id" and token.text in KEYWORD_RULES:
                self.report(path, token.line, KEYWORD_RULES[token.text])
            if (
                token.kind == "id"
                and len(token.text) > NAME_LIMIT
                and not token.text.startswith(FOREIGN_PREFIXES)
            ):
                self.report(path, token.line, "6.1.d", token.text)
            self.check_operators(path, tokens, index)
            if token.text == "bool":
                self.check_boolean(path, tokens, index)
        self.check_loops(path, tokens)
        self.check_switches(path, tokens)
        self.check_functions(path, tokens)

    def check_function_end(
        self, path: pathlib.Path, start: Token, end: Token, returns: int
    ) -> None:
        """Check the length and the single exit of a function (6.2)."""
        if end.line - start.line - 1 > FUNCTION_LIMIT:
            self.report(
                path,
                start.line,
                "6.2.a",
                f"{end.line - start.line - 1} lines",
            )
        if returns > 1:
            self.report(path, start.line, "6.2.c")

    def check_functions(self, path: pathlib.Path, tokens: list[Token]) -> None:
        """Check function length, single exit and if nesting (6.2, 8.2.b).

        Function bodies are the brace pairs that start in column 1, as the
        Allman layout of .clang-format places them.
        """
        start: Token | None = None
        returns = 0
        ifs: list[bool] = []
        for index, token in enumerate(tokens):
            if token.text == "{" and token.column == 1:
                start, returns, ifs = token, 0, []
            elif start is None:
                continue
            elif token.text == "}" and token.column == 1:
                self.check_function_end(path, start, token, returns)
                start = None
            elif token.text == "return":
                returns += 1
            elif token.text == "{":
                is_if = opens_if(tokens, index)
                ifs.append(is_if)
                if is_if and if_depth(ifs) > IF_DEPTH_LIMIT:
                    self.report(path, token.line, "8.2.b")
            elif token.text == "}" and ifs:
                ifs.pop()

    def check_boolean(
        self, path: pathlib.Path, tokens: list[Token], index: int
    ) -> None:
        """Check that a bool object's name starts with [g][p|pp]b_ (7.1.m)."""
        position = index + 1
        while position < len(tokens) and tokens[position].text in (
            "const",
            "*",
            "volatile",
        ):
            position += 1
        if position + 1 >= len(tokens):
            return
        name = tokens[position]
        follower = tokens[position + 1].text
        if (
            name.kind == "id"
            and follower in ("=", ";", ",", ")", "[")
            and re.match(r"g?(pp|p)?b_", name.text) is None
        ):
            self.report(path, name.line, "7.1.m", name.text)

    def check_loops(self, path: pathlib.Path, tokens: list[Token]) -> None:
        """Check loop conditions: no magic number or assignment (8.4).

        An infinite loop must be written as for (;;).
        """
        for index, token in enumerate(tokens):
            if (
                token.text not in ("for", "while")
                or index + 1 >= len(tokens)
                or tokens[index + 1].text != "("
            ):
                continue
            end = matching(tokens, index + 1, 1)
            inside = tokens[index + 2 : end]
            checked, condition = loop_clauses(token, inside)
            for clause in checked:
                for item in clause:
                    if is_magic_number(item):
                        self.report(path, item.line, "8.4.a", item.text)
            if any(item.text in ASSIGNMENTS for item in condition):
                self.report(path, token.line, "8.4.b")
            if (
                token.text == "while"
                and len(inside) == 1
                and inside[0].text in ("1", "1U", "true")
            ):
                self.report(path, token.line, "8.4.c")

    def check_break(
        self, path: pathlib.Path, stack: list[Block], token: Token
    ) -> None:
        """Check that a break of a switch lines up with its label (8.3.a)."""
        for block in reversed(stack):
            if block.kind in LOOP_KEYWORDS:
                return
            if block.kind == "switch":
                if block.label_column != token.column:
                    self.report(path, token.line, "8.3.a")
                return

    def check_switches(self, path: pathlib.Path, tokens: list[Token]) -> None:
        """Check that each break of a switch lines up with the label above."""
        stack: list[Block] = []
        for index, token in enumerate(tokens):
            if token.text == "{":
                stack.append(Block(block_kind(tokens, index)))
            elif token.text == "}":
                if stack:
                    stack.pop()
            elif token.text in ("case", "default") and stack:
                switch = next(
                    (
                        block
                        for block in reversed(stack)
                        if block.kind == "switch"
                    ),
                    None,
                )
                if switch is not None:
                    switch.label_column = token.column
            elif token.text == "break":
                self.check_break(path, stack, token)

    def check_module_names(self, paths: list[pathlib.Path]) -> None:
        """Check module names: characters, uniqueness, standard headers."""
        stems: dict[str, list[pathlib.Path]] = {}
        for path in paths:
            module = module_path(path)
            stems.setdefault(module.stem, []).append(path)
            if re.fullmatch(r"[a-z0-9_]+\.[ch]", module.name) is None:
                self.report(path, 1, "4.1.a")
            if module.suffix == ".h" and module.stem in STANDARD_HEADERS:
                self.report(path, 1, "4.1.c")
        prefixes: dict[str, list[str]] = {}
        for stem in stems:
            prefixes.setdefault(stem[:NAME_PREFIX], []).append(stem)
        for group in prefixes.values():
            if len(group) > 1:
                for stem in group:
                    self.report(
                        stems[stem][0], 1, "4.1.b", ", ".join(sorted(group))
                    )

    def check_sources(self, paths: list[pathlib.Path]) -> None:
        """Check the main() convention and each source's own header."""
        headers = {
            module_path(path).stem: module_path(path)
            for path in paths
            if module_path(path).suffix == ".h"
        }
        for path in paths:
            if path.suffix != ".c":
                continue
            code, _ = split_comments(read(path), keep_literals=True)
            has_main = re.search(r"\bint\s+main\s*\(", code) is not None
            if has_main != ("main" in path.stem):
                self.report(path, 1, "4.1.d")
            header = headers.get(path.stem)
            if header is None:
                self.report(path, 1, "4.2.a")
                continue
            first = re.search(
                r'^\s*#\s*include\s*"([^"]+)"', code, re.MULTILINE
            )
            if (
                first is None
                or pathlib.PurePosixPath(first.group(1)).name != header.name
            ):
                self.report(path, 1, "4.3.c", header.name)

    def check_modules(self, paths: list[pathlib.Path]) -> None:
        """Check module names, headers and the main() convention."""
        self.check_module_names(paths)
        self.check_sources(paths)

    def check_file(self, path: pathlib.Path) -> None:
        """Check every rule that concerns one file only."""
        text = read(path)
        code, comments = split_comments(text)
        original, _ = split_comments(text, keep_literals=True)
        tokens, directives = tokenize(code, original)
        self.check_text(path, text)
        self.check_comments(path, comments)
        self.check_includes(path, directives)
        if module_path(path).suffix == ".h":
            self.check_guard(path, directives, text)
        self.check_tokens(path, tokens)
        self.check_casts(path, tokens, text)


def read(path: pathlib.Path) -> str:
    """Read a file as text, keeping every character."""
    return (ROOT / path).read_bytes().decode("utf-8", errors="replace")


def tracked_paths() -> list[pathlib.Path]:
    """Return the C files known to git under the source directories."""
    output = subprocess.run(
        [
            "git",
            "ls-files",
            "--cached",
            "--others",
            "--exclude-standard",
            "--",
            "*.c",
            "*.h",
            f"*.h{TEMPLATE_SUFFIX}",
        ],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    paths = [pathlib.Path(line) for line in output.splitlines()]
    return [
        path
        for path in paths
        if path.parts[0] in SOURCE_DIRS and (ROOT / path).is_file()
    ]


def module_path(path: pathlib.Path) -> pathlib.Path:
    """Return the path of the file that path is, or that it generates.

    A header template, such as xxh3_version.h.in, stands for the header
    that CMake generates from it, xxh3_version.h.
    """
    if path.suffix == TEMPLATE_SUFFIX:
        return path.with_suffix("")
    return path


def is_public_header(path: pathlib.Path) -> bool:
    """Tell whether a header, or the template it comes from, exists."""
    return (ROOT / path).is_file() or (
        ROOT / f"{path}{TEMPLATE_SUFFIX}"
    ).is_file()


def is_fixture(path: pathlib.Path) -> bool:
    """Tell whether a path is a seeded-fault fixture of the gate tests."""
    return any(path.parts[: len(parts)] == parts for parts in FIXTURE_DIRS)


def default_paths(tracked: list[pathlib.Path]) -> list[pathlib.Path]:
    """Return the tracked C files that are checked by default."""
    return [path for path in tracked if not is_fixture(path)]


def select(
    tracked: list[pathlib.Path], files: list[pathlib.Path]
) -> list[pathlib.Path] | None:
    """Return the tracked files named on the command line.

    Return None when a name is not a C file known to git under the source
    directories: checking nothing would pass silently.
    """
    by_path = {(ROOT / path).resolve(): path for path in tracked}
    selected = [by_path.get(path.resolve()) for path in files]
    unknown = [
        str(name)
        for name, path in zip(files, selected, strict=True)
        if path is None
    ]
    if unknown:
        print(
            "check_style: not a C file known to git under "
            f"{', '.join(SOURCE_DIRS)}: {', '.join(unknown)}",
            file=sys.stderr,
        )
        return None
    return [path for path in selected if path is not None]


def list_rules() -> None:
    """Print the checked rules and the exemptions."""
    for rule, text in RULES.items():
        print(f"BARR {rule}: {text}")
    for rule, pattern, deviation in EXEMPTIONS:
        print(f"exempt: BARR {rule} for {pattern} ({deviation})")


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "--list-rules",
        action="store_true",
        help="print the checked rules and exemptions",
    )
    parser.add_argument("files", nargs="*", type=pathlib.Path)
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Check the files given, or every C file; return the exit status."""
    options = parse_arguments()
    if options.list_rules:
        list_rules()
        return 0

    tracked = tracked_paths()
    paths = default_paths(tracked)
    if options.files:
        chosen = select(tracked, options.files)
        if chosen is None:
            return USAGE_ERROR
        selected = sorted(set(chosen))
    else:
        selected = paths
    checker = Checker()
    for path in selected:
        checker.check_file(path)
    # Module rules need every module, even when only some files changed.
    # When files are named, the fixtures join them (a fixture's header is a
    # module file too); the findings are then limited to the named files.
    checker.check_modules(tracked if options.files else paths)
    findings = sorted(set(checker.findings))
    if options.files:
        names = {path.as_posix() for path in selected}
        findings = [
            item for item in findings if item.split(":", 1)[0] in names
        ]
    for finding in findings:
        print(finding)
    print(
        f"check_style: {len(selected)} files, {len(findings)} findings",
        file=sys.stderr,
    )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
