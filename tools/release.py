#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Prepare a release: version bump, changelog, signed commit and tag.

Usage: tools/release.py [--dry-run] [--date YYYY-MM-DD] [--force]
                        [--trailer TRAILER]... VERSION

VERSION has no v prefix and follows the grammar of the version source
(tools/version_source.py): X.Y.Z or X.Y.Z-rc.N, such as 1.2.0 or
2.0.0-rc.1. The script:
1. checks that the working tree is clean, that HEAD is on main or on a
   release/X.Y branch and that the tag vVERSION does not exist;
2. derives the smallest valid bump from the Conventional Commits since
   the previous tag and refuses a smaller one (--force overrides);
3. sets the version in cmake/Xxh3Version.cmake, the version source;
4. moves the [Unreleased] changes of CHANGELOG.md to a VERSION section
   dated today (UTC) and updates the comparison links;
5. commits "chore(release): VERSION" and creates the annotated tag
   vVERSION, both signed with the configured key, with the changelog
   section as the tag message.
It never pushes: push the branch and the tag together afterwards, which
starts the release workflow. --dry-run prints the changes instead.
"""

import argparse
import dataclasses
import datetime
import difflib
import pathlib
import re
import subprocess
import sys
from typing import Literal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog
import version_source

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = version_source.SOURCE
CHANGELOG = ROOT / "CHANGELOG.md"
REPOSITORY = check_changelog.REPOSITORY
BREAKING = re.compile(
    r"^[a-z]+(\([^()]*\))?!:|^BREAKING[ -]CHANGE: ", re.MULTILINE
)
DESCRIPTION = (__doc__ or "").partition("\n")[0]

Bump = Literal["major", "minor", "patch"]
# The index, in MAJOR.MINOR.PATCH, of the number that each bump raises.
BUMP_POSITION: dict[Bump, int] = {"major": 0, "minor": 1, "patch": 2}


class Options(argparse.Namespace):
    """The parsed command line."""

    version: str
    date: str
    dry_run: bool
    force: bool
    trailer: list[str]


@dataclasses.dataclass(frozen=True)
class Change:
    """The old and new text of a file that the release changes."""

    path: pathlib.Path
    old: str
    new: str

    def diff(self) -> list[str]:
        """Return the unified diff of the change, as git names files."""
        name = self.path.relative_to(ROOT).as_posix()
        return list(
            difflib.unified_diff(
                self.old.splitlines(keepends=True),
                self.new.splitlines(keepends=True),
                f"a/{name}",
                f"b/{name}",
            )
        )


def git_result(*arguments: str) -> subprocess.CompletedProcess[str]:
    """Run git in the repository; return the completed process."""
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )


def git(*arguments: str) -> str:
    """Run git in the repository; return its stripped standard output.

    Exit with git's error output when git fails.
    """
    result = git_result(*arguments)
    if result.returncode != 0:
        sys.exit(
            f"release: git {' '.join(arguments)} failed:\n{result.stderr}"
        )
    return result.stdout.strip()


def previous_tag() -> str | None:
    """Return the latest release tag reachable from HEAD, or None."""
    result = git_result(
        "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*"
    )
    return result.stdout.strip() if result.returncode == 0 else None


def required_bump(tag: str | None) -> Bump:
    """Return the smallest bump that the commits since tag call for."""
    revision_range = f"{tag}..HEAD" if tag else "HEAD"
    messages = git("log", "--format=%B%x00", revision_range).split("\0")
    bump: Bump = "patch"
    for raw in messages:
        message = raw.strip()
        if BREAKING.search(message):
            return "major"
        if re.match(r"feat(\([^()]*\))?:", message):
            bump = "minor"
    return bump


def core_numbers(version: str) -> tuple[int, ...]:
    """Return the MAJOR.MINOR.PATCH numbers of a version."""
    return tuple(int(part) for part in version.partition("-")[0].split("."))


def check_bump(old: str, new: str, bump: Bump) -> str | None:
    """Return a problem when new is not a valid successor of old."""
    old_core = core_numbers(old)
    new_core = core_numbers(new)
    if check_changelog.version_key(new) <= check_changelog.version_key(old):
        return f"{new} is not newer than {old}"
    if old_core[0] == 0 and bump == "major":
        bump = "minor"
    position = BUMP_POSITION[bump]
    if (
        new_core[: position + 1] == old_core[: position + 1]
        and new_core != old_core
    ):
        return f"the commits since v{old} call for a {bump} bump"
    return None


def set_version(text: str, version: str) -> str:
    """Return the text of the version source, set to version."""
    parsed = version_source.parse(version)
    if parsed is None:
        sys.exit(f"release: invalid version {version}")
    try:
        return version_source.replace(text, parsed)
    except version_source.SourceError as error:
        sys.exit(f"release: {error}")


def roll_changelog(text: str, version: str, date: str, tag: str | None) -> str:
    """Move the [Unreleased] changes to a new release section."""
    match = re.search(
        r"^## \[Unreleased\]\n(.*?)(?=^## \[|^\[)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None or "### " not in match.group(1):
        sys.exit("release: CHANGELOG.md has no [Unreleased] changes")
    changes = match.group(1).strip("\n")
    section = f"## [Unreleased]\n\n## [{version}] - {date}\n\n{changes}\n\n"
    text = text[: match.start()] + section + text[match.end() :]
    if tag:
        link = f"[{version}]: {REPOSITORY}/compare/{tag}...v{version}"
    else:
        link = f"[{version}]: {REPOSITORY}/releases/tag/v{version}"
    text, count = re.subn(
        r"^\[unreleased\]: \S+$",
        f"[unreleased]: {REPOSITORY}/compare/v{version}...HEAD\n{link}",
        text,
        flags=re.MULTILINE,
    )
    if count != 1:
        sys.exit("release: the [unreleased] link is missing")
    return text


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("version")
    parser.add_argument(
        "--date",
        default=datetime.datetime.now(datetime.UTC).date().isoformat(),
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument(
        "--force",
        action="store_true",
        help="accept a smaller bump than the commits ask",
    )
    parser.add_argument(
        "--trailer",
        action="append",
        default=[],
        help="trailer for the release commit, such as "
        "'Co-Authored-By: Name <address>'",
    )
    options = parser.parse_args(namespace=Options())
    if version_source.parse(options.version) is None:
        parser.error(
            f"{options.version} is not a version X.Y.Z or X.Y.Z-rc.N "
            "(see tools/version_source.py)"
        )
    return options


def check_repository(version: str, *, force: bool) -> tuple[str, str | None]:
    """Check that version may be released from HEAD; exit if it may not.

    Return the current branch and the previous release tag.
    """
    if git("status", "--porcelain", "--untracked-files=no"):
        sys.exit("release: commit or stash the changes first")
    branch = git("rev-parse", "--abbrev-ref", "HEAD")
    if (
        branch != "main"
        and re.fullmatch(r"release/[0-9]+\.[0-9]+", branch) is None
    ):
        sys.exit(f"release: on {branch}; release from main or release/X.Y")
    if git("tag", "--list", f"v{version}"):
        sys.exit(f"release: tag v{version} already exists")
    tag = previous_tag()
    if tag is not None:
        problem = check_bump(tag[1:], version, required_bump(tag))
        if problem and not force:
            sys.exit(f"release: {problem} (--force to override)")
    return branch, tag


def commit_and_tag(
    version: str, notes: str | None, trailer: list[str]
) -> None:
    """Commit the staged release files and create the signed tag."""
    git("add", "--", str(SOURCE), str(CHANGELOG))
    trailers = [
        argument for value in trailer for argument in ("--trailer", value)
    ]
    git(
        "commit",
        "--gpg-sign",
        "--message",
        f"chore(release): {version}",
        *trailers,
    )
    git(
        "tag",
        "--sign",
        f"v{version}",
        "--message",
        f"libxxh3 {version}\n\n{notes}",
    )


def main() -> int:
    """Prepare the release given on the command line; return 0."""
    options = parse_arguments()
    version = options.version
    branch, tag = check_repository(version, force=options.force)

    try:
        old_source = SOURCE.read_text(encoding="utf-8")
    except FileNotFoundError:
        sys.exit(f"release: {version_source.NAME} is missing")
    old_changelog = CHANGELOG.read_text(encoding="utf-8")
    changes = (
        Change(SOURCE, old_source, set_version(old_source, version)),
        Change(
            CHANGELOG,
            old_changelog,
            roll_changelog(old_changelog, version, options.date, tag),
        ),
    )
    new_changelog = changes[1].new
    problems = check_changelog.check(new_changelog, version)
    if problems:
        sys.exit(
            "release: the new changelog is invalid:\n" + "\n".join(problems)
        )
    notes = check_changelog.notes(new_changelog, version)

    if options.dry_run:
        for change in changes:
            sys.stdout.writelines(change.diff())
        print(f"\nTag v{version} message:\nlibxxh3 {version}\n\n{notes}")
        return 0

    for change in changes:
        change.path.write_text(change.new, encoding="utf-8")
    commit_and_tag(version, notes, options.trailer)
    print(
        f"Created the release commit and the signed tag v{version}.\n"
        f"Publish them with:\n"
        f"  git push --atomic origin {branch} v{version}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
