# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_style.py.

Callers: the CI style job (no argument: every C file known to git) and
the pre-commit hook (the staged C files, from the repository root).
"""

import pathlib

import pytest

import check_style
from tests.support import C_LICENSE, Repo, create_repo, lines

HEADER = f"""{C_LICENSE}
/**
 * @file
 * @brief A sample module.
 */

#ifndef SAMPLE_H
#define SAMPLE_H

#include <stdint.h>

/**
 * @brief Add the numbers below a limit.
 */
uint32_t sample_sum(uint32_t limit);

#endif /* SAMPLE_H */

/*** end of file ***/

"""


def source(body: str = "", top: str = "") -> str:
    """A compliant module; body goes into its function, top after #include."""
    return f"""{C_LICENSE}
/**
 * @file
 * @brief A sample module.
 */

#include "sample.h"

#include <stdbool.h>
{top}
/** Number of rounds. */
#define SAMPLE_ROUNDS (4U)

uint32_t
sample_sum(uint32_t limit)
{{
    uint32_t total = 0U;
    bool     b_done = false;
{body}
    for (uint32_t index = 0U; index < SAMPLE_ROUNDS; index++)
    {{
        if ((index < limit) && (!b_done))
        {{
            total += index;
        }}
        else
        {{
            b_done = true;
        }}
    }}

    switch (total)
    {{
        case 0U:
            total = 1U;
        break;
        default:
        break;
    }}

    return total;
}}

/*** end of file ***/

"""


def make(tmp_path: pathlib.Path, files: dict[str, str]) -> Repo:
    """A repository with the compliant module, overridden by files."""
    return create_repo(
        tmp_path / "repo",
        {"src/sample.h": HEADER, "src/sample.c": source(), **files},
    )


def line_of(text: str, needle: str) -> int:
    """The number of the first line that contains needle."""
    for number, line in enumerate(text.split("\n"), start=1):
        if needle in line:
            return number
    raise AssertionError(needle)


def summary(files: int, findings: int) -> str:
    return f"check_style: {files} files, {findings} findings\n"


def test_compliant_module(tmp_path: pathlib.Path) -> None:
    repo = make(tmp_path, {})
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr == summary(2, 0)


def test_list_rules(repo: Repo) -> None:
    result = repo.tool("check_style.py", "--list-rules")
    assert result.returncode == 0
    assert result.stderr == ""
    output = result.stdout.splitlines()
    assert len(output) == len(check_style.RULES) + 4
    assert output[0] == "BARR 1.2.a: line longer than 80 characters"
    assert "BARR 8.6.a: constant on the right of ==" in output
    assert "BARR license: missing SPDX MPL-2.0 license header" in output
    assert output[-4:] == [
        "exempt: BARR 5.2.b for src/xxh3_cpu.c (DEV-02)",
        "exempt: BARR 5.2.b for test/* (DEV-07)",
        "exempt: BARR 5.2.b for bench/* (DEV-07)",
        "exempt: BARR 4.2.a for *_main.c (DEV-07)",
    ]


def test_list_rules_ignores_files(repo: Repo) -> None:
    result = repo.tool("check_style.py", "--list-rules", "src/none.c")
    assert result.returncode == 0
    assert result.stdout.startswith("BARR 1.2.a:")


