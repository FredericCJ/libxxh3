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
a key listed in .github/allowed_signers.

The project's types and scopes are listed in CONTRIBUTING.md. The exit
status is 1 when any message or signature is rejected.
"""

import argparse
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOWED_SIGNERS = ROOT / ".github" / "allowed_signers"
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
HEADER = re.compile(
    r"(?P<type>[a-z]+)(?:\((?P<scope>[^()]*)\))?"
    r"(?P<breaking>!)?: (?P<subject>.*)"
)
FOOTER = re.compile(
    r"(?:BREAKING CHANGE|BREAKING-CHANGE|[A-Za-z][A-Za-z0-9-]*)"
    r"(?:: | #)"
)
SCISSORS = "# ------------------------ >8 ------------------------"


def clean(message):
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


def check_message(message):
    """Return the problems of one commit message."""
    lines = clean(message)
    if not lines:
        return ["empty message"]
    problems = []
    header = lines[0]
    match = HEADER.fullmatch(header)
    if match is None:
        return [f"header is not 'type(scope)!: subject': {header!r}"]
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
    if re.match(r"(fixup|squash|amend)!", header):
        problems.append("fixup, squash and amend commits must be squashed")
    if len(lines) > 1 and lines[1]:
        problems.append("the header must be followed by a blank line")

    # Footers form the last paragraph when every line of it starts with
    # a token; a breaking-change footer must use the exact upper case.
    paragraphs = "\n".join(lines[1:]).strip("\n").split("\n\n")
    last = paragraphs[-1].splitlines() if len(lines) > 2 else []
    for line in last:
        if re.match(
            r"breaking[ -]change", line, re.IGNORECASE
        ) and not re.match(r"BREAKING[ -]CHANGE: \S", line):
            problems.append(f"malformed breaking-change footer: {line!r}")
    if last and FOOTER.match(last[0]):
        for line in last:
            if not FOOTER.match(line) and not line.startswith(" "):
                problems.append(f"footer line without a token: {line!r}")
    return problems


def git(*arguments, check=True):
    """Run git in the repository and return its standard output."""
    result = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=check,
        capture_output=True,
        text=True,
    )
    return result.stdout if check else result


def check_range(revision_range, signatures):
    """Return the problems of every commit in a revision range."""
    problems = []
    commits = git("rev-list", "--reverse", revision_range).split()
    merges = set(git("rev-list", "--merges", revision_range).split())
    for commit in commits:
        short = commit[:12]
        message = git("log", "-1", "--format=%B", commit)
        for problem in check_message(message):
            problems.append(f"{short}: {problem}")
        if commit in merges:
            problems.append(f"{short}: merge commit; history must be linear")
        if signatures:
            result = git(
                "-c",
                "gpg.ssh.allowedSignersFile=" + str(ALLOWED_SIGNERS),
                "verify-commit",
                commit,
                check=False,
            )
            if result.returncode != 0:
                problems.append(
                    f"{short}: no valid signature from a key of "
                    ".github/allowed_signers"
                )
    print(
        f"check_commits: {len(commits)} commits in {revision_range}",
        file=sys.stderr,
    )
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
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
    options = parser.parse_args()
    if (options.message_file is None) == (not options.ranges):
        parser.error("give either --message-file or revision ranges")

    if options.message_file is not None:
        message = options.message_file.read_text(encoding="utf-8")
        problems = check_message(message)
    else:
        problems = []
        for revision_range in options.ranges:
            problems += check_range(revision_range, options.signatures)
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
