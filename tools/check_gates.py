#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Show that a quality gate rejects seeded faults and accepts clean code.

Usage: tools/check_gates.py GATE FIXTURE [--build-dir DIR] [--tool PATH]
                            [--companion FILE]...

GATE is the check that the CI runs on the sources, run here the same way:

  format    clang-format --dry-run -Werror, as the style job runs it
  style     tools/check_style.py, the BARR-C:2018 checker
  warnings  the compiler, with the options and warnings of the library
  tidy      clang-tidy, with .clang-tidy and the options of the library
  misra     cppcheck with the MISRA C addon, through tools/run_cppcheck.py:
            the fixture is checked as one more source of the library, with
            the companions, other translation units that use it
  docs      Doxygen, with the Doxyfile of the build (warnings are errors)
  commit    tools/check_commits.py, as the commit-msg hook runs it

DIR is a configured build tree, needed by the gates that take settings
from it: its compile_commands.json gives the options of the library
(warnings, tidy, misra), and its Doxyfile the documentation settings
(docs). PATH is the tool that CMake found; the compiler comes from the
compilation database.

The diagnostics that the gate must report are listed next to the fixture,
in FIXTURE.expect, one per line. "ID @ TEXT" names a diagnostic about a
line: TEXT occurs on exactly one line of the fixture, the line that the
diagnostic concerns. "ID" alone names a diagnostic about the whole file;
a commit message problem is one, identified by its text up to the first
"; " or ": '". Without that file, the fixture is clean code that the gate
must accept.

The gate test passes when the tool fails on a fixture with expectations
and reports exactly those diagnostics, or succeeds on a clean fixture
without any diagnostic. Its exit status is 0 then, 1 otherwise, and 2 for
a usage error. The tests are registered by test/gates/CMakeLists.txt.
"""

import argparse
import contextlib
import dataclasses
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable

import run_cppcheck

ROOT = pathlib.Path(__file__).resolve().parent.parent
DESCRIPTION = (__doc__ or "").partition("\n")[0]
# The library source whose compile options a fixture borrows.
MODEL_SOURCE = ROOT / "src" / "xxh3_core.c"
EXPECT_SUFFIX = ".expect"
# Separates the rule and the line text in an expectation.
LOCATOR = " @ "
# The gates that read settings from the build tree.
BUILD_GATES = ("warnings", "tidy", "misra", "docs")
FAILURE = 1
USAGE_ERROR = 2

# One compiler or analyzer diagnostic: FILE:LINE:COLUMN: KIND: TEXT.
LOCATED = re.compile(
    r"^(?P<file>[^:\s][^:]*):(?P<line>\d+):(?:\d+:)? "
    r"(?P<kind>error|warning|style|portability|performance|information)"
    r": (?P<text>.*)$"
)
BRACKETED = re.compile(r"\[(?P<names>[^\]]+)\]$")
DOXYGEN_WARNING = re.compile(
    r"^(?P<file>[^:]+):(?P<line>\d+): (?:warning|error): "
)
STYLE_FINDING = re.compile(
    r"^(?P<file>[^:]+):(?P<line>\d+): (?P<id>BARR \S+):"
)
COMMIT_PROBLEM = re.compile(r"^check_commits: (?P<id>.*?)(?:; |: '|$)")


@dataclasses.dataclass(frozen=True, order=True)
class Diagnostic:
    """A diagnostic: the file, the line and the identifier of the rule."""

    file: pathlib.Path
    line: int
    rule: str

    def describe(self) -> str:
        """Return the diagnostic as FILE:LINE: ID, relative to the root.

        Line 0 stands for the whole file, which is then named alone.
        """
        try:
            name = self.file.relative_to(ROOT).as_posix()
        except ValueError:
            name = str(self.file)
        place = f"{name}:{self.line}" if self.line else name
        return f"{place}: {self.rule}"


@dataclasses.dataclass
class Run:
    """The outcome of a gate: whether its tool failed, and what it said."""

    failed: bool
    output: str


class Options(argparse.Namespace):
    """Command-line options."""

    gate: str
    fixture: pathlib.Path
    build_dir: pathlib.Path | None
    tool: str | None
    companion: list[pathlib.Path]


def located(path: str, line: str) -> Diagnostic:
    """Return a diagnostic placeholder for a file and a line number."""
    return Diagnostic(pathlib.Path(path).resolve(), int(line), "")


def compiler_rules(text: str) -> list[str]:
    """Return the warning options named at the end of a compiler message.

    GCC writes [-Werror=conversion] and Clang [-Werror,-Wconversion]; an
    error without an option is reported as "error".
    """
    bracket = BRACKETED.search(text)
    if bracket is None:
        return ["error"]
    names = bracket.group("names").replace("-Werror=", "-W").split(",")
    rules = [name for name in names if name.startswith("-W")]
    return [name for name in rules if name != "-Werror"] or ["error"]


def tidy_rules(text: str) -> list[str]:
    """Return the clang-tidy checks named at the end of a message."""
    bracket = BRACKETED.search(text)
    if bracket is None:
        return ["error"]
    names = bracket.group("names").split(",")
    return [name for name in names if name != "-warnings-as-errors"]


def parse_located(
    output: str, rules: Callable[[str], list[str]]
) -> list[Diagnostic]:
    """Parse FILE:LINE:COLUMN: KIND: TEXT diagnostics; skip notes."""
    found = []
    for line in output.splitlines():
        match = LOCATED.match(line)
        if match is None:
            continue
        place = located(match.group("file"), match.group("line"))
        found += [
            dataclasses.replace(place, rule=rule)
            for rule in rules(match.group("text"))
        ]
    return found


def parse_format(output: str) -> list[Diagnostic]:
    """Parse clang-format --dry-run: one diagnostic per changed line."""
    return parse_located(output, lambda _: ["clang-format"])


def parse_style(output: str) -> list[Diagnostic]:
    """Parse the findings of tools/check_style.py."""
    found = []
    for line in output.splitlines():
        match = STYLE_FINDING.match(line)
        if match is not None:
            place = located(
                str(ROOT / match.group("file")), match.group("line")
            )
            found.append(dataclasses.replace(place, rule=match.group("id")))
    return found


def parse_misra(output: str) -> list[Diagnostic]:
    """Parse cppcheck's report in the template of tools/run_cppcheck.py."""
    return parse_located(output, lambda text: [text.split(":", 1)[0]])


