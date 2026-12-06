#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check CHANGELOG.md against Keep a Changelog 1.1.0 and SemVer 2.0.0.

Usage:
  tools/check_changelog.py [--file FILE] [--release VERSION]
  tools/check_changelog.py [--file FILE] --notes VERSION

The first form checks the structure: an [Unreleased] section first, then
releases as "## [X.Y.Z] - YYYY-MM-DD" in descending version and date
order, change types from the Keep a Changelog list in its order, and a
link definition for every section. --release also requires VERSION to be
the latest release. The second form prints the body of the VERSION
section, which the release workflow uses as release notes.
"""

import argparse
import datetime
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
REPOSITORY = "https://github.com/FredericCJ/libxxh3"
CHANGE_TYPES = (
    "Added",
    "Changed",
    "Deprecated",
    "Removed",
    "Fixed",
    "Security",
)
SEMVER = (
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    r"(?:-[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?"
)
RELEASE = re.compile(
    rf"## \[({SEMVER})\] - ([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
)
LINK = re.compile(r"\[([^\]]+)\]: (\S+)")


def version_key(version):
    """Sort key of a SemVer version: pre-releases precede the release."""
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    if not pre:
        return numbers, (1,)
    fields = tuple(
        (0, int(item), "") if item.isdigit() else (1, 0, item)
        for item in pre.split(".")
    )
    return numbers, (0, fields)


def parse(text):
    """Split the changelog into sections and link definitions."""
    sections = []
    links = {}
    for number, line in enumerate(text.splitlines(), start=1):
        link = LINK.fullmatch(line)
        if link:
            links[link.group(1).lower()] = (number, link.group(2))
        elif line.startswith("## "):
            sections.append({"heading": line, "line": number, "body": []})
        elif sections:
            sections[-1]["body"].append(line)
    return sections, links


def check(text, release):
    """Return the problems of a changelog."""
    problems = []
    lines = text.splitlines()
    if not lines or lines[0] != "# Changelog":
        problems.append("1: the first line must be '# Changelog'")
    sections, links = parse(text)
    if not sections or sections[0]["heading"] != "## [Unreleased]":
        problems.append("the first section must be '## [Unreleased]'")
        return problems

    versions = []
    for section in sections[1:]:
        match = RELEASE.fullmatch(section["heading"])
        if match is None:
            problems.append(
                f"{section['line']}: release heading is not "
                "'## [X.Y.Z] - YYYY-MM-DD'"
            )
            continue
        version, date = match.groups()
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            problems.append(f"{section['line']}: invalid date {date}")
        if versions and (
            version_key(version) >= version_key(versions[-1][0])
            or date > versions[-1][1]
        ):
            problems.append(
                f"{section['line']}: {version} is not older "
                f"than {versions[-1][0]}"
            )
        versions.append((version, date))

    for section in sections:
        seen = []
        headings = 0
        for offset, line in enumerate(section["body"], start=1):
            if not line.startswith("### "):
                continue
            headings += 1
            name = line[4:]
            where = section["line"] + offset
            if name not in CHANGE_TYPES:
                problems.append(f"{where}: unknown change type {name!r}")
                continue
            if seen and CHANGE_TYPES.index(name) <= CHANGE_TYPES.index(
                seen[-1]
            ):
                problems.append(
                    f"{where}: {name} is repeated or out of "
                    "the Keep a Changelog order"
                )
            seen.append(name)
        if section is not sections[0] and headings == 0:
            problems.append(f"{section['line']}: release without changes")

    # Every section needs a link: a comparison with the previous release,
    # or the tag itself for the first one.
    expected = {}
    names = [version for version, _ in versions]
    expected["unreleased"] = (
        f"{REPOSITORY}/compare/v{names[0]}...HEAD"
        if names
        else f"{REPOSITORY}/commits/main"
    )
    for index, version in enumerate(names):
        if index + 1 < len(names):
            expected[version] = (
                f"{REPOSITORY}/compare/v{names[index + 1]}...v{version}"
            )
        else:
            expected[version] = f"{REPOSITORY}/releases/tag/v{version}"
    for label, url in expected.items():
        if label not in links:
            problems.append(f"missing link definition [{label}]: {url}")
        elif links[label][1] != url:
            problems.append(
                f"{links[label][0]}: link [{label}] should be {url}"
            )
    for label, (number, _) in links.items():
        if label not in expected:
            problems.append(f"{number}: link [{label}] has no section")

    if release is not None and (not names or names[0] != release):
        problems.append(f"{release} is not the latest release section")
    return problems


def notes(text, version):
    """Return the body of a release section, or None."""
    sections, _ = parse(text)
    for section in sections[1:]:
        match = RELEASE.fullmatch(section["heading"])
        if match and match.group(1) == version:
            body = [
                line
                for line in section["body"]
                if LINK.fullmatch(line) is None
            ]
            return "\n".join(body).strip() + "\n"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--file", type=pathlib.Path, default=ROOT / "CHANGELOG.md"
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument(
        "--release",
        metavar="VERSION",
        help="require VERSION to be the latest release",
    )
    group.add_argument(
        "--notes", metavar="VERSION", help="print the changes of VERSION"
    )
    options = parser.parse_args()
    text = options.file.read_text(encoding="utf-8")

    if options.notes is not None:
        body = notes(text, options.notes)
        if body is None:
            print(
                f"check_changelog: no section for {options.notes}",
                file=sys.stderr,
            )
            return 1
        sys.stdout.write(body)
        return 0

    problems = check(text, options.release)
    for problem in problems:
        print(f"{options.file.name}:{problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