# Rules found by a snippet placed in the function body or after the
# includes. Each case: snippet, place, rule and detail, and the text of
# the line that the finding names.
SNIPPETS = [
    (
        "    if (total < limit && b_done)\n    {\n        total++;\n    }\n",
        "body",
        (
            "1.4.b: operand of && or || is neither a single identifier or "
            "constant nor parenthesized: left"
        ),
        "&& b_done",
    ),
    (
        "    if (b_done || total < limit)\n    {\n        total++;\n    }\n",
        "body",
        (
            "1.4.b: operand of && or || is neither a single identifier or "
            "constant nor parenthesized: right"
        ),
        "|| total",
    ),
    (
        "    total = (uint32_t)limit;\n",
        "body",
        (
            "1.6.a: cast without a comment on its line or before its "
            "statement: (uint32_t)"
        ),
        "(uint32_t)limit",
    ),
    (
        "    total = (uint8_t const *)&limit;\n",
        "body",
        (
            "1.6.a: cast without a comment on its line or before its "
            "statement: (uint8_t const)"
        ),
        "(uint8_t",
    ),
    (
        "    total = (__m128i)limit;\n",
        "body",
        (
            "1.6.a: cast without a comment on its line or before its "
            "statement: (__m128i)"
        ),
        "(__m128i)limit",
    ),
    ("    auto uint32_t spare = 0U;\n", "body", "1.7.a: auto keyword", "auto"),
    (
        "    register uint32_t spare = 0U;\n",
        "body",
        "1.7.b: register keyword",
        "register",
    ),
    ("    goto done;\n", "body", "1.7.c: goto keyword", "goto"),
    ("    continue;\n", "body", "1.7.d: continue keyword", "continue"),
    (
        "    /* See https://example.com. */\n",
        "body",
        "2.1.b: comment contains /*, // or a backslash",
        "https",
    ),
    (
        "    /* A \\ backslash. */\n",
        "body",
        "2.1.b: comment contains /*, // or a backslash",
        "backslash",
    ),
    ("\ttotal++;\n", "body", "3.5.a: tab character", "\t"),
    ("    total++;\r\n", "body", "3.6.a: carriage return", "\r"),
    (
        "    /* Caf\u00e9. */\n",
        "body",
        "3.6.b: non-printable or non-ASCII character",
        "Caf",
    ),
    (
        "    /* " + "x" * 71 + " */\n",
        "body",
        "1.2.a: line longer than 80 characters: 81 columns",
        "xxxx",
    ),
    ("    long spare = 0;\n", "body", "5.2.b: short or long keyword", "long"),
    (
        "    short spare = 0;\n",
        "body",
        "5.2.b: short or long keyword",
        "short",
    ),
    (
        "    uint32_t sample_a_much_too_long_identifier_name = 0U;\n",
        "body",
        (
            "6.1.d: identifier longer than 31 characters: "
            "sample_a_much_too_long_identifier_name"
        ),
        "much_too_long",
    ),
    (
        "    bool done = false;\n",
        "body",
        "7.1.m: Boolean variable name does not start with b_: done",
        "bool done",
    ),
    (
        (
            "    for (uint32_t spare = 0U; spare < 10U; spare++)\n"
            "    {\n        total++;\n    }\n"
        ),
        "body",
        "8.4.a: magic number as loop initial value or endpoint: 10U",
        "spare < 10U",
    ),
    (
        (
            "    for (uint32_t spare = 2U; spare < limit; spare++)\n"
            "    {\n        total++;\n    }\n"
        ),
        "body",
        "8.4.a: magic number as loop initial value or endpoint: 2U",
        "spare = 2U",
    ),
    (
        "    while (total < 0x1U)\n    {\n        total++;\n    }\n",
        "body",
        "8.4.a: magic number as loop initial value or endpoint: 0x1U",
        "0x1U",
    ),
    (
        "    while ((total = limit) != 0U)\n    {\n        limit--;\n    }\n",
        "body",
        "8.4.b: assignment in a loop condition",
        "while ((total",
    ),
    (
        "    while (1)\n    {\n        total++;\n    }\n",
        "body",
        "8.4.c: infinite loop not written as for (;;)",
        "while (1)",
    ),
    (
        "    while (true)\n    {\n        total++;\n    }\n",
        "body",
        "8.4.c: infinite loop not written as for (;;)",
        "while (true)",
    ),
    (
        "    if (total == 0U)\n    {\n        total = 1U;\n    }\n",
        "body",
        "8.6.a: constant on the right of ==",
        "total == 0U",
    ),
    (
        "    if (total == SAMPLE_ROUNDS)\n    {\n        total = 1U;\n    }\n",
        "body",
        "8.6.a: constant on the right of ==",
        "total == SAMPLE",
    ),
    (
        "#define SAMPLE_TWICE(x) ((x) * 2U)\n",
        "top",
        "6.3.a: function-like macro",
        "SAMPLE_TWICE",
    ),
    (
        '#include "/usr/include/stdio.h"\n',
        "top",
        "4.3.d: absolute path in an include directive: /usr/include/stdio.h",
        "/usr/include",
    ),
    (
        '#include "C:/include/stdio.h"\n',
        "top",
        "4.3.d: absolute path in an include directive: C:/include/stdio.h",
        "C:/include",
    ),
    (
        '#include "other.c"\n',
        "top",
        "4.3.f: source file included: other.c",
        "other.c",
    ),
    (
        "#include <other.c>\n",
        "top",
        "4.3.f: source file included: other.c",
        "other.c",
    ),
    # Only a standard C++ header, in angle brackets, has no extension.
    (
        '#include "cstdint"\n',
        "top",
        "4.3.f: source file included: cstdint",
        "cstdint",
    ),
]


