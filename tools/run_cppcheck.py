#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Run cppcheck, with its MISRA C addon, on the sources of a CMake build.

Usage: tools/run_cppcheck.py BUILD_DIR [--sarif FILE] [--jobs N]

BUILD_DIR must have been configured with CMAKE_EXPORT_COMPILE_COMMANDS=ON.
The library sources (src/) are checked with the MISRA C addon; the host
programs (test/, bench/, example/) with the other checks only, as
deviation DEV-07 exempts them from the library rules.

Each source is checked once, with the options of the shipped library (the
build compiles some sources several times for test variants). cppcheck
does not read the system headers, so the compiler's predefined macros,
CHAR_BIT and BITINT_MAXWIDTH are given to it: those of the baseline
instruction set in a generated header, and those that a kernel's
instruction-set options add as definitions of that kernel's entry.

Suppressions live in tools/analysis/cppcheck_suppressions.txt and, for
single statements, in comments next to the code; each one names its
reason. The exit status is 1 when cppcheck reports anything.
"""

import argparse
import dataclasses
import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile
from typing import TypedDict

ROOT = pathlib.Path(__file__).resolve().parent.parent
SUPPRESSIONS = ROOT / "tools" / "analysis" / "cppcheck_suppressions.txt"
LIBRARY_DIRS = ("src",)
PROGRAM_DIRS = ("test", "bench", "example")
TEMPLATE = "{file}:{line}:{column}: {severity}: {id}: {message}"
# The fields of a "#define NAME VALUE" line of the compiler's output.
DEFINE_NAME = 1
DEFINE_VALUE = 2
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Command(TypedDict, total=False):
    """How a compilation database entry gives the compiler arguments."""

    arguments: list[str]
    command: str


class Entry(Command):
    """An entry of compile_commands.json."""

    directory: str
    file: str


# The predefined macros of each compiler and machine options.
MacroCache = dict[tuple[str, ...], dict[str, str]]


@dataclasses.dataclass(frozen=True)
class Group:
    """Sources that cppcheck checks together, with their extra options."""

    name: str
    entries: list[Entry]
    extra: list[str]


class Options(argparse.Namespace):
    """The parsed command line."""

    build_dir: pathlib.Path
    sarif: pathlib.Path | None
    jobs: int


def arguments_of(entry: Command) -> list[str]:
    """Return the compiler arguments of a compile_commands.json entry."""
    if "arguments" in entry:
        return list(entry["arguments"])
    return shlex.split(entry["command"])


def area_of(path: str) -> str | None:
    """Return the top-level source directory of a file, or None."""
    try:
        relative = pathlib.Path(path).resolve().relative_to(ROOT)
    except ValueError:
        return None
    return relative.parts[0] if relative.parts else None


def select_entries(database: list[Entry]) -> list[Entry]:
    """Keep one entry per source: the one without test-only definitions."""
    chosen: dict[str, tuple[Entry, bool]] = {}
    for entry in database:
        path = str(pathlib.Path(entry["directory"], entry["file"]).resolve())
        forced = any(
            "XXH3_TEST_FORCE_BACKEND" in argument
            for argument in arguments_of(entry)
        )
        if path not in chosen or (chosen[path][1] and not forced):
            selected = entry.copy()
            selected["file"] = path
            chosen[path] = (selected, forced)
    return [entry for entry, _ in chosen.values()]


def machine_options(arguments: list[str]) -> tuple[str, ...]:
    """Return the options that select the target and its instructions."""
    return tuple(
        argument
        for argument in arguments[1:]
        if argument.startswith(("--target=", "-m"))
    )


def parse_macros(output: str) -> dict[str, str]:
    """Return the object-like macros of the compiler's -dM output."""
    macros = {}
    for line in output.splitlines():
        parts = line.split(" ", DEFINE_VALUE)
        if (
            len(parts) > DEFINE_NAME
            and parts[0] == "#define"
            and "(" not in parts[DEFINE_NAME]
        ):
            macros[parts[DEFINE_NAME]] = (
                parts[DEFINE_VALUE] if len(parts) > DEFINE_VALUE else ""
            )
    return macros


def compiler_macros(arguments: list[str], cache: MacroCache) -> dict[str, str]:
    """Return the object-like macros that the compiler predefines."""
    key = (arguments[0], *machine_options(arguments))
    if key not in cache:
        command = [*key, "-std=c23", "-dM", "-E", "-x", "c", os.devnull]
        result = subprocess.run(
            command, check=True, capture_output=True, text=True
        )
        cache[key] = parse_macros(result.stdout)
    return cache[key]


def add_target_macros(
    entries: list[Entry], output: pathlib.Path
) -> list[Entry]:
    """Write the baseline macros; add each entry's extra ones as -D."""
    cache: MacroCache = {}
    core = [
        entry
        for entry in entries
        if pathlib.Path(entry["file"]).parent.name == "src"
    ]
    baseline = compiler_macros(arguments_of((core or entries)[0]), cache)
    lines = [f"#define {name} {value}\n" for name, value in baseline.items()]
    lines.append("#define CHAR_BIT __CHAR_BIT__\n")
    if "__BITINT_MAXWIDTH__" in baseline:
        lines.append("#define BITINT_MAXWIDTH __BITINT_MAXWIDTH__\n")
    output.write_text("".join(lines), encoding="utf-8")

    adjusted = []
    for entry in entries:
        arguments = arguments_of(entry)
        macros = compiler_macros(arguments, cache)
        extra = [
            f"-D{name}={value}"
            for name, value in macros.items()
            if baseline.get(name) != value
        ]
        updated = entry.copy()
        updated.pop("command", None)
        updated["arguments"] = [*arguments, *extra]
        adjusted.append(updated)
    return adjusted


