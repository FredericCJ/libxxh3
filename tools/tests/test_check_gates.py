# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/check_gates.py.

The parsers, the expectations and the verdict are tested as functions.
The gates are run on a copy of the tools: the commit gate with the real
tools/check_commits.py, and the others with a fake tool that records how
it was called and replays the diagnostics of a real one.
"""

import json
import pathlib
import re

import pytest

import check_gates
from check_gates import Diagnostic, Run
from tests.support import Repo, lines, write_program

FAKE_TOOL = """\
#!/usr/bin/env python3
import json
import os
import pathlib
import sys

record = {"arguments": sys.argv[1:], "stdin": ""}
if os.environ.get("FAKE_TOOL_READS_STDIN"):
    record["stdin"] = sys.stdin.read()
pathlib.Path(os.environ["FAKE_TOOL_LOG"]).write_text(json.dumps(record))
sys.stdout.write(os.environ.get("FAKE_TOOL_OUTPUT", ""))
sys.exit(int(os.environ.get("FAKE_TOOL_STATUS", "0")))
"""
GOOD_MESSAGE = """\
test(tools): prove that each gate rejects a seeded fault

A body after a blank line.
"""
BAD_MESSAGE = "feature(gates): Add the fixtures.\n"
FIXTURE = """\
int main (void)
{
    unsigned int count = -1;
    return 0;
}
"""


def place(path: pathlib.Path, line: int, rule: str) -> Diagnostic:
    """A diagnostic about a resolved path."""
    return Diagnostic(path.resolve(), line, rule)


class FakeTool:
    """A fake gate tool: what it prints, how it exits, how it was called."""

    def __init__(
        self, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Write the fake tool and point its log into tmp_path."""
        self.path = write_program(tmp_path / "fake-tool" / "tool", FAKE_TOOL)
        self.log = tmp_path / "fake-tool.json"
        self.monkeypatch = monkeypatch
        monkeypatch.setenv("FAKE_TOOL_LOG", str(self.log))

    def replay(self, output: str, status: int) -> None:
        """Print output and exit with status on the next call."""
        self.monkeypatch.setenv("FAKE_TOOL_OUTPUT", output)
        self.monkeypatch.setenv("FAKE_TOOL_STATUS", str(status))

    def call(self) -> dict[str, list[str] | str]:
        """Return the arguments and standard input of the last call."""
        record: dict[str, list[str] | str] = json.loads(self.log.read_text())
        return record


@pytest.fixture
def fake(tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch) -> FakeTool:
    """A fake gate tool."""
    return FakeTool(tmp_path, monkeypatch)


def expect(repo: Repo, fixture: str, *entries: str) -> None:
    """Write the expectations of a fixture of the repository."""
    repo.write(f"{fixture}.expect", "".join(f"{e}\n" for e in entries))


# Rule identifiers.


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("conversion may change the sign [-Werror=sign-conversion]", None),
        ("changes signedness [-Werror,-Wsign-conversion]", None),
        ("expected ';' after expression", ["error"]),
        ("treated as an error [-Werror]", ["error"]),
    ],
)
def test_compiler_rules(text: str, rules: list[str] | None) -> None:
    assert check_gates.compiler_rules(text) == (rules or ["-Wsign-conversion"])


@pytest.mark.parametrize(
    ("text", "rules"),
    [
        ("message [misc-redundant-expression,-warnings-as-errors]", None),
        ("message [misc-redundant-expression]", None),
        ("message [cert-a,misc-redundant-expression]", ["cert-a", None]),
        ("message without a check", ["error"]),
    ],
)
def test_tidy_rules(text: str, rules: list[str | None] | None) -> None:
    wanted = [rule or "misc-redundant-expression" for rule in rules or [None]]
    assert check_gates.tidy_rules(text) == wanted


# Parsers.


