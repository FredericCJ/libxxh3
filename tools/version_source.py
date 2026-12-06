#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Read or validate the version source, cmake/Xxh3Version.cmake.

Usage: tools/version_source.py [VERSION]

Without an argument, print the version that the source declares. With
VERSION, tell whether the source could hold it. The exit status is 1 when
the version is missing or invalid.

The source holds the version once, on the line set(XXH3_VERSION "...").
A version is MAJOR.MINOR.PATCH, optionally followed by -rc.N: SemVer 2.0.0
without leading zeros, with release candidates as the only pre-releases,
N >= 1. MINOR and PATCH are below 100 and MAJOR below 1000, so that
XXH3_VERSION_NUMBER is unambiguous. cmake/Xxh3Version.cmake applies the
same grammar; tools/tests/test_version_source.py checks that they agree.
"""

import argparse
import pathlib
import re
import sys
from typing import NamedTuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
NAME = "cmake/Xxh3Version.cmake"
SOURCE = ROOT / NAME
LINE = re.compile(r'^set\(XXH3_VERSION "([^"\n]*)"\)$', re.MULTILINE)
GRAMMAR = re.compile(
    r"(?P<major>0|[1-9][0-9]?[0-9]?)"
    r"\.(?P<minor>0|[1-9][0-9]?)"
    r"\.(?P<patch>0|[1-9][0-9]?)"
    r"(?:-rc\.(?P<rc>[1-9][0-9]*))?"
)
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class SourceError(Exception):
    """The version source is missing or declares no single valid version."""


class Version(NamedTuple):
    """A valid version, with its numeric fields."""

    text: str
    major: int
    minor: int
    patch: int
    rc: int | None

    @property
    def core(self) -> str:
        """MAJOR.MINOR.PATCH, without the pre-release."""
        return f"{self.major}.{self.minor}.{self.patch}"

    @property
    def prerelease(self) -> bool:
        """Tell whether the version is a release candidate."""
        return self.rc is not None


def parse(text: str) -> Version | None:
    """Return the version that text spells, or None if it is invalid."""
    match = GRAMMAR.fullmatch(text)
    if match is None:
        return None
    rc = match.group("rc")
    return Version(
        text,
        int(match.group("major")),
        int(match.group("minor")),
        int(match.group("patch")),
        None if rc is None else int(rc),
    )


def declared(text: str) -> str:
    """Return the version string that the text of a source declares.

    Raise SourceError unless the text declares exactly one.
    """
    found = LINE.findall(text)
    if len(found) != 1:
        raise SourceError(
            f"{NAME}: {len(found)} set(XXH3_VERSION ...) lines instead of 1"
        )
    return str(found[0])


def read(path: pathlib.Path = SOURCE) -> Version:
    """Return the version of a source file.

    Raise SourceError when the file is missing or declares no single
    valid version.
    """
    try:
        text = declared(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SourceError(f"{NAME} is missing") from None
    version = parse(text)
    if version is None:
        raise SourceError(f"{NAME}: invalid version {text!r}")
    return version


def replace(text: str, version: Version) -> str:
    """Return the text of a source that declares version instead.

    Raise SourceError unless the text declares exactly one version.
    """
    declared(text)
    return LINE.sub(f'set(XXH3_VERSION "{version.text}")', text)


class Options(argparse.Namespace):
    """The parsed command line."""

    version: str | None


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "version",
        nargs="?",
        metavar="VERSION",
        help="validate VERSION instead of reading the source",
    )
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Print or validate a version; return the exit status."""
    options = parse_arguments()
    if options.version is not None:
        if parse(options.version) is None:
            print(
                f"version_source: invalid version {options.version!r}",
                file=sys.stderr,
            )
            return 1
        return 0
    try:
        print(read().text)
    except SourceError as error:
        print(f"version_source: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