def cppcheck_command(
    group: Group, work: pathlib.Path, jobs: int, sarif: pathlib.Path | None
) -> list[str]:
    """Return the cppcheck command line that checks a group."""
    database = work / f"{group.name}.json"
    cache = work / f"{group.name}-cache"
    command = [
        "cppcheck",
        f"--project={database}",
        f"--include={work / 'predefined.h'}",
        "--std=c23",
        # The C++ consumer programs, at the oldest standard they support.
        "--std=c++17",
        "--enable=warning,style,performance,portability",
        "--inconclusive",
        "--check-level=exhaustive",
        "--inline-suppr",
        f"--suppressions-list={SUPPRESSIONS}",
        f"--suppress=*:{work / 'predefined.h'}",
        f"--cppcheck-build-dir={cache}",
        f"-j{jobs}",
        "--quiet",
        *group.extra,
    ]
    if sarif is not None:
        command += ["--output-format=sarif", f"--output-file={sarif}"]
    else:
        command.append(f"--template={TEMPLATE}")
    return command


def count_findings(
    result: subprocess.CompletedProcess[str], sarif: pathlib.Path | None
) -> int:
    """Count the findings of a cppcheck run; echo a text report.

    A run that fails, or that writes no SARIF report, counts at least one
    finding, and everything it printed is echoed.
    """
    failed = result.returncode != 0
    echoed = ""
    if sarif is None:
        findings = len([line for line in result.stderr.splitlines() if line])
        echoed = result.stderr
        sys.stderr.write(echoed)
    elif sarif.is_file():
        report = json.loads(sarif.read_text(encoding="utf-8"))
        findings = sum(
            len(run.get("results", [])) for run in report.get("runs", [])
        )
    else:
        findings = 0
        failed = True
    if failed:
        sys.stderr.write(result.stdout)
        if not echoed:
            sys.stderr.write(result.stderr)
        findings = max(findings, 1)
    return findings


def run_cppcheck(
    group: Group, work: pathlib.Path, jobs: int, sarif: pathlib.Path | None
) -> int:
    """Check the entries of a group; return the number of findings."""
    database = work / f"{group.name}.json"
    database.write_text(json.dumps(group.entries, indent=1), encoding="utf-8")
    (work / f"{group.name}-cache").mkdir(exist_ok=True)
    result = subprocess.run(
        cppcheck_command(group, work, jobs, sarif),
        check=False,
        capture_output=True,
        text=True,
    )
    findings = count_findings(result, sarif)
    print(f"{group.name}: {len(group.entries)} files, {findings} findings")
    return findings


def library_group(entries: list[Entry], work: pathlib.Path) -> Group:
    """Return the group of library sources, checked with the MISRA C addon.

    The gate tests (tools/check_gates.py) check their fixtures through this
    group, so that they see the options of the lint job.
    """
    return Group(
        "library",
        add_target_macros(entries, work / "predefined.h"),
        ["--addon=misra"],
    )


def parse_arguments() -> tuple[argparse.ArgumentParser, Options]:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("build_dir", type=pathlib.Path)
    parser.add_argument(
        "--sarif",
        type=pathlib.Path,
        help="write SARIF reports FILE-library.sarif and "
        "FILE-programs.sarif instead of text",
    )
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    return parser, parser.parse_args(namespace=Options())


def sarif_path(options: Options, name: str) -> pathlib.Path | None:
    """Return the SARIF report of a group, or None for a text report."""
    if options.sarif is None:
        return None
    return options.sarif.with_name(
        f"{options.sarif.stem}-{name}.sarif"
    ).resolve()


def main() -> int:
    """Check the sources of the build; return the exit status."""
    parser, options = parse_arguments()
    database_path = options.build_dir / "compile_commands.json"
    if not database_path.is_file():
        parser.error(
            f"{database_path} not found: configure with "
            "CMAKE_EXPORT_COMPILE_COMMANDS=ON"
        )
    entries = select_entries(json.loads(database_path.read_text("utf-8")))
    library = [
        entry for entry in entries if area_of(entry["file"]) in LIBRARY_DIRS
    ]
    programs = [
        entry for entry in entries if area_of(entry["file"]) in PROGRAM_DIRS
    ]
    if not library:
        parser.error("no library source in the compilation database")

    with tempfile.TemporaryDirectory(prefix="cppcheck-") as directory:
        work = pathlib.Path(directory)
        groups = (
            library_group(library, work),
            Group("programs", programs, []),
        )
        findings = sum(
            run_cppcheck(
                group, work, options.jobs, sarif_path(options, group.name)
            )
            for group in groups
            if group.entries
        )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
