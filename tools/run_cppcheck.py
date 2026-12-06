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
import json
import os
import pathlib
import shlex
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SUPPRESSIONS = ROOT / "tools" / "analysis" / "cppcheck_suppressions.txt"
LIBRARY_DIRS = ("src",)
PROGRAM_DIRS = ("test", "bench", "example")
TEMPLATE = "{file}:{line}:{column}: {severity}: {id}: {message}"


def arguments_of(entry):
    """Return the compiler arguments of a compile_commands.json entry."""
    if "arguments" in entry:
        return list(entry["arguments"])
    return shlex.split(entry["command"])


def area_of(path):
    """Return the top-level source directory of a file, or None."""
    try:
        relative = pathlib.Path(path).resolve().relative_to(ROOT)
    except ValueError:
        return None
    return relative.parts[0] if relative.parts else None


def select_entries(database):
    """Keep one entry per source: the one without test-only definitions."""
    chosen = {}
    for entry in database:
        path = str(pathlib.Path(entry["directory"], entry["file"]).resolve())
        forced = any(
            "XXH3_TEST_FORCE_BACKEND" in argument
            for argument in arguments_of(entry)
        )
        if path not in chosen or (chosen[path][1] and not forced):
            chosen[path] = (dict(entry, file=path), forced)
    return [entry for entry, _ in chosen.values()]


def machine_options(arguments):
    """Return the options that select the target and its instructions."""
    return tuple(
        argument
        for argument in arguments[1:]
        if argument.startswith(("--target=", "-m"))
    )


def compiler_macros(arguments, cache):
    """Return the object-like macros that the compiler predefines."""
    key = (arguments[0], *machine_options(arguments))
    if key not in cache:
        command = [*key, "-std=c23", "-dM", "-E", "-x", "c", os.devnull]
        result = subprocess.run(
            command, check=True, capture_output=True, text=True
        )
        macros = {}
        for line in result.stdout.splitlines():
            parts = line.split(" ", 2)
            if (
                len(parts) >= 2
                and parts[0] == "#define"
                and "(" not in parts[1]
            ):
                macros[parts[1]] = parts[2] if len(parts) == 3 else ""
        cache[key] = macros
    return cache[key]


def add_target_macros(entries, output):
    """Write the baseline macros; add each entry's extra ones as -D."""
    cache = {}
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
        entry = {
            key: value for key, value in entry.items() if key != "command"
        }
        entry["arguments"] = [*arguments, *extra]
        adjusted.append(entry)
    return adjusted


def run_cppcheck(entries, work, name, extra, jobs, sarif):
    """Check the entries; return the number of findings."""
    database = work / f"{name}.json"
    database.write_text(json.dumps(entries, indent=1), encoding="utf-8")
    cache = work / f"{name}-cache"
    cache.mkdir(exist_ok=True)
    command = [
        "cppcheck",
        f"--project={database}",
        f"--include={work / 'predefined.h'}",
        "--std=c23",
        "--enable=warning,style,performance,portability",
        "--inconclusive",
        "--check-level=exhaustive",
        "--inline-suppr",
        f"--suppressions-list={SUPPRESSIONS}",
        f"--suppress=*:{work / 'predefined.h'}",
        f"--cppcheck-build-dir={cache}",
        f"-j{jobs}",
        "--quiet",
        *extra,
    ]
    if sarif is not None:
        command += ["--output-format=sarif", f"--output-file={sarif}"]
    else:
        command.append(f"--template={TEMPLATE}")
    result = subprocess.run(command, capture_output=True, text=True)
    report = sarif.read_text(encoding="utf-8") if sarif else result.stderr
    if sarif is not None:
        findings = sum(
            len(run.get("results", []))
            for run in json.loads(report).get("runs", [])
        )
    else:
        findings = len([line for line in report.splitlines() if line])
        sys.stderr.write(report)
    if result.returncode != 0 and findings == 0:
        sys.stderr.write(result.stdout + result.stderr)
        findings = 1
    print(f"{name}: {len(entries)} files, {findings} findings")
    return findings


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("build_dir", type=pathlib.Path)
    parser.add_argument(
        "--sarif",
        type=pathlib.Path,
        help="write SARIF reports FILE-library.sarif and "
        "FILE-programs.sarif instead of text",
    )
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    options = parser.parse_args()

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
        library = add_target_macros(library, work / "predefined.h")
        findings = 0
        for name, selected, extra in (
            ("library", library, ["--addon=misra"]),
            ("programs", programs, []),
        ):
            if not selected:
                continue
            sarif = None
            if options.sarif is not None:
                sarif = options.sarif.with_name(
                    f"{options.sarif.stem}-{name}.sarif"
                ).resolve()
            findings += run_cppcheck(
                selected, work, name, extra, options.jobs, sarif
            )
    return 1 if findings else 0


if __name__ == "__main__":
    sys.exit(main())
