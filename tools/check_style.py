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
or new, not ignored) is checked. Each finding names the BARR-C:2018 rule
it breaks; the exit status is 1 when there is any finding.

clang-format enforces the layout rules (braces, indentation, spacing,
alignment, line endings) and clang-tidy the naming rules it can express.
This script covers the rest: file, module and comment rules, keywords,
switch and loop layout, operand parentheses and comparison order. The
documented deviations of doc/compliance/deviations.md are applied by path
in EXEMPTIONS; there is no inline suppression.
"""

import argparse
import fnmatch
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("inc", "src", "test", "bench", "example", "doc")
LINE_LIMIT = 80
FUNCTION_LIMIT = 100
IF_DEPTH_LIMIT = 2
NAME_LIMIT = 31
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
# Tokens after which "(" cannot start a cast: calls, sizeof and the like.
NOT_CAST_BEFORE = {
    "sizeof",
    "alignof",
    "_Alignof",
    "typeof",
    "_BitInt",
    "static_assert",
    "if",
    "while",
    "for",
    "switch",
    "return",
}


class Token:
    """A lexical token with its line and column (both from 1)."""

    def __init__(self, kind, text, line, column):
        self.kind = kind
        self.text = text
        self.line = line
        self.column = column

    def is_constant(self):
        """True for literals, NULL, true, false and UPPER_CASE names."""
        if self.kind in ("num", "str", "chr"):
            return True
        return self.kind == "id" and (
            self.text in ("NULL", "true", "false")
            or re.fullmatch(r"[A-Z][A-Z0-9_]*", self.text) is not None
        )


def split_comments(text, keep_literals=False):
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


def tokenize(code, original):
    """Split blanked code into tokens, and list the directives.

    Directives come from original, the text with comments blanked but
    literals kept, and their lines are not tokenized.
    """
    tokens = []
    directives = []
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
            if kind != "space":
                tokens.append(Token(kind, match.group(), number, position + 1))
            position = match.end()
    return tokens, directives


def matching(tokens, index, step):
    """Index of the bracket matching tokens[index], scanning by step."""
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


def operand(tokens, index, step, stops):
    """Tokens of the operand next to the operator at index."""
    result = []
    position = index + step
    opening = OPENING if step > 0 else CLOSING
    while 0 <= position < len(tokens):
        text = tokens[position].text
        if text in stops or text in opening.values():
            break
        if text in opening:
            end = matching(tokens, position, step)
            group = tokens[min(position, end) : max(position, end) + 1]
            result = result + group if step > 0 else group + result
            position = end + step
            continue
        result = (
            result + [tokens[position]]
            if step > 0
            else [tokens[position]] + result
        )
        position += step
    return result


def is_simple(tokens):
    """True for one identifier or constant, or one parenthesized group."""
    if len(tokens) == 1:
        return tokens[0].kind in ("id", "num", "str", "chr")
    return (
        len(tokens) >= 2
        and tokens[0].text == "("
        and matching(tokens, 0, 1) == len(tokens) - 1
    )


def is_constant_expression(tokens):
    """True when every name in the operand is a constant."""
    names = [token for token in tokens if token.kind == "id"]
    return (
        bool(tokens)
        and all(token.is_constant() for token in names)
        and "sizeof" not in (token.text for token in tokens)
    )


class Checker:
    """Collects the findings of one run."""

    def __init__(self):
        self.findings = []

    def report(self, path, line, rule, detail=""):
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

    def check_text(self, path, text):
        """File-level rules: characters, line width, header, ending."""
        for number, line in enumerate(text.split("\n"), start=1):
            if "\r" in line:
                self.report(path, number, "3.6.a")
            if "\t" in line:
                self.report(path, number, "3.5.a")
            if re.search(r"[^\x20-\x7e\t\r\f]", line):
                self.report(path, number, "3.6.b")
            if len(line) > LINE_LIMIT:
                self.report(path, number, "1.2.a", f"{len(line)} columns")
        head = text[:600]
        if (
            "SPDX-License-Identifier: MPL-2.0" not in head
            or re.search(
                r"Copyright \(c\) [0-9]{4}(-[0-9]{4})? "
                r"FredericCJF",
                head,
            )
            is None
            or "This Source Code Form is subject to the terms of the "
            "Mozilla Public"
            not in head
        ):
            self.report(path, 1, "license")
        if "@file" not in text:
            self.report(path, 1, "2.2.h")
        if not text.endswith("\n\n" + END_OF_FILE + "\n\n") or text.endswith(
            "\n\n\n" + END_OF_FILE + "\n\n"
        ):
            self.report(path, text.count("\n"), "3.3.c")

    def check_comments(self, path, comments):
        """Comment contents (MISRA C:2025 Rule 3.1 as well)."""
        for line, body in comments:
            if "/*" in body or "//" in body or "\\" in body:
                self.report(path, line, "2.1.b")

    def check_directives(self, path, directives, is_header, text):
        """Include, guard and macro rules."""
        for line, directive in directives:
            include = re.match(r'#\s*include\s*[<"]([^>"]+)[>"]', directive)
            if include:
                target = include.group(1)
                if target.startswith("/") or re.match(r"[A-Za-z]:", target):
                    self.report(path, line, "4.3.d", target)
                if not target.endswith(".h"):
                    self.report(path, line, "4.3.f", target)
                if (
                    path.parts[0] == "inc"
                    and directive.split()[1][0] == '"'
                    and not (ROOT / path.parent / target).is_file()
                    and not (ROOT / "inc" / target).is_file()
                ):
                    self.report(path, line, "4.2.d", target)
            if re.match(r"#\s*define\s+[A-Za-z_][A-Za-z0-9_]*\(", directive):
                self.report(path, line, "6.3.a")
        if is_header:
            names = [directive for _, directive in directives]
            guard = (
                re.match(r"#\s*ifndef\s+([A-Z0-9_]+_H)$", names[0])
                if names
                else None
            )
            if (
                guard is None
                or len(names) < 3
                or names[1].split() != ["#define", guard.group(1)]
                or names[-1].split() != ["#endif"]
                or not re.search(
                    rf"^#endif /\* {guard.group(1)} \*/$", text, re.MULTILINE
                )
            ):
                self.report(path, 1, "4.2.b")

    def check_casts(self, path, tokens, text):
        """Each cast other than (void) has a comment (BARR 1.6.a).

        The comment is on the line of the cast or in the comment lines just
        before the statement that contains it.
        """
        lines = text.split("\n")
        for index, token in enumerate(tokens):
            if token.text != "(" or index + 1 >= len(tokens):
                continue
            previous = tokens[index - 1] if index > 0 else None
            if previous is not None and (
                previous.kind == "id"
                and previous.text not in ("return",)
                or previous.text in (")", "]")
            ):
                continue
            end = matching(tokens, index, 1)
            inside = tokens[index + 1 : end]
            if not inside or end + 1 >= len(tokens):
                continue
            words = [
                item.text
                for item in inside
                if item.text not in ("*", "(", ")") and item.kind != "num"
            ]
            if not words or not all(
                word in TYPE_WORDS
                or word.endswith("_t")
                or word.startswith(("__m", "sv", "v"))
                and word.endswith("_t")
                for word in words
            ):
                continue
            if words in (["void"],):
                continue
            follower = tokens[end + 1]
            if not (
                follower.kind in ("id", "num", "str", "chr")
                or follower.text in ("(", "-", "~", "!", "*", "&", "++", "--")
            ):
                continue
            if not self.cast_is_commented(lines, token.line):
                self.report(
                    path, token.line, "1.6.a", "(" + " ".join(words) + ")"
                )

    @staticmethod
    def cast_is_commented(lines, number):
        """True when a comment explains the cast on line number.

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

    def check_tokens(self, path, tokens):
        """Keyword, expression, loop and switch rules."""
        keywords = {
            "auto": "1.7.a",
            "register": "1.7.b",
            "goto": "1.7.c",
            "continue": "1.7.d",
            "short": "5.2.b",
            "long": "5.2.b",
        }
        for index, token in enumerate(tokens):
            if token.kind == "id" and token.text in keywords:
                self.report(path, token.line, keywords[token.text])
            if (
                token.kind == "id"
                and len(token.text) > NAME_LIMIT
                and not token.text.startswith(FOREIGN_PREFIXES)
            ):
                self.report(path, token.line, "6.1.d", token.text)
            if token.text in ("&&", "||"):
                for side in (-1, 1):
                    if not is_simple(
                        operand(tokens, index, side, OPERAND_STOPS)
                    ):
                        self.report(
                            path,
                            token.line,
                            "1.4.b",
                            "left" if side < 0 else "right",
                        )
            if token.text == "==":
                left = operand(tokens, index, -1, COMPARISON_STOPS)
                right = operand(tokens, index, 1, COMPARISON_STOPS)
                if is_constant_expression(
                    right
                ) and not is_constant_expression(left):
                    self.report(path, token.line, "8.6.a")
            if token.text == "bool":
                self.check_boolean(path, tokens, index)
        self.check_loops(path, tokens)
        self.check_switches(path, tokens)
        self.check_functions(path, tokens)

    def check_functions(self, path, tokens):
        """Function length, single exit and if nesting (BARR 6.2, 8.2.b).

        Function bodies are the brace pairs that start in column 1, as the
        Allman layout of .clang-format places them.
        """
        start = None
        returns = 0
        ifs = []
        for index, token in enumerate(tokens):
            if token.text == "{" and token.column == 1:
                start, returns, ifs = token, 0, []
            elif start is None:
                continue
            elif token.text == "}" and token.column == 1:
                if token.line - start.line - 1 > FUNCTION_LIMIT:
                    self.report(
                        path,
                        start.line,
                        "6.2.a",
                        f"{token.line - start.line - 1} lines",
                    )
                if returns > 1:
                    self.report(path, start.line, "6.2.c")
                start = None
            elif token.text == "return":
                returns += 1
            elif token.text == "{":
                previous = tokens[index - 1].text
                is_if = previous == "else" or (
                    previous == ")"
                    and tokens[matching(tokens, index - 1, -1) - 1].text
                    == "if"
                )
                ifs.append(is_if)
                depth = 0
                for entry in reversed(ifs):
                    if not entry:
                        break
                    depth += 1
                if is_if and depth > IF_DEPTH_LIMIT:
                    self.report(path, token.line, "8.2.b")
            elif token.text == "}" and ifs:
                ifs.pop()

    def check_boolean(self, path, tokens, index):
        """A bool object's name starts with [g][p|pp]b_ (BARR 7.1.o)."""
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

    def check_loops(self, path, tokens):
        """Loop conditions: no magic numbers, no assignment, no for(;;)."""
        for index, token in enumerate(tokens):
            if (
                token.text not in ("for", "while")
                or index + 1 >= len(tokens)
                or tokens[index + 1].text != "("
            ):
                continue
            end = matching(tokens, index + 1, 1)
            inside = tokens[index + 2 : end]
            if token.text == "for":
                clauses = [[]]
                depth = 0
                for item in inside:
                    depth += item.text in OPENING
                    depth -= item.text in CLOSING
                    if item.text == ";" and depth == 0:
                        clauses.append([])
                    else:
                        clauses[-1].append(item)
                checked = clauses[:2] if len(clauses) == 3 else []
                condition = clauses[1] if len(clauses) == 3 else []
            else:
                checked = [inside]
                condition = inside
            for clause in checked:
                for item in clause:
                    value = re.match(r"[0-9]+", item.text)
                    if item.kind == "num" and (
                        value is None
                        or int(value.group()) > 1
                        or re.match(r"0[xX]", item.text)
                    ):
                        self.report(path, item.line, "8.4.a", item.text)
            if any(item.text in ASSIGNMENTS for item in condition):
                self.report(path, token.line, "8.4.b")
            if (
                token.text == "while"
                and len(inside) == 1
                and inside[0].text in ("1", "1U", "true")
            ):
                self.report(path, token.line, "8.4.c")

    def check_switches(self, path, tokens):
        """In a switch, each break lines up with the case label above."""
        stack = []
        for index, token in enumerate(tokens):
            if token.text == "{":
                kind = "block"
                if index > 0 and tokens[index - 1].text == ")":
                    opener = matching(tokens, index - 1, -1)
                    if opener > 0 and tokens[opener - 1].text in (
                        "switch",
                        "for",
                        "while",
                    ):
                        kind = tokens[opener - 1].text
                elif index > 0 and tokens[index - 1].text == "do":
                    kind = "do"
                stack.append([kind, None])
            elif token.text == "}":
                if stack:
                    stack.pop()
            elif token.text in ("case", "default") and stack:
                for frame in reversed(stack):
                    if frame[0] == "switch":
                        frame[1] = token.column
                        break
            elif token.text == "break":
                for frame in reversed(stack):
                    if frame[0] in ("for", "while", "do"):
                        break
                    if frame[0] == "switch":
                        if frame[1] != token.column:
                            self.report(path, token.line, "8.3.a")
                        break

    def check_modules(self, paths):
        """Module names, headers and the main() convention."""
        stems = {}
        for path in paths:
            stems.setdefault(path.stem, []).append(path)
            if re.fullmatch(r"[a-z0-9_]+\.[ch]", path.name) is None:
                self.report(path, 1, "4.1.a")
            if path.suffix == ".h" and path.stem in STANDARD_HEADERS:
                self.report(path, 1, "4.1.c")
        prefixes = {}
        for stem in stems:
            prefixes.setdefault(stem[:8], []).append(stem)
        for prefix, group in prefixes.items():
            if len(group) > 1:
                for stem in group:
                    self.report(
                        stems[stem][0], 1, "4.1.b", ", ".join(sorted(group))
                    )
        headers = {path.stem: path for path in paths if path.suffix == ".h"}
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