def parse_commit(output: str, fixture: pathlib.Path) -> list[Diagnostic]:
    """Parse the problems of tools/check_commits.py: whole-file diagnostics.

    A problem is identified by its text up to the first "; " or ": '",
    which leaves out the lists and quotations that follow.
    """
    found = []
    for line in output.splitlines():
        match = COMMIT_PROBLEM.match(line)
        if match is not None:
            found.append(Diagnostic(fixture, 0, match.group("id")))
    return found


def parse_docs(output: str) -> list[Diagnostic]:
    """Parse Doxygen's warnings: FILE:LINE: KIND: TEXT.

    Under WARN_AS_ERROR = FAIL_ON_WARNINGS, Doxygen writes its warnings
    as errors.
    """
    found = []
    for line in output.splitlines():
        match = DOXYGEN_WARNING.match(line)
        if match is not None:
            place = located(match.group("file"), match.group("line"))
            found.append(dataclasses.replace(place, rule="doxygen"))
    return found


def run(
    command: list[str],
    stdin: str | None = None,
    cwd: pathlib.Path = ROOT,
) -> Run:
    """Run a tool, by default from the root; return its outcome and output."""
    result = subprocess.run(
        command,
        cwd=cwd,
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )
    return Run(result.returncode != 0, result.stdout + result.stderr)


def library_entries(build_dir: pathlib.Path) -> list[run_cppcheck.Entry]:
    """Return the compile commands of the library sources, one per file."""
    database = build_dir / "compile_commands.json"
    if not database.is_file():
        sys.exit(f"check_gates: {database} not found")
    entries = run_cppcheck.select_entries(
        json.loads(database.read_text(encoding="utf-8"))
    )
    return [
        entry
        for entry in entries
        if run_cppcheck.area_of(entry["file"]) in run_cppcheck.LIBRARY_DIRS
    ]


def model_entry(build_dir: pathlib.Path) -> run_cppcheck.Entry:
    """Return the library's compile command for the model source."""
    for entry in library_entries(build_dir):
        if pathlib.Path(entry["file"]).resolve() == MODEL_SOURCE:
            return entry
    sys.exit(f"check_gates: {MODEL_SOURCE} is not in {build_dir}")