@pytest.mark.parametrize(
    ("snippet", "place", "finding", "marker"),
    SNIPPETS,
    ids=[
        f"{case[2].split(':')[0]}-{index}"
        for index, case in enumerate(SNIPPETS)
    ],
)
def test_rule_finding(
    tmp_path: pathlib.Path,
    snippet: str,
    place: str,
    finding: str,
    marker: str,
) -> None:
    text = source(**{place: snippet})
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    line = line_of(text, marker)
    assert result.returncode == 1
    assert result.stdout == f"src/sample.c:{line}: BARR {finding}\n"
    assert result.stderr == summary(2, 1)


@pytest.mark.parametrize(
    ("snippet", "place"),
    [
        ("    total = (uint32_t)limit; /* Widen. */\n", "body"),
        ("    /* Widen the limit. */\n    total = (uint32_t)limit;\n", "body"),
        (
            (
                "    /*\n     * Widen the limit.\n     */\n"
                "    total = (uint32_t)limit;\n"
            ),
            "body",
        ),
        ("    (void)limit;\n", "body"),
        ("    total = sizeof(uint32_t);\n", "body"),
        ("    total = sample_sum(limit);\n", "body"),
        ("    if (0U == total)\n    {\n        total = 1U;\n    }\n", "body"),
        (
            (
                "    if (SAMPLE_ROUNDS == 4U)\n"
                "    {\n        total = 1U;\n    }\n"
            ),
            "body",
        ),
        ("    for (;;)\n    {\n        total++;\n    }\n", "body"),
        (
            (
                "    for (uint32_t spare = 1U; spare < limit; spare++)\n"
                "    {\n    }\n"
            ),
            "body",
        ),
        ("    uint32_t XXH_a_foreign_name_that_is_very_long = 0U;\n", "body"),
        (
            "    uint32_t __builtin_a_reserved_name_that_is_long = 0U;\n",
            "body",
        ),
        ("    bool const *pb_flag = &b_done;\n", "body"),
        ("    bool gb_flag = false;\n", "body"),
        ('    char const *p_text = "// not a comment \\\\ ";\n', "body"),
        # The delimiter of a line comment is not part of its contents.
        ("    // A line comment.\n", "body"),
        ("#define SAMPLE_VALUE (2U)\n", "top"),
        ("#include <stdio.h>\n", "top"),
        # The C++ view of a public header includes a C++ standard header.
        ("#ifdef __cplusplus\n#include <cstdint>\n#endif\n", "top"),
    ],
)
def test_compliant_snippet(
    tmp_path: pathlib.Path, snippet: str, place: str
) -> None:
    repo = make(tmp_path, {"src/sample.c": source(**{place: snippet})})
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")


def test_cast_comment_does_not_cross_a_blank_line(
    tmp_path: pathlib.Path,
) -> None:
    text = source(
        "    /* Widen the limit. */\n\n    total = (uint32_t)limit;\n"
    )
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        f"src/sample.c:{line_of(text, '(uint32_t)limit')}: BARR 1.6.a: cast "
        "without a comment on its line or before its statement: (uint32_t)\n"
    )


def test_function_rules(tmp_path: pathlib.Path) -> None:
    body = (
        "    if (0U == limit)\n    {\n        return 0U;\n    }\n"
        "    if (b_done)\n    {\n"
        "        if (b_done)\n        {\n"
        "            if (b_done)\n            {\n"
        "                total++;\n"
        "            }\n        }\n    }\n"
    ) + "    total++;\n" * 80
    text = source(body)
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    start = line_of(text, "{")
    nested = line_of(text, "            {")
    assert result.returncode == 1
    assert lines(result.stdout) == sorted(
        [
            (
                f"src/sample.c:{start}: BARR 6.2.a: function longer than "
                "100 lines: 119 lines"
            ),
            (
                f"src/sample.c:{start}: BARR 6.2.c: function with more than "
                "one return statement"
            ),
            (
                f"src/sample.c:{nested}: BARR 8.2.b: if statements nested "
                "deeper than two levels"
            ),
        ]
    )
    assert result.stderr == summary(2, 3)