def read(path):
    """Read a file as text, keeping every character."""
    return (ROOT / path).read_bytes().decode("utf-8", errors="replace")


def default_paths():
    """C files known to git under the source directories."""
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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--list-rules",
        action="store_true",
        help="print the checked rules and exemptions",
    )
    parser.add_argument("files", nargs="*", type=pathlib.Path)
    options = parser.parse_args()
    if options.list_rules:
        for rule, text in RULES.items():
            print(f"BARR {rule}: {text}")
        for rule, pattern, deviation in EXEMPTIONS:
            print(f"exempt: BARR {rule} for {pattern} ({deviation})")
        return 0

    paths = default_paths()
    if options.files:
        wanted = {path.resolve() for path in options.files}
        selected = [
            path for path in paths if (ROOT / path).resolve() in wanted
        ]
    else:
        selected = paths
    checker = Checker()
    for path in selected:
        text = read(path)
        code, comments = split_comments(text)
        original, _ = split_comments(text, keep_literals=True)
        tokens, directives = tokenize(code, original)
        checker.check_text(path, text)
        checker.check_comments(path, comments)
        checker.check_directives(path, directives, path.suffix == ".h", text)
        checker.check_tokens(path, tokens)
        checker.check_casts(path, tokens, text)
    # Module rules need every module, even when only some files changed.
    checker.check_modules(paths)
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