def fixture_entry(
    build_dir: pathlib.Path, fixture: pathlib.Path, work: pathlib.Path
) -> run_cppcheck.Entry:
    """Return a compile command for the fixture, with the library options.

    The model source is replaced by the fixture, and the object file goes
    to the work directory.
    """
    model = model_entry(build_dir)
    arguments = run_cppcheck.arguments_of(model)
    replaced = []
    for index, argument in enumerate(arguments):
        if index > 0 and arguments[index - 1] == "-o":
            replaced.append(str(work / "fixture.o"))
        elif pathlib.Path(model["directory"], argument).resolve() == (
            MODEL_SOURCE
        ):
            replaced.append(str(fixture))
        else:
            replaced.append(argument)
    return {
        "directory": model["directory"],
        "file": str(fixture),
        "arguments": replaced,
    }


def gate_format(options: Options, _: pathlib.Path) -> Run:
    """Run clang-format as the style job runs it."""
    tool = options.tool or "clang-format"
    return run([tool, "--dry-run", "-Werror", str(options.fixture)])


def gate_style(options: Options, _: pathlib.Path) -> Run:
    """Run the BARR-C:2018 checker on the fixture."""
    checker = ROOT / "tools" / "check_style.py"
    return run([sys.executable, str(checker), str(options.fixture)])


def build_dir(options: Options) -> pathlib.Path:
    """Return the build tree; parse_arguments() made sure there is one."""
    if options.build_dir is None:
        raise AssertionError(options.gate)
    return options.build_dir


def gate_warnings(options: Options, work: pathlib.Path) -> Run:
    """Compile the fixture with the options of the library."""
    entry = fixture_entry(build_dir(options), options.fixture, work)
    return run(
        run_cppcheck.arguments_of(entry), cwd=pathlib.Path(entry["directory"])
    )


def gate_tidy(options: Options, work: pathlib.Path) -> Run:
    """Run clang-tidy with the options of the library."""
    entry = fixture_entry(build_dir(options), options.fixture, work)
    (work / "compile_commands.json").write_text(
        json.dumps([entry]), encoding="utf-8"
    )
    tool = options.tool or "clang-tidy"
    return run([tool, "-p", str(work), "--quiet", str(options.fixture)])