def test_located_diagnostics_skip_notes_and_context(
    tmp_path: pathlib.Path,
) -> None:
    source = tmp_path / "a.c"
    output = (
        f"{source}:3:5: error: drops const [-Werror,-Wcast-qual]\n"
        "    3 |     p = (char *)q;\n"
        f"{source}:3:5: note: in this cast\n"
        f"{source}:9: warning: no column [-Wshadow]\n"
        "2 warnings generated.\n"
    )
    found = check_gates.parse_located(output, check_gates.compiler_rules)
    assert found == [
        place(source, 3, "-Wcast-qual"),
        place(source, 9, "-Wshadow"),
    ]


def test_cppcheck_findings_use_their_identifier(
    tmp_path: pathlib.Path,
) -> None:
    source = tmp_path / "a.c"
    output = (
        f"{source}:4:9: style: misra-c2012-15.5: misra violation\n"
        f"{source}:7:0: style: misra-c2012-2.5: misra violation\n"
    )
    assert check_gates.parse_misra(output) == [
        place(source, 4, "misra-c2012-15.5"),
        place(source, 7, "misra-c2012-2.5"),
    ]


def test_doxygen_warnings_and_errors(tmp_path: pathlib.Path) -> None:
    header = tmp_path / "a.h"
    output = (
        "error: Specified markdown mainpage is not an input file\n"
        f"{header}:12: error: argument 'p' of command @param is not found\n"
        f"{header}:20: warning: Member f(void) (function) is not documented.\n"
        "  parameter 'length'\n"
    )
    assert check_gates.parse_docs(output) == [
        place(header, 12, "doxygen"),
        place(header, 20, "doxygen"),
    ]


def test_style_findings_are_relative_to_the_root() -> None:
    output = (
        "test/gates/x.c:7: BARR 1.7.c: goto keyword\n"
        "check_style: 1 files, 1 findings\n"
    )
    assert check_gates.parse_style(output) == [
        place(check_gates.ROOT / "test/gates/x.c", 7, "BARR 1.7.c"),
    ]


def test_commit_problems_keep_their_stable_part(
    tmp_path: pathlib.Path,
) -> None:
    message = tmp_path / "message.txt"
    output = (
        "check_commits: unknown type 'feature'; use one of build, chore\n"
        "check_commits: header is not 'type(scope)!: subject': 'Fix: x.'\n"
        "check_commits: malformed breaking-change footer: 'Breaking: x'\n"
        "check_commits: subject ends with a period\n"
        "See CONTRIBUTING.md for the commit message format.\n"
    )
    assert check_gates.parse_commit(output, message) == [
        Diagnostic(message, 0, "unknown type 'feature'"),
        Diagnostic(message, 0, "header is not 'type(scope)!: subject'"),
        Diagnostic(message, 0, "malformed breaking-change footer"),
        Diagnostic(message, 0, "subject ends with a period"),
    ]


# Expectations.


def test_no_expectation_file_means_a_clean_fixture(
    tmp_path: pathlib.Path,
) -> None:
    fixture = tmp_path / "clean.c"
    fixture.write_text(FIXTURE)
    assert check_gates.expectations(fixture) is None


def test_expectations_locate_lines(tmp_path: pathlib.Path) -> None:
    fixture = tmp_path / "fault.c"
    fixture.write_text(FIXTURE)
    (tmp_path / "fault.c.expect").write_text(
        "# A comment, then a blank line.\n"
        "\n"
        "-Wsign-conversion @ count = -1\n"
        "BARR 4.2.a\n"
        "doxygen @ int main (void)\n"
    )
    assert check_gates.expectations(fixture) == {
        Diagnostic(fixture, 3, "-Wsign-conversion"),
        Diagnostic(fixture, 0, "BARR 4.2.a"),
        Diagnostic(fixture, 1, "doxygen"),
    }


def test_expectation_text_may_contain_the_separator_character(
    tmp_path: pathlib.Path,
) -> None:
    fixture = tmp_path / "fault.h"
    fixture.write_text(" * @param[out] p_status State.\n")
    (tmp_path / "fault.h.expect").write_text(
        "doxygen @ @param[out] p_status\n"
    )
    assert check_gates.expectations(fixture) == {
        Diagnostic(fixture, 1, "doxygen"),
    }