def test_else_if_counts_as_nesting(tmp_path: pathlib.Path) -> None:
    body = (
        "    if (b_done)\n    {\n        total++;\n    }\n"
        "    else\n    {\n"
        "        if (b_done)\n        {\n"
        "            total++;\n"
        "        }\n    }\n"
    )
    repo = make(tmp_path, {"src/sample.c": source(body)})
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")


def test_break_not_aligned_with_case(tmp_path: pathlib.Path) -> None:
    text = source().replace(
        "            total = 1U;\n        break;",
        "            total = 1U;\n            break;",
    )
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        f"src/sample.c:{line_of(text, '            break;')}: BARR 8.3.a: "
        "break not aligned with its case label\n"
    )


def test_break_of_a_loop_inside_a_switch_is_ignored(
    tmp_path: pathlib.Path,
) -> None:
    text = source().replace(
        "            total = 1U;\n",
        "            for (;;)\n            {\n                break;\n"
        "            }\n",
    )
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")


# File rules.


def test_file_without_license_file_comment_and_ending(
    tmp_path: pathlib.Path,
) -> None:
    text = "#ifndef SAMPLE_H\n#define SAMPLE_H\n\n#endif /* SAMPLE_H */\n"
    repo = make(tmp_path, {"src/sample.h": text})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        "src/sample.h:1: BARR 2.2.h: file without a Doxygen @file comment",
        "src/sample.h:1: BARR license: missing SPDX MPL-2.0 license header",
        (
            "src/sample.h:4: BARR 3.3.c: file does not end with the "
            "end-of-file comment and a blank line"
        ),
    ]


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Copyright (c) 2026 FredericCJF", "Copyright (c) 2026 Someone"),
        ("SPDX-License-Identifier: MPL-2.0", "SPDX-License-Identifier: MIT"),
        ("This Source Code Form is subject", "This code is subject"),
    ],
)
def test_incomplete_license(
    tmp_path: pathlib.Path, old: str, new: str
) -> None:
    repo = make(tmp_path, {"src/sample.h": HEADER.replace(old, new)})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        "src/sample.h:1: BARR license: missing SPDX MPL-2.0 license header\n"
    )


def test_license_with_a_year_range(tmp_path: pathlib.Path) -> None:
    text = HEADER.replace("(c) 2026 ", "(c) 2025-2026 ")
    repo = make(tmp_path, {"src/sample.h": text})
    assert repo.tool("check_style.py").returncode == 0


@pytest.mark.parametrize(
    "ending",
    [
        "#endif /* SAMPLE_H */\n\n/*** end of file ***/\n",
        "#endif /* SAMPLE_H */\n\n\n/*** end of file ***/\n\n",
        "#endif /* SAMPLE_H */\n/*** end of file ***/\n\n",
        "#endif /* SAMPLE_H */\n\n/*** end of file ***/\n\n\n",
    ],
)
def test_bad_file_ending(tmp_path: pathlib.Path, ending: str) -> None:
    text = HEADER.split("#endif", maxsplit=1)[0] + ending
    repo = make(tmp_path, {"src/sample.h": text})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        f"src/sample.h:{text.count(chr(10))}: BARR 3.3.c: file does not end "
        "with the end-of-file comment and a blank line\n"
    )


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("#ifndef SAMPLE_H\n#define SAMPLE_H\n", "#pragma once\n"),
        ("#define SAMPLE_H\n", "#define SAMPLE_GUARD\n"),
        ("#endif /* SAMPLE_H */", "#endif"),
        ("#ifndef SAMPLE_H", "#ifndef sample_h"),
    ],
)
def test_header_guard(tmp_path: pathlib.Path, old: str, new: str) -> None:
    repo = make(tmp_path, {"src/sample.h": HEADER.replace(old, new)})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert "src/sample.h:1: BARR 4.2.b: header without a guard against " in (
        result.stdout
    )


# Module rules.


