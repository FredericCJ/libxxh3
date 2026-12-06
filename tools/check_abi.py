#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Compare the ABI of a candidate libxxh3 with that of a baseline release.

Usage: tools/check_abi.py [--abidiff PROGRAM] [--report FILE]
                          BASELINE_VERSION BASELINE_LIBRARY CANDIDATE_LIBRARY

BASELINE_VERSION is the version of the baseline release, such as 1.0.0.
The candidate's version is the one in cmake/Xxh3Version.cmake. Both
libraries are shared libraries built with debug information. abidiff,
from libabigail, compares them. Its report is printed, and also written
to FILE with --report.

The verdict is one of:
- identical: abidiff reports no change;
- compatible: only additions (functions, variables, symbols), or
  changes that libabigail classifies as harmless and filters out, such
  as a new enumerator;
- incompatible: anything removed or changed, or an ELF property changed,
  such as the SONAME.

abidiff does not flag every incompatible change in its exit status. A
structure whose layout changed, for example, gets the status of a mere
change. So the summary lines of the report decide, and a report that
they do not account for is treated as incompatible.

An incompatible verdict is allowed only when the candidate's MAJOR
version is greater than the baseline's. The exit status is 0 when the
verdict is allowed, 1 when it is not, and 2 for a usage error or when
abidiff fails.
"""

import argparse
import dataclasses
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import version_source

# Bits of the abidiff exit status (libabigail's abidiff_status).
ABIDIFF_ERROR = 1
ABIDIFF_USAGE_ERROR = 2
ABIDIFF_ABI_CHANGE = 4
ABIDIFF_ABI_INCOMPATIBLE_CHANGE = 8
# One count of a summary line: "1 Removed", "0 Changed (6 filtered out)",
# "1 Added function symbol not referenced by debug info".
COUNT = re.compile(
    r"(?P<count>[0-9]+) (?P<kind>Removed|Changed|Added)\b[^,(]*"
    r"(?:\((?P<filtered>[0-9]+) filtered out\))?"
)
SUMMARY = " changes summary: "
# A change of an ELF property, such as "ELF SONAME changed".
ELF_CHANGE = re.compile(r"^ELF .* changed$")
DESCRIPTION = (__doc__ or "").partition("\n")[0]


@dataclasses.dataclass
class Changes:
    """What the summary lines of an abidiff report count."""

    removed: int = 0
    changed: int = 0
    added: int = 0
    filtered: int = 0
    elf: list[str] = dataclasses.field(default_factory=list)
    summaries: int = 0


class Options(argparse.Namespace):
    """The parsed command line."""

    abidiff: str
    report: pathlib.Path | None
    baseline_version: str
    baseline: pathlib.Path
    candidate: pathlib.Path


def parse_report(text: str) -> Changes:
    """Return the counts of the summary lines of an abidiff report."""
    changes = Changes()
    for line in text.splitlines():
        if ELF_CHANGE.match(line):
            changes.elf.append(line)
        _, found, counts = line.partition(SUMMARY)
        if not found:
            continue
        changes.summaries += 1
        for match in COUNT.finditer(counts):
            count = int(match["count"])
            if match["kind"] == "Removed":
                changes.removed += count
            elif match["kind"] == "Changed":
                changes.changed += count
            else:
                changes.added += count
            changes.filtered += int(match["filtered"] or 0)
    return changes


def verdict(status: int, changes: Changes) -> str:
    """Classify a report: identical, compatible or incompatible."""
    if (
        status & ABIDIFF_ABI_INCOMPATIBLE_CHANGE
        or changes.removed
        or changes.changed
        or changes.elf
    ):
        return "incompatible"
    if changes.added or changes.filtered:
        return "compatible"
    if status == 0:
        return "identical"
    # A change that no summary line accounts for.
    return "incompatible"


def describe(changes: Changes) -> str:
    """Summarize the counts of a report in one phrase."""
    parts = [
        f"{changes.removed} removed",
        f"{changes.changed} changed",
        f"{changes.added} added",
        f"{changes.filtered} harmless, filtered out",
    ]
    parts += [line[len("ELF ") :] for line in changes.elf]
    return ", ".join(parts)


def parse_arguments() -> tuple[argparse.ArgumentParser, Options]:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--abidiff", default="abidiff")
    parser.add_argument("--report", type=pathlib.Path)
    parser.add_argument("baseline_version")
    parser.add_argument("baseline", type=pathlib.Path)
    parser.add_argument("candidate", type=pathlib.Path)
    return parser, parser.parse_args(namespace=Options())


def main() -> int:
    """Compare the libraries; return the exit status."""
    parser, options = parse_arguments()
    baseline = version_source.parse(options.baseline_version)
    if baseline is None or baseline.prerelease:
        parser.error(
            f"{options.baseline_version!r} is not the version of a stable "
            "release"
        )
    try:
        candidate = version_source.read()
    except version_source.SourceError as error:
        print(f"check_abi: {error}", file=sys.stderr)
        return 2
    for library in (options.baseline, options.candidate):
        if not library.is_file():
            parser.error(f"{library}: no such file")

    result = subprocess.run(
        [options.abidiff, str(options.baseline), str(options.candidate)],
        check=False,
        capture_output=True,
        text=True,
    )
    sys.stdout.write(result.stdout)
    if options.report is not None:
        options.report.write_text(result.stdout, encoding="utf-8")
    if result.returncode & (ABIDIFF_ERROR | ABIDIFF_USAGE_ERROR):
        sys.stderr.write(result.stderr)
        print(
            f"check_abi: abidiff failed with status {result.returncode}",
            file=sys.stderr,
        )
        return 2

    changes = parse_report(result.stdout)
    found = verdict(result.returncode, changes)
    print(
        f"check_abi: {baseline.text} -> {candidate.text}: {found} "
        f"({describe(changes)})"
    )
    if found == "incompatible" and candidate.major <= baseline.major:
        print(
            f"check_abi: an incompatible change needs MAJOR version "
            f"{baseline.major + 1} in {version_source.NAME}; see "
            "doc/compatibility.md",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
