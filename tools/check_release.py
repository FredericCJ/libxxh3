#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check that a release tag may be published.

Usage: tools/check_release.py [--require-ci] TAG

TAG must:
1. be "v" followed by a version that the version source can hold
   (tools/version_source.py): vX.Y.Z or vX.Y.Z-rc.N, such as v1.2.0 or
   v2.0.0-rc.1;
2. be the version that cmake/Xxh3Version.cmake declares, pre-release
   included;
3. have release notes in CHANGELOG.md, which must pass
   tools/check_changelog.py: the section of version X.Y.Z, the latest
   one; or, for a release candidate, the [Unreleased] section, which
   must list changes;
4. be an annotated tag signed by a key of .github/release_signers, on a
   commit signed by a key of .github/allowed_signers, neither key being
   in .github/revoked_signers (see tools/signers.py);
5. point to a commit of main, or of release/X.Y for version X.Y.Z;
6. with --require-ci, point to a commit on which the check "CI result"
   of .github/workflows/ci.yml passed (tools/github_ci.py, which needs
   gh and a token that may read checks and actions).

The release workflow runs this script, with --require-ci, before it
builds anything. When the GITHUB_OUTPUT variable is set, the version,
whether it is a pre-release and the changelog section of its notes
(the version, or Unreleased) are written there for the later jobs. The
exit status is 1 when the tag may not be released, 2 for a usage error.
"""

import argparse
import os
import pathlib
import subprocess
import sys
from typing import NamedTuple

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog
import github_ci
import signers
import version_source

ROOT = pathlib.Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Verdict(NamedTuple):
    """The outcome of the checks of a tag."""

    version: str
    prerelease: bool
    problems: list[str]


class Options(argparse.Namespace):
    """The parsed command line."""

    tag: str
    require_ci: bool


def git(*arguments: str) -> tuple[int, str]:
    """Run git in the repository; return its exit status and output."""
    result = subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout + result.stderr


def source_problems(version: str) -> list[str]:
    """Return a problem unless the version source declares version."""
    try:
        declared = version_source.read().text
    except version_source.SourceError as error:
        return [str(error)]
    if declared != version:
        name = version_source.NAME
        return [f"{name} declares version {declared}, the tag {version}"]
    return []


def changelog_problems(version: version_source.Version) -> list[str]:
    """Return the problems of the changelog and of the release notes."""
    text = CHANGELOG.read_text(encoding="utf-8")
    latest = None if version.prerelease else version.text
    problems = check_changelog.check(text, latest)
    if version.prerelease and not check_changelog.has_changes(
        text, check_changelog.UNRELEASED
    ):
        problems.append(
            "[Unreleased] lists no changes; they are the notes of a "
            "release candidate"
        )
    return [f"CHANGELOG.md: {problem}" for problem in problems]


def signature_problems(tag: str) -> list[str]:
    """Return the problems of the signatures of the tag and its commit."""
    problems = []
    status, output = git("cat-file", "-t", tag)
    if status != 0 or output.strip() != "tag":
        problems.append(f"{tag} is not an annotated tag")
    else:
        problem = signers.verify("tag", tag, signers.RELEASE, signers.REVOKED)
        if problem:
            problems.append(problem)
    problem = signers.verify(
        "commit", f"{tag}^{{commit}}", signers.ALLOWED, signers.REVOKED
    )
    if problem:
        problems.append(problem)
    return problems


def ci_problems(tag: str) -> list[str]:
    """Return a problem unless CI passed on the commit of the tag."""
    status, output = git("rev-parse", "--verify", f"{tag}^{{commit}}")
    if status != 0:
        return [f"{tag} names no commit"]
    try:
        problem = github_ci.ci_problem(output.strip())
    except github_ci.GitHubError as error:
        problem = str(error)
    return [problem] if problem else []


def branch_problems(tag: str, core: str) -> list[str]:
    """Return a problem unless the tag's commit is on an allowed branch."""
    major, minor = core.split(".")[:2]
    allowed = ("origin/main", f"origin/release/{major}.{minor}")
    status, output = git(
        "branch", "--remotes", "--contains", f"{tag}^{{commit}}"
    )
    branches = {line.strip() for line in output.splitlines()}
    if status != 0 or not branches & set(allowed):
        return [f"the commit of {tag} is on neither {' nor '.join(allowed)}"]
    return []


def check(tag: str, *, require_ci: bool = False) -> Verdict:
    """Return the version, whether it is a pre-release, and the problems."""
    version = tag.removeprefix("v")
    parsed = version_source.parse(version) if tag.startswith("v") else None
    if parsed is None:
        return Verdict(
            version=version,
            prerelease=False,
            problems=[f"{tag} is not vX.Y.Z or vX.Y.Z-rc.N"],
        )

    problems = source_problems(version)
    problems.extend(changelog_problems(parsed))
    problems.extend(signature_problems(tag))
    problems.extend(branch_problems(tag, parsed.core))
    if require_ci:
        problems.extend(ci_problems(tag))
    return Verdict(
        version=version, prerelease=parsed.prerelease, problems=problems
    )


def write_outputs(version: str, *, prerelease: bool) -> None:
    """Append the version outputs to $GITHUB_OUTPUT, when it is set."""
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        notes = check_changelog.UNRELEASED if prerelease else version
        with pathlib.Path(output).open("a", encoding="utf-8") as stream:
            stream.write(f"version={version}\n")
            stream.write(f"prerelease={'true' if prerelease else 'false'}\n")
            stream.write(f"notes={notes}\n")


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("tag", metavar="TAG")
    parser.add_argument(
        "--require-ci",
        action="store_true",
        help="require CI result to have passed on the commit (uses gh)",
    )
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Check the tag given on the command line; return the exit status."""
    options = parse_arguments()
    tag = options.tag
    version, prerelease, problems = check(tag, require_ci=options.require_ci)
    for problem in problems:
        print(f"check_release: {problem}", file=sys.stderr)
    if problems:
        return 1
    write_outputs(version, prerelease=prerelease)
    print(
        f"check_release: {tag} may be released"
        f"{' as a pre-release' if prerelease else ''}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