def test_source_without_header(tmp_path: pathlib.Path) -> None:
    repo = make(tmp_path, {"src/lonely.c": source()})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        "src/lonely.c:1: BARR 4.2.a: source file without a header of the "
        "same name\n"
    )


def test_program_modules(tmp_path: pathlib.Path) -> None:
    program = (
        source()
        .replace("uint32_t\nsample_sum(uint32_t limit)", "int\nmain(void)")
        .replace("total;\n}", "0;\n}")
        .replace("limit", "SAMPLE_ROUNDS")
    )
    repo = make(
        tmp_path,
        {
            "test/tool_main.c": program,
            "src/runner.c": program,
            "src/runner.h": HEADER,
            "src/idle_main.c": source(),
            "src/idle_main.h": HEADER,
        },
    )
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "src/idle_main.c:1: BARR 4.1.d: main() and the word main not both "
            "in the module name"
        ),
        (
            "src/idle_main.c:1: BARR 4.3.c: source file does not include its "
            "own header first: idle_main.h"
        ),
        (
            "src/runner.c:1: BARR 4.1.d: main() and the word main not both in "
            "the module name"
        ),
        (
            "src/runner.c:1: BARR 4.3.c: source file does not include its own "
            "header first: runner.h"
        ),
    ]


def test_own_header_first(tmp_path: pathlib.Path) -> None:
    text = source().replace(
        '#include "sample.h"\n\n#include <stdbool.h>\n',
        '#include <stdbool.h>\n\n#include "other.h"\n#include "sample.h"\n',
    )
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert result.stdout == (
        "src/sample.c:1: BARR 4.3.c: source file does not include its own "
        "header first: sample.h\n"
    )


def test_own_header_by_relative_path(tmp_path: pathlib.Path) -> None:
    text = source().replace(
        '#include "sample.h"', '#include "../src/sample.h"'
    )
    repo = make(tmp_path, {"src/sample.c": text})
    assert repo.tool("check_style.py").returncode == 0


def test_module_names(tmp_path: pathlib.Path) -> None:
    repo = make(
        tmp_path,
        {
            "src/Bad-Name.h": HEADER,
            "src/string.h": HEADER,
            "src/sample_aa.h": HEADER,
            "src/sample_ab.h": HEADER,
        },
    )
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "src/Bad-Name.h:1: BARR 4.1.a: module name is not lowercase "
            "letters, digits and underscores"
        ),
        (
            "src/sample_aa.h:1: BARR 4.1.b: module name not unique in its "
            "first 8 characters: sample_aa, sample_ab"
        ),
        (
            "src/sample_ab.h:1: BARR 4.1.b: module name not unique in its "
            "first 8 characters: sample_aa, sample_ab"
        ),
        (
            "src/string.h:1: BARR 4.1.c: header name of a C or C++ standard "
            "library header"
        ),
    ]


def test_public_header_includes(tmp_path: pathlib.Path) -> None:
    public = HEADER.replace(
        "#include <stdint.h>\n",
        '#include <stdint.h>\n#include "libxxh3/other.h"\n'
        '#include "private.h"\n#include "sibling.h"\n',
    )
    repo = make(
        tmp_path,
        {
            "inc/libxxh3/sample.h": public,
            "inc/libxxh3/other.h": HEADER,
            "inc/libxxh3/sibling.h": HEADER,
        },
    )
    result = repo.tool("check_style.py", "inc/libxxh3/sample.h")
    assert result.returncode == 1
    assert result.stdout == (
        f"inc/libxxh3/sample.h:{line_of(public, 'private.h')}: BARR 4.2.d: "
        "public header includes a private header: private.h\n"
    )


@pytest.mark.parametrize(
    "directive", ['#include"private.h"', '# include "private.h"']
)
def test_public_header_include_spellings(
    tmp_path: pathlib.Path, directive: str
) -> None:
    public = HEADER.replace(
        "#include <stdint.h>\n", f"#include <stdint.h>\n{directive}\n"
    )
    repo = make(tmp_path, {"inc/libxxh3/sample.h": public})
    result = repo.tool("check_style.py", "inc/libxxh3/sample.h")
    assert result.returncode == 1
    assert result.stdout == (
        f"inc/libxxh3/sample.h:{line_of(public, directive)}: BARR 4.2.d: "
        "public header includes a private header: private.h\n"
    )


# Header templates, which CMake configures into headers.