@pytest.mark.parametrize(
    ("entry", "message"),
    [
        ("-Wshadow @ {", "'{' is on 2 lines of the fixture, not 1"),
        ("-Wshadow @ absent", "'absent' is on 0 lines of the fixture, not 1"),
        ("-Wshadow @ ", "expected ID @ TEXT"),
        ("-Wshadow @     ", "expected ID @ TEXT"),
        (" @ return 0;", "expected ID @ TEXT"),
    ],
)
def test_malformed_or_ambiguous_expectations(
    tmp_path: pathlib.Path, entry: str, message: str
) -> None:
    fixture = tmp_path / "fault.c"
    fixture.write_text(FIXTURE + "{\n")
    (tmp_path / "fault.c.expect").write_text(f"{entry}\n")
    with pytest.raises(SystemExit, match=re.escape(message)):
        check_gates.expectations(fixture)


# Verdict.


def test_verdicts(tmp_path: pathlib.Path) -> None:
    fixture = tmp_path / "fault.c"
    one = Diagnostic(fixture, 3, "-Wshadow")
    two = Diagnostic(fixture, 0, "BARR 4.2.a")
    rejected = Run(failed=True, output="")
    accepted = Run(failed=False, output="")
    assert check_gates.judge(None, accepted, set()) == []
    assert check_gates.judge({one}, rejected, {one}) == []
    assert check_gates.judge(None, rejected, set()) == [
        "the tool rejected the clean fixture"
    ]
    assert check_gates.judge({one}, accepted, {one}) == [
        "the tool accepted the seeded faults"
    ]
    assert check_gates.judge({one, two}, rejected, {one}) == [
        f"missing: {fixture}: BARR 4.2.a"
    ]
    assert check_gates.judge({two}, rejected, {one, two}) == [
        f"unexpected: {fixture}:3: -Wshadow"
    ]
    assert check_gates.judge(None, accepted, {one}) == [
        f"unexpected: {fixture}:3: -Wshadow"
    ]


# The commit gate, run with the real commit message checker.


def test_commit_gate_accepts_a_good_message(repo: Repo) -> None:
    repo.write("test/gates/good.txt", GOOD_MESSAGE)
    result = repo.tool("check_gates.py", "commit", "test/gates/good.txt")
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == (
        "check_gates: commit: test/gates/good.txt: accepted, no diagnostic\n"
    )


def test_commit_gate_rejects_the_expected_problems(repo: Repo) -> None:
    repo.write("test/gates/bad.txt", BAD_MESSAGE)
    expect(
        repo,
        "test/gates/bad.txt",
        "unknown type 'feature'",
        "unknown scope 'gates'",
        "subject ends with a period",
    )
    result = repo.tool("check_gates.py", "commit", "test/gates/bad.txt")
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == (
        "check_gates: commit: test/gates/bad.txt: rejected, with the 3 "
        "expected diagnostics\n"
    )


def test_commit_gate_reports_missing_and_unexpected_problems(
    repo: Repo,
) -> None:
    repo.write("test/gates/bad.txt", BAD_MESSAGE)
    expect(
        repo,
        "test/gates/bad.txt",
        "unknown type 'feature'",
        "subject ends with a period",
        "the header must be followed by a blank line",
    )
    result = repo.tool("check_gates.py", "commit", "test/gates/bad.txt")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "check_gates: commit: test/gates/bad.txt: missing: "
            "test/gates/bad.txt: the header must be followed by a blank line"
        ),
        (
            "check_gates: commit: test/gates/bad.txt: unexpected: "
            "test/gates/bad.txt: unknown scope 'gates'"
        ),
    ]
    assert "check_commits: unknown scope 'gates'" in result.stderr


def test_commit_gate_fails_when_a_fault_is_accepted(repo: Repo) -> None:
    repo.write("test/gates/good.txt", GOOD_MESSAGE)
    expect(repo, "test/gates/good.txt", "subject ends with a period")
    result = repo.tool("check_gates.py", "commit", "test/gates/good.txt")
    assert result.returncode == 1
    assert lines(result.stdout) == [
        (
            "check_gates: commit: test/gates/good.txt: the tool accepted the "
            "seeded faults"
        ),
        (
            "check_gates: commit: test/gates/good.txt: missing: "
            "test/gates/good.txt: subject ends with a period"
        ),
    ]