def gate_misra(options: Options, work: pathlib.Path) -> Run:
    """Check the fixture as tools/run_cppcheck.py checks the library."""
    if options.tool is not None:
        tool_dir = str(pathlib.Path(options.tool).resolve().parent)
        os.environ["PATH"] = os.pathsep.join([tool_dir, os.environ["PATH"]])
    sources = [options.fixture, *options.companion]
    entries = [
        fixture_entry(build_dir(options), source, work) for source in sources
    ]
    library = library_entries(build_dir(options))
    group = run_cppcheck.library_group(library + entries, work)
    report = io.StringIO()
    with (
        contextlib.redirect_stderr(report),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        findings = run_cppcheck.run_cppcheck(group, work, 1, None)
    return Run(findings > 0, report.getvalue())


def gate_docs(options: Options, work: pathlib.Path) -> Run:
    """Run Doxygen on the fixture, with the settings of the build.

    The public headers, the generated version header among them, are read
    too, so that the fixture can link to the API, but the rest of the input
    and the main page are left out.
    """
    build = build_dir(options)
    doxyfile = build / "Doxyfile"
    if not doxyfile.is_file():
        sys.exit(f"check_gates: {doxyfile} not found (configure the docs)")
    settings = doxyfile.read_text(encoding="utf-8") + "\n".join(
        [
            f"INPUT = {ROOT / 'inc'} {build / 'inc'} {options.fixture}",
            "EXCLUDE =",
            "USE_MDFILE_AS_MAINPAGE =",
            f"OUTPUT_DIRECTORY = {work}",
            "WARN_LOGFILE =",
            "",
        ]
    )
    tool = options.tool or "doxygen"
    return run([tool, "-"], stdin=settings)


def gate_commit(options: Options, _: pathlib.Path) -> Run:
    """Check the fixture as a commit message, as the commit-msg hook does."""
    checker = ROOT / "tools" / "check_commits.py"
    return run(
        [sys.executable, str(checker), "--message-file", str(options.fixture)]
    )


PARSERS: dict[str, Callable[[str, pathlib.Path], list[Diagnostic]]] = {
    "format": lambda output, _: parse_format(output),
    "style": lambda output, _: parse_style(output),
    "warnings": lambda output, _: parse_located(output, compiler_rules),
    "tidy": lambda output, _: parse_located(output, tidy_rules),
    "misra": lambda output, _: parse_misra(output),
    "docs": lambda output, _: parse_docs(output),
    "commit": parse_commit,
}
RUNNERS: dict[str, Callable[[Options, pathlib.Path], Run]] = {
    "format": gate_format,
    "style": gate_style,
    "warnings": gate_warnings,
    "tidy": gate_tidy,
    "misra": gate_misra,
    "docs": gate_docs,
    "commit": gate_commit,
}


def expectations(fixture: pathlib.Path) -> set[Diagnostic] | None:
    """Read the diagnostics listed in FIXTURE.expect, if it exists.

    Exit with an error when a line is malformed or its text does not
    occur on exactly one line of the fixture. Lines that start with "#"
    are comments.
    """
    listing = fixture.with_name(fixture.name + EXPECT_SUFFIX)
    if not listing.is_file():
        return None
    lines = fixture.read_text(encoding="utf-8").split("\n")
    expected = set()
    for number, entry in enumerate(listing.read_text("utf-8").splitlines()):
        if not entry.strip() or entry.startswith("#"):
            continue
        rule, separator, text = (
            part.strip() for part in entry.partition(LOCATOR)
        )
        if not separator:
            expected.add(Diagnostic(fixture, 0, rule))
            continue
        if not rule or not text:
            sys.exit(
                f"check_gates: {listing}:{number + 1}: expected ID @ TEXT"
            )
        found = [index for index, line in enumerate(lines) if text in line]
        if len(found) != 1:
            sys.exit(
                f"check_gates: {listing}:{number + 1}: '{text}' is on "
                f"{len(found)} lines of the fixture, not 1"
            )
        expected.add(Diagnostic(fixture, found[0] + 1, rule))
    return expected


def judge(
    expected: set[Diagnostic] | None, outcome: Run, reported: set[Diagnostic]
) -> list[str]:
    """Return the problems of a gate run; an empty list is a pass."""
    problems = []
    wanted = expected or set()
    if expected and not outcome.failed:
        problems.append("the tool accepted the seeded faults")
    if expected is None and outcome.failed:
        problems.append("the tool rejected the clean fixture")
    problems += [
        f"missing: {item.describe()}" for item in sorted(wanted - reported)
    ]
    problems += [
        f"unexpected: {item.describe()}" for item in sorted(reported - wanted)
    ]
    return problems


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("gate", choices=sorted(RUNNERS))
    parser.add_argument("fixture", type=pathlib.Path)
    parser.add_argument("--build-dir", type=pathlib.Path)
    parser.add_argument("--tool")
    parser.add_argument(
        "--companion",
        type=pathlib.Path,
        action="append",
        default=[],
        help="another translation unit that uses the fixture (misra)",
    )
    options = parser.parse_args(namespace=Options())
    if not options.fixture.is_file():
        parser.error(f"{options.fixture} is not a file")
    if options.gate in BUILD_GATES and options.build_dir is None:
        parser.error(f"the {options.gate} gate needs --build-dir")
    options.fixture = options.fixture.resolve()
    options.companion = [path.resolve() for path in options.companion]
    return options


def main() -> int:
    """Run one gate on one fixture; return the exit status."""
    options = parse_arguments()
    expected = expectations(options.fixture)
    with tempfile.TemporaryDirectory(prefix="gate-") as directory:
        outcome = RUNNERS[options.gate](options, pathlib.Path(directory))
    reported = set(PARSERS[options.gate](outcome.output, options.fixture))
    problems = judge(expected, outcome, reported)
    name = options.fixture.relative_to(ROOT).as_posix()
    if problems:
        print(outcome.output, end="", file=sys.stderr)
        for problem in problems:
            print(f"check_gates: {options.gate}: {name}: {problem}")
        return FAILURE
    if expected:
        print(
            f"check_gates: {options.gate}: {name}: rejected, with the "
            f"{len(expected)} expected diagnostics"
        )
    else:
        print(f"check_gates: {options.gate}: {name}: accepted, no diagnostic")
    return 0


if __name__ == "__main__":
    sys.exit(main())