TEMPLATE = HEADER.replace(
    "#include <stdint.h>\n",
    "#include <stdint.h>\n\n/** Generated number. */\n"
    "#define SAMPLE_NUMBER (@SAMPLE_NUMBER@U)\n",
)


def test_header_template_is_checked_as_its_header(
    tmp_path: pathlib.Path,
) -> None:
    repo = make(tmp_path, {"inc/libxxh3/sample_ver.h.in": TEMPLATE})
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr == summary(3, 0)
    selected = repo.tool("check_style.py", "inc/libxxh3/sample_ver.h.in")
    assert (selected.returncode, selected.stderr) == (0, summary(1, 0))


def test_header_template_findings(tmp_path: pathlib.Path) -> None:
    unguarded = TEMPLATE.replace("#ifndef SAMPLE_H\n#define SAMPLE_H\n", "")
    repo = make(
        tmp_path,
        {
            "inc/libxxh3/Bad-Name.h.in": TEMPLATE,
            "inc/libxxh3/string.h.in": TEMPLATE,
            "inc/libxxh3/unguarded.h.in": unguarded,
        },
    )
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "inc/libxxh3/Bad-Name.h.in:1: BARR 4.1.a: module name is not "
            "lowercase letters, digits and underscores"
        ),
        (
            "inc/libxxh3/string.h.in:1: BARR 4.1.c: header name of a C or "
            "C++ standard library header"
        ),
        (
            "inc/libxxh3/unguarded.h.in:1: BARR 4.2.b: header without a "
            "guard against multiple inclusion"
        ),
    ]


def test_public_header_may_include_a_generated_header(
    tmp_path: pathlib.Path,
) -> None:
    public = HEADER.replace(
        "#include <stdint.h>\n",
        '#include <stdint.h>\n#include "libxxh3/sample_ver.h"\n'
        '#include "libxxh3/missing.h"\n',
    )
    repo = make(
        tmp_path,
        {
            "inc/libxxh3/sample.h": public,
            "inc/libxxh3/sample_ver.h.in": TEMPLATE,
        },
    )
    result = repo.tool("check_style.py", "inc/libxxh3/sample.h")
    assert result.returncode == 1
    assert result.stdout == (
        f"inc/libxxh3/sample.h:{line_of(public, 'missing.h')}: BARR 4.2.d: "
        "public header includes a private header: libxxh3/missing.h\n"
    )


def test_module_path() -> None:
    template = pathlib.Path("inc/libxxh3/xxh3_version.h.in")
    header = pathlib.Path("inc/libxxh3/xxh3.h")
    assert check_style.module_path(template) == template.with_suffix("")
    assert check_style.module_path(header) == header


@pytest.mark.parametrize(
    "path", ["test/sample_test.c", "bench/sample_bench.c", "src/xxh3_cpu.c"]
)
def test_short_and_long_exemptions(tmp_path: pathlib.Path, path: str) -> None:
    stem = pathlib.PurePosixPath(path).stem
    text = source("    long spare = 0;\n").replace(
        '#include "sample.h"', f'#include "{stem}.h"'
    )
    repo = make(
        tmp_path,
        {path: text, path.replace(".c", ".h"): HEADER},
    )
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")


# Selection of the files.


def test_only_known_files_under_source_directories(
    tmp_path: pathlib.Path,
) -> None:
    bad = "int x;\n"
    repo = make(
        tmp_path,
        {
            "tools/ignored.c": bad,
            "other/ignored.c": bad,
            "src/generated.c": bad,
            ".gitignore": "src/generated.c\n",
        },
    )
    repo.write("example/untracked.c", bad)
    result = repo.tool("check_style.py")
    assert result.returncode == 1
    assert all(
        finding.startswith("example/untracked.c:")
        for finding in lines(result.stdout)
    )
    assert result.stderr == summary(3, 4)


def test_selected_files(tmp_path: pathlib.Path) -> None:
    repo = make(tmp_path, {"src/lonely.c": source("    goto done;\n")})
    result = repo.tool("check_style.py", "src/sample.c")
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr == summary(1, 0)
    result = repo.tool("check_style.py", "src/lonely.c", "src/sample.h")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "src/lonely.c:1: BARR 4.2.a: source file without a header of the "
            "same name"
        ),
        (
            f"src/lonely.c:{line_of(source('    goto done;'), 'goto')}: "
            "BARR 1.7.c: goto keyword"
        ),
    ]
    assert result.stderr == summary(2, 2)