# The other gates, run with a fake tool.


def test_format_gate_runs_clang_format_as_the_style_job(
    repo: Repo, fake: FakeTool
) -> None:
    fixture = repo.write("test/gates/fault.c", FIXTURE)
    expect(repo, "test/gates/fault.c", "clang-format @ count = -1")
    fake.replay(
        f"{fixture}:3:5: error: code should be clang-formatted "
        "[-Wclang-format-violations]\n",
        1,
    )
    result = repo.tool(
        "check_gates.py",
        "format",
        "test/gates/fault.c",
        "--tool",
        str(fake.path),
    )
    assert (result.returncode, result.stderr) == (0, "")
    assert fake.call()["arguments"] == ["--dry-run", "-Werror", str(fixture)]


def test_warnings_gate_compiles_with_the_library_options(
    repo: Repo, fake: FakeTool, tmp_path: pathlib.Path
) -> None:
    fixture = repo.write("test/gates/fault.c", FIXTURE)
    expect(repo, "test/gates/fault.c", "-Wsign-conversion @ count = -1")
    build = tmp_path / "build"
    build.mkdir()
    model = repo.path / "src" / "xxh3_core.c"
    (build / "compile_commands.json").write_text(
        json.dumps(
            [
                {
                    "directory": str(build),
                    "file": str(model),
                    "arguments": [
                        str(fake.path),
                        "-Wsign-conversion",
                        "-Werror",
                        "-o",
                        "src/xxh3_core.c.o",
                        "-c",
                        str(model),
                    ],
                }
            ]
        )
    )
    fake.replay(
        f"{fixture}:3:24: error: implicit conversion changes signedness "
        "[-Werror,-Wsign-conversion]\n"
        f"{fixture}:3:24: note: insert an explicit cast\n",
        1,
    )
    result = repo.tool(
        "check_gates.py",
        "warnings",
        "test/gates/fault.c",
        "--build-dir",
        str(build),
    )
    assert (result.returncode, result.stderr) == (0, "")
    arguments = fake.call()["arguments"]
    assert arguments[:3] == ["-Wsign-conversion", "-Werror", "-o"]
    assert arguments[3].endswith("/fixture.o")
    assert arguments[4:] == ["-c", str(fixture)]


def test_docs_gate_reads_the_build_doxyfile(
    repo: Repo,
    fake: FakeTool,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fixture = repo.write("test/gates/fault.h", "/** @file */\nint f(int x);\n")
    expect(repo, "test/gates/fault.h", "doxygen @ int f(int x);")
    build = tmp_path / "build"
    build.mkdir()
    (build / "Doxyfile").write_text("PROJECT_NAME = libxxh3\n")
    monkeypatch.setenv("FAKE_TOOL_READS_STDIN", "1")
    fake.replay(f"{fixture}:2: error: parameter 'x' is not documented\n", 1)
    result = repo.tool(
        "check_gates.py",
        "docs",
        "test/gates/fault.h",
        "--build-dir",
        str(build),
        "--tool",
        str(fake.path),
    )
    assert (result.returncode, result.stderr) == (0, "")
    call = fake.call()
    assert call["arguments"] == ["-"]
    settings = str(call["stdin"]).splitlines()
    assert settings[0] == "PROJECT_NAME = libxxh3"
    assert settings[1] == (
        f"INPUT = {repo.path / 'inc'} {build / 'inc'} {fixture}"
    )
    assert settings[2:4] == ["EXCLUDE =", "USE_MDFILE_AS_MAINPAGE ="]


# Usage errors.


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (["lint", "test/gates/fault.c"], "invalid choice: 'lint'"),
        (["style", "test/gates/missing.c"], "missing.c is not a file"),
        (["tidy", "test/gates/fault.c"], "the tidy gate needs --build-dir"),
    ],
)
def test_usage_errors(repo: Repo, arguments: list[str], message: str) -> None:
    repo.write("test/gates/fault.c", FIXTURE)
    result = repo.tool("check_gates.py", *arguments)
    assert (result.returncode, result.stdout) == (2, "")
    assert message in result.stderr
