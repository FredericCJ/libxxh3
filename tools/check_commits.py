#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check commit messages against Conventional Commits 1.0.0.

Usage:
  tools/check_commits.py --message-file FILE
  tools/check_commits.py [--signatures] REVISION_RANGE...

The first form checks one message, as the commit-msg hook does. The
second checks every commit of the ranges, for example origin/main..HEAD.
With --signatures, each commit must also carry an SSH signature made by
a key listed in .github/allowed_signers and not in
.github/revoked_signers, which must exist (see tools/signers.py).

The project's types and scopes are listed in CONTRIBUTING.md. The exit
status is 1 when any message or signature is rejected.
"""

import argparse
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import signers

ROOT = pathlib.Path(__file__).resolve().parent.parent
TYPES = (
    "build",
    "chore",
    "ci",
    "docs",
    "feat",
    "fix",
    "perf",
    "refactor",
    "revert",
    "style",
    "test",
)
SCOPES = (
    "api",
    "arm",
    "backend",
    "bench",
    "ci",
    "cmake",
    "core",
    "cpu",
    "deps",
    "dispatch",
    "docs",
    "example",
    "release",
    "riscv",
    "scalar",
    "stream",
    "test",
    "tools",
    "x86",
)
HEADER_LIMIT = 72
# The header and the blank line that follows it; a body or footers start
# after them.
HEADER_LINES = 2
SHORT_HASH = 12
HEADER = re.compile(
    r"(?P<type>[a-z]+)(?:\((?P<scope>[^()]*)\))?"
    r"(?P<breaking>!)?: (?P<subject>.*)"
)
FOOTER = re.compile(
    r"(?:BREAKING CHANGE|BREAKING-CHANGE|[A-Za-z][A-Za-z0-9-]*)"
    r"(?:: | #)"
)
# A line that uses a breaking-change token, well formed or not, and the
# only form that tools/release.py reads.
BREAKING_TOKEN = re.compile(r"breaking[ -]changes?\s*[:#]", re.IGNORECASE)
BREAKING_FOOTER = re.compile(r"BREAKING[ -]CHANGE: \S")
# The headers of git commit --fixup, --squash and --fixup=amend:.
SQUASH = re.compile(r"(?:fixup|squash|amend)!")
SCISSORS = "# ------------------------ >8 ------------------------"
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Options(argparse.Namespace):
    """The parsed command line."""

    message_file: pathlib.Path | None
    signatures: bool
    ranges: list[str]


def clean(message: str) -> list[str]:
    """Remove git's comment lines and everything below the scissors."""
    lines = []
    for line in message.splitlines():
        if line == SCISSORS:
            break
        if not line.startswith("#"):
            lines.append(line.rstrip())
    while lines and not lines[-1]:
        lines.pop()
    while lines and not lines[0]:
        lines.pop(0)
    return lines


def header_problems(header: str, match: re.Match[str]) -> list[str]:
    """Return the problems of a header that has the expected shape."""
    problems = []
    if match["type"] not in TYPES:
        problems.append(
            f"unknown type {match['type']!r}; use one of " + ", ".join(TYPES)
        )
    if match["scope"] is not None and match["scope"] not in SCOPES:
        problems.append(
            f"unknown scope {match['scope']!r}; use one of "
            + ", ".join(SCOPES)
        )
    subject = match["subject"]
    if not subject or subject != subject.strip():
        problems.append("subject is empty or has surrounding spaces")
    elif subject.endswith("."):
        problems.append("subject ends with a period")
    if len(header) > HEADER_LIMIT:
        problems.append(
            f"header is {len(header)} characters long; the "
            f"limit is {HEADER_LIMIT}"
        )
    return problems


def footer_problems(lines: list[str]) -> list[str]:
    """Return the problems of the footers of a cleaned message.

    A line that uses a breaking-change token must have the exact form
    "BREAKING CHANGE: description", wherever it is: tools/release.py
    reads that form on any line, and nothing else. Footers form the last
    paragraph when its first line starts with a token. Each other line
    of it must then start with a token, or with a space to continue the
    value above, so that git reads the same trailers.
    """
    problems = [
        f"malformed breaking-change footer: {line!r}"
        for line in lines[1:]
        if BREAKING_TOKEN.match(line) and not BREAKING_FOOTER.match(line)
    ]
    paragraphs = "\n".join(lines[1:]).strip("\n").split("\n\n")
    last = paragraphs[-1].splitlines() if len(lines) > HEADER_LINES else []
    if last and FOOTER.match(last[0]):
        problems.extend(
            f"footer line without a token: {line!r}"
            for line in last
            if not FOOTER.match(line) and not line.startswith(" ")
        )
    return problems


def check_message(message: str) -> list[str]:
    """Return the problems of one commit message."""
    lines = clean(message)
    if not lines:
        return ["empty message"]
    header = lines[0]
    if SQUASH.match(header):
        return ["fixup, squash and amend commits must be squashed"]
    match = HEADER.fullmatch(header)
    if match is None:
        return [f"header is not 'type(scope)!: subject': {header!r}"]
    problems = header_problems(header, match)
    if len(lines) > 1 and lines[1]:
        problems.append("the header must be followed by a blank line")
    problems.extend(footer_problems(lines))
    return problems


def git(*arguments: str) -> str:
    """Run git in the repository and return its standard output."""
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout


def has_allowed_signature(commit: str) -> bool:
    """Tell whether a trusted, unrevoked key signed commit."""
    return (
        signers.verify("commit", commit, signers.ALLOWED, signers.REVOKED)
        is None
    )


def check_range(revision_range: str, *, signatures: bool) -> list[str]:
    """Return the problems of every commit in a revision range."""
    problems: list[str] = []
    commits = git("rev-list", "--reverse", revision_range).split()
    merges = set(git("rev-list", "--merges", revision_range).split())
    for commit in commits:
        short = commit[:SHORT_HASH]
        message = git("log", "-1", "--format=%B", commit)
        problems.extend(
            f"{short}: {problem}" for problem in check_message(message)
        )
        if commit in merges:
            problems.append(f"{short}: merge commit; history must be linear")
        if signatures and not has_allowed_signature(commit):
            problems.append(
                f"{short}: no valid signature from a key of "
                ".github/allowed_signers"
            )
    print(
        f"check_commits: {len(commits)} commits in {revision_range}",
        file=sys.stderr,
    )
    return problems


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "--message-file",
        type=pathlib.Path,
        help="check the message in this file",
    )
    parser.add_argument(
        "--signatures",
        action="store_true",
        help="also require a signature from an allowed signer",
    )
    parser.add_argument(
        "ranges", nargs="*", help="revision ranges, such as origin/main..HEAD"
    )
    options = parser.parse_args(namespace=Options())
    if (options.message_file is None) == (not options.ranges):
        parser.error("give either --message-file or revision ranges")
    return options


def main() -> int:
    """Check the message file or the ranges; return the exit status."""
    options = parse_arguments()
    if options.message_file is not None:
        message = options.message_file.read_text(encoding="utf-8")
        problems = check_message(message)
    elif options.signatures and not (ROOT / signers.REVOKED).is_file():
        problems = [
            f"{signers.REVOKED} is missing; git would accept revoked keys"
        ]
    else:
        problems = []
        for revision_range in options.ranges:
            problems += check_range(
                revision_range, signatures=options.signatures
            )
    for problem in problems:
        print(f"check_commits: {problem}", file=sys.stderr)
    if problems and options.message_file is not None:
        print(
            "See CONTRIBUTING.md for the commit message format.",
            file=sys.stderr,
        )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
