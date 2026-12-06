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
section, which the release workflow uses as release notes. VERSION may
be Unreleased: a release candidate has no section of its own, and its
notes are the [Unreleased] section as it stands (see
doc/branching_and_release.md).
"""

import argparse
import dataclasses
import datetime
import pathlib
import re
import sys
from typing import NamedTuple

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
# A pre-release identifier: a number without leading zeros, or a word
# that contains a letter or a hyphen (SemVer 2.0.0, item 9).
PRERELEASE_IDENTIFIER = r"(?:0|[1-9][0-9]*|[0-9]*[A-Za-z-][0-9A-Za-z-]*)"
SEMVER = (
    r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
    rf"(?:-{PRERELEASE_IDENTIFIER}(?:\.{PRERELEASE_IDENTIFIER})*)?"
)
RELEASE = re.compile(
    rf"## \[({SEMVER})\] - ([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})"
)
LINK = re.compile(r"\[([^\]]+)\]: (\S+)")
UNRELEASED = "Unreleased"
UNRELEASED_HEADING = f"## [{UNRELEASED}]"
CHANGE_TYPE_PREFIX = "### "
DESCRIPTION = (__doc__ or "").partition("\n")[0]

# The sort key of a pre-release identifier: (0, number, "") for a numeric
# identifier, (1, 0, text) otherwise, so that numbers sort first.
Identifier = tuple[int, int, str]
# The sort key of a version: its numbers, then (1,) for a release or
# (0, identifiers) for a pre-release, which precedes the release.
VersionKey = tuple[
    tuple[int, ...], tuple[int] | tuple[int, tuple[Identifier, ...]]
]


@dataclasses.dataclass
class Section:
    """A "## " section: its heading, line number and body lines."""

    heading: str
    line: int
    body: list[str] = dataclasses.field(default_factory=list)


class Link(NamedTuple):
    """A link definition: its line number and its URL."""

    line: int
    url: str


class Release(NamedTuple):
    """The version and the date of a release heading."""

    version: str
    date: str


class Options(argparse.Namespace):
    """The parsed command line."""

    file: pathlib.Path
    release: str | None
    notes: str | None


def version_key(version: str) -> VersionKey:
    """Return the sort key of a SemVer version.

    Pre-releases precede the release.
    """
    core, _, pre = version.partition("-")
    numbers = tuple(int(part) for part in core.split("."))
    if not pre:
        return numbers, (1,)
    fields = tuple(
        (0, int(item), "") if item.isdigit() else (1, 0, item)
        for item in pre.split(".")
    )
    return numbers, (0, fields)


def parse(text: str) -> tuple[list[Section], dict[str, Link]]:
    """Split the changelog into sections and link definitions."""
    sections: list[Section] = []
    links: dict[str, Link] = {}
    for number, line in enumerate(text.splitlines(), start=1):
        link = LINK.fullmatch(line)
        if link:
            links[link.group(1).casefold()] = Link(number, link.group(2))
        elif line.startswith("## "):
            sections.append(Section(line, number))
        elif sections:
            sections[-1].body.append(line)
    return sections, links


def check_releases(
    sections: list[Section],
) -> tuple[list[Release], list[str]]:
    """Return the releases of the sections after the first, and problems.

    Each heading must be well formed, with a valid date, and older than
    the release above it.
    """
    releases: list[Release] = []
    problems = []
    for section in sections:
        match = RELEASE.fullmatch(section.heading)
        if match is None:
            problems.append(
                f"{section.line}: release heading is not "
                "'## [X.Y.Z] - YYYY-MM-DD'"
            )
            continue
        version, date = match.groups()
        try:
            datetime.date.fromisoformat(date)
        except ValueError:
            problems.append(f"{section.line}: invalid date {date}")
        if releases and (
            version_key(version) >= version_key(releases[-1].version)
            or date > releases[-1].date
        ):
            problems.append(
                f"{section.line}: {version} is not older "
                f"than {releases[-1].version}"
            )
        releases.append(Release(version, date))
    return releases, problems


def check_change_types(section: Section, *, is_release: bool) -> list[str]:
    """Return the problems of the change-type headings of a section.

    Each heading must be a Keep a Changelog type, after the one above it
    in the list; a release must have at least one.
    """
    headings = [
        (section.line + offset, line.removeprefix(CHANGE_TYPE_PREFIX))
        for offset, line in enumerate(section.body, start=1)
        if line.startswith(CHANGE_TYPE_PREFIX)
    ]
    problems = []
    seen: list[str] = []
    for where, name in headings:
        if name not in CHANGE_TYPES:
            problems.append(f"{where}: unknown change type {name!r}")
            continue
        if seen and CHANGE_TYPES.index(name) <= CHANGE_TYPES.index(seen[-1]):
            problems.append(
                f"{where}: {name} is repeated or out of "
                "the Keep a Changelog order"
            )
        seen.append(name)
    if is_release and not headings:
        problems.append(f"{section.line}: release without changes")
    return problems


def expected_links(names: list[str]) -> dict[str, str]:
    """Return the URL that each section's link must have, by label.

    Every section links to the comparison with the previous release, or
    to the tag itself for the first release.
    """
    expected = {
        "unreleased": (
            f"{REPOSITORY}/compare/v{names[0]}...HEAD"
            if names
            else f"{REPOSITORY}/commits/main"
        )
    }
    for index, version in enumerate(names):
        if index + 1 < len(names):
            expected[version] = (
                f"{REPOSITORY}/compare/v{names[index + 1]}...v{version}"
            )
        else:
            expected[version] = f"{REPOSITORY}/releases/tag/v{version}"
    return expected


def check_links(links: dict[str, Link], expected: dict[str, str]) -> list[str]:
    """Return the missing, wrong and unused link definitions.

    The keys of links are case-folded. A section matches a definition
    whatever the case of either label, as in CommonMark; URLs must match
    exactly, since tag names are case-sensitive.
    """
    problems = []
    for name, url in expected.items():
        link = links.get(name.casefold())
        if link is None:
            problems.append(f"missing link definition [{name}]: {url}")
        elif link.url != url:
            problems.append(f"{link.line}: link [{name}] should be {url}")
    wanted = {name.casefold() for name in expected}
    problems.extend(
        f"{link.line}: link [{name}] has no section"
        for name, link in links.items()
        if name not in wanted
    )
    return problems


def check(text: str, release: str | None) -> list[str]:
    """Return the problems of a changelog."""
    problems = []
    lines = text.splitlines()
    if not lines or lines[0] != "# Changelog":
        problems.append("1: the first line must be '# Changelog'")
    sections, links = parse(text)
    if not sections or sections[0].heading != UNRELEASED_HEADING:
        problems.append("the first section must be '## [Unreleased]'")
        return problems

    releases, release_problems = check_releases(sections[1:])
    problems.extend(release_problems)
    for section in sections:
        problems.extend(
            check_change_types(section, is_release=section is not sections[0])
        )
    names = [version for version, _ in releases]
    problems.extend(check_links(links, expected_links(names)))
    if release is not None and (not names or names[0] != release):
        problems.append(f"{release} is not the latest release section")
    return problems


def label(section: Section) -> str | None:
    """Return Unreleased, the version of a release section, or None."""
    if section.heading == UNRELEASED_HEADING:
        return UNRELEASED
    match = RELEASE.fullmatch(section.heading)
    return match.group(1) if match else None


def notes(text: str, version: str) -> str | None:
    """Return the body of the section of version, or None.

    version may be Unreleased, for the changes of no release yet.
    """
    sections, _ = parse(text)
    for section in sections:
        if label(section) == version:
            body = [
                line for line in section.body if LINK.fullmatch(line) is None
            ]
            return "\n".join(body).strip() + "\n"
    return None


def has_changes(text: str, version: str) -> bool:
    """Tell whether the section of version lists at least one change."""
    body = notes(text, version)
    return body is not None and any(
        line.startswith(CHANGE_TYPE_PREFIX) for line in body.splitlines()
    )


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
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
        "--notes",
        metavar="VERSION",
        help="print the changes of VERSION, which may be Unreleased",
    )
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Print the notes or check the changelog; return the exit status."""
    options = parse_arguments()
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
