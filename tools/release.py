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

VERSION is a SemVer 2.0.0 version without the v prefix, such as 1.2.0 or
2.0.0-rc.1. The script:
1. checks that the working tree is clean, that HEAD is on main or on a
   release/X.Y branch and that the tag vVERSION does not exist;
2. derives the smallest valid bump from the Conventional Commits since
   the previous tag and refuses a smaller one (--force overrides);
3. sets XXH3_VERSION_MAJOR, _MINOR and _PATCH in inc/libxxh3/xxh3.h;
4. moves the [Unreleased] changes of CHANGELOG.md to a VERSION section
   dated today (UTC) and updates the comparison links;
5. commits "chore(release): VERSION" and creates the annotated tag
   vVERSION, both signed with the configured key, with the changelog
   section as the tag message.
It never pushes: push the branch and the tag together afterwards, which
starts the release workflow. --dry-run prints the changes instead.
"""

import argparse
import datetime
import difflib
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog  # noqa: E402  (sibling module)

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADER = ROOT / "inc" / "libxxh3" / "xxh3.h"
CHANGELOG = ROOT / "CHANGELOG.md"
REPOSITORY = check_changelog.REPOSITORY
VERSION = re.compile(check_changelog.SEMVER)
BREAKING = re.compile(
    r"^[a-z]+(\([^()]*\))?!:|^BREAKING[ -]CHANGE: ", re.MULTILINE
)


def git(*arguments, check=True):
    """Run git in the repository and return its standard output."""
    result = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    if check and result.returncode != 0:
        sys.exit(
            f"release: git {' '.join(arguments)} failed:\n{result.stderr}"
        )
    return result.stdout.strip() if check else result


def previous_tag():
    """The latest release tag reachable from HEAD, or None."""
    result = git(
        "describe", "--tags", "--abbrev=0", "--match", "v[0-9]*", check=False
    )
    return result.stdout.strip() if result.returncode == 0 else None


def required_bump(tag):
    """The smallest bump that the commits since tag call for."""
    revision_range = f"{tag}..HEAD" if tag else "HEAD"
    messages = git("log", "--format=%B%x00", revision_range).split("\0")
    bump = "patch"
    for message in messages:
        message = message.strip()
        if BREAKING.search(message):
            return "major"
        if re.match(r"feat(\([^()]*\))?:", message):
            bump = "minor"
    return bump


def check_bump(old, new, bump):
    """Return a problem when new is not a valid successor of old."""
    old_core = tuple(int(part) for part in old.split("-")[0].split("."))
    new_core = tuple(int(part) for part in new.split("-")[0].split("."))
    if check_changelog.version_key(new) <= check_changelog.version_key(old):
        return f"{new} is not newer than {old}"
    if old_core[0] == 0 and bump == "major":
        bump = "minor"
    position = {"major": 0, "minor": 1, "patch": 2}[bump]
    if (
        new_core[: position + 1] == old_core[: position + 1]
        and new_core != old_core
    ):
        return f"the commits since v{old} call for a {bump} bump"
    return None


def bump_header(text, version):
    """Set the version macros of the public header."""
    numbers = version.split("-")[0].split(".")
    for name, number in zip(("MAJOR", "MINOR", "PATCH"), numbers):
        text, count = re.subn(
            rf"(#define XXH3_VERSION_{name} \()[0-9]+(U\))",
            rf"\g<1>{number}\g<2>",
            text,
        )
        if count != 1:
            sys.exit(f"release: XXH3_VERSION_{name} not found in xxh3.h")
    return text


def roll_changelog(text, version, date, tag):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("version")
    parser.add_argument(
        "--date",
        default=datetime.datetime.now(datetime.timezone.utc)
        .date()
        .isoformat(),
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
    options = parser.parse_args()
    version = options.version
    if VERSION.fullmatch(version) is None:
        parser.error(f"{version} is not a SemVer 2.0.0 version")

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
        if problem and not options.force:
            sys.exit(f"release: {problem} (--force to override)")

    old_header = HEADER.read_text(encoding="utf-8")
    old_changelog = CHANGELOG.read_text(encoding="utf-8")
    new_header = bump_header(old_header, version)
    new_changelog = roll_changelog(old_changelog, version, options.date, tag)
    problems = check_changelog.check(new_changelog, version)
    if problems:
        sys.exit(
            "release: the new changelog is invalid:\n" + "\n".join(problems)
        )
    notes = check_changelog.notes(new_changelog, version)

    if options.dry_run:
        for path, old, new in (
            (HEADER, old_header, new_header),
            (CHANGELOG, old_changelog, new_changelog),
        ):
            name = path.relative_to(ROOT).as_posix()
            sys.stdout.writelines(
                difflib.unified_diff(
                    old.splitlines(True),
                    new.splitlines(True),
                    f"a/{name}",
                    f"b/{name}",
                )
            )
        print(f"\nTag v{version} message:\nlibxxh3 {version}\n\n{notes}")
        return 0

    HEADER.write_text(new_header, encoding="utf-8")
    CHANGELOG.write_text(new_changelog, encoding="utf-8")
    git("add", "--", str(HEADER), str(CHANGELOG))
    trailers = [
        argument
        for trailer in options.trailer
        for argument in ("--trailer", trailer)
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
    print(
        f"Created the release commit and the signed tag v{version}.\n"
        f"Publish them with:\n"
        f"  git push --atomic origin {branch} v{version}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