def test_selected_files_are_relative_to_the_working_directory(
    tmp_path: pathlib.Path,
) -> None:
    repo = make(tmp_path, {"src/lonely.c": source()})
    result = repo.tool("check_style.py", "lonely.c", cwd=repo.path / "src")
    assert result.returncode == 1
    assert result.stderr == summary(1, 1)
    # From src/, "src/lonely.c" names src/src/lonely.c, which does not exist.
    result = repo.tool("check_style.py", "src/lonely.c", cwd=repo.path / "src")
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("check_style: not a C file known to git")


def test_unknown_file_argument_is_an_error(tmp_path: pathlib.Path) -> None:
    repo = make(tmp_path, {"src/known.c": source()})
    result = repo.tool(
        "check_style.py", "src/known.c", "src/missing.c", "/etc/hostname"
    )
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == (
        "check_style: not a C file known to git under inc, src, test, bench, "
        "example, doc: src/missing.c, /etc/hostname\n"
    )


def test_fixtures_are_checked_only_when_named(tmp_path: pathlib.Path) -> None:
    fault = source("    goto done;\n")
    repo = make(
        tmp_path,
        {"src/sample.c": source(), "test/gates/fault.c": fault},
    )
    result = repo.tool("check_style.py")
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr == summary(2, 0)
    result = repo.tool("check_style.py", "test/gates/fault.c")
    assert result.returncode == 1
    goto = line_of(fault, "goto")
    assert lines(result.stdout) == [
        (
            "test/gates/fault.c:1: BARR 4.2.a: "
            "source file without a header of the same name"
        ),
        f"test/gates/fault.c:{goto}: BARR 1.7.c: goto keyword",
    ]
    assert result.stderr == summary(1, 2)


def test_findings_are_sorted_and_unique(tmp_path: pathlib.Path) -> None:
    text = source("    goto done;\n    goto done;\n", "#define F(x) (x)\n")
    repo = make(tmp_path, {"src/sample.c": text})
    result = repo.tool("check_style.py")
    found = lines(result.stdout)
    assert found == sorted(set(found))
    assert len(found) == 3


def test_help(repo: Repo) -> None:
    result = repo.tool("check_style.py", "--help")
    assert result.returncode == 0
    assert "--list-rules" in result.stdout


# Lexical helpers.


def test_split_comments_blanks_comments_and_literals() -> None:
    text = "a = \"x/*y\"; /* c1 */\nb = '/'; // c2\n"
    code, comments = check_style.split_comments(text)
    assert code == "a = \"    \";         \nb = ' ';      \n"
    assert comments == [(1, " c1 "), (2, " c2")]
    kept, _ = check_style.split_comments(text, keep_literals=True)
    assert kept == "a = \"x/*y\";         \nb = '/';      \n"


def test_split_comments_unterminated() -> None:
    code, comments = check_style.split_comments("x /* open")
    assert code == "x        "
    assert comments == [(1, " op")]


def test_tokenize_and_directives() -> None:
    text = '#define A \\\n    (1U)\nint x = A; /* c */\n#include "a.h"\n'
    code, _ = check_style.split_comments(text)
    original, _ = check_style.split_comments(text, keep_literals=True)
    tokens, directives = check_style.tokenize(code, original)
    assert [(t.kind, t.text, t.line, t.column) for t in tokens] == [
        ("id", "int", 3, 1),
        ("id", "x", 3, 5),
        ("op", "=", 3, 7),
        ("id", "A", 3, 9),
        ("op", ";", 3, 10),
    ]
    assert directives == [
        (1, "#define A \\ (1U)"),
        (4, '#include "a.h"'),
    ]


def test_token_constants() -> None:
    def token(kind: str, text: str) -> check_style.Token:
        return check_style.Token(kind, text, 1, 1)

    assert token("num", "1U").is_constant()
    assert token("str", '"x"').is_constant()
    assert token("id", "NULL").is_constant()
    assert token("id", "XXH3_LIMIT").is_constant()
    assert not token("id", "Mixed").is_constant()
    assert not token("op", "+").is_constant()
