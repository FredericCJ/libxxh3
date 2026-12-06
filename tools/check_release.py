#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check that a release tag may be published.

Usage: tools/check_release.py TAG

TAG must:
1. be "v" followed by a SemVer 2.0.0 version, such as v1.2.0 or v2.0.0-rc.1;
2. match the XXH3_VERSION_* macros of inc/libxxh3/xxh3.h;
3. have a section in CHANGELOG.md, which must pass tools/check_changelog.py;
4. be an annotated tag whose signature, and that of its commit, verify
   against .github/allowed_signers;
5. point to a commit of main, or of release/X.Y for version X.Y.Z.

The release workflow runs this script before it builds anything. When the
GITHUB_OUTPUT variable is set, the version and whether it is a pre-release
are written there for the later jobs.
"""

import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog  # noqa: E402  (sibling module)

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADER = ROOT / "inc" / "libxxh3" / "xxh3.h"
CHANGELOG = ROOT / "CHANGELOG.md"
SIGNERS = ROOT / ".github" / "allowed_signers"


def git(*arguments):
    """Run git in the repository; return its exit status and output."""
    result = subprocess.run(
        ["git", "-c", f"gpg.ssh.allowedSignersFile={SIGNERS}", *arguments],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout + result.stderr


def header_version():
    """The version given by the macros of the public header."""
    text = HEADER.read_text(encoding="utf-8")
    numbers = []
    for name in ("MAJOR", "MINOR", "PATCH"):
        match = re.search(rf"#define XXH3_VERSION_{name} \(([0-9]+)U\)", text)
        numbers.append(match.group(1) if match else "?")
    return ".".join(numbers)


def check(tag):
    """Return the version, whether it is a pre-release, and the problems."""
    problems = []
    version = tag[1:] if tag.startswith("v") else tag
    if (
        not tag.startswith("v")
        or re.fullmatch(check_changelog.SEMVER, version) is None
    ):
        return version, False, [f"{tag} is not v<SemVer 2.0.0 version>"]
    core = version.split("-")[0].split("+")[0]
    prerelease = "-" in version.split("+")[0]

    if header_version() != core:
        problems.append(
            f"xxh3.h declares version {header_version()}, the tag {core}"
        )
    for problem in check_changelog.check(
        CHANGELOG.read_text(encoding="utf-8"), version
    ):
        problems.append(f"CHANGELOG.md: {problem}")

    status, output = git("cat-file", "-t", tag)
    if status != 0 or output.strip() != "tag":
        problems.append(f"{tag} is not an annotated tag")
    else:
        status, output = git("verify-tag", tag)
        if status != 0:
            problems.append(
                f"the signature of {tag} does not verify:\n{output.strip()}"
            )
    status, output = git("verify-commit", f"{tag}^{{commit}}")
    if status != 0:
        problems.append(
            f"the signature of the commit of {tag} does not "
            f"verify:\n{output.strip()}"
        )

    major, minor = core.split(".")[:2]
    allowed = ("origin/main", f"origin/release/{major}.{minor}")
    status, output = git(
        "branch", "--remotes", "--contains", f"{tag}^{{commit}}"
    )
    branches = {line.strip() for line in output.splitlines()}
    if status != 0 or not branches & set(allowed):
        problems.append(
            f"the commit of {tag} is on neither {' nor '.join(allowed)}"
        )
    return version, prerelease, problems


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__.split("\n\n")[1])
    tag = sys.argv[1]
    version, prerelease, problems = check(tag)
    for problem in problems:
        print(f"check_release: {problem}", file=sys.stderr)
    if problems:
        return 1
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as stream:
            stream.write(f"version={version}\n")
            stream.write(f"prerelease={'true' if prerelease else 'false'}\n")
    print(
        f"check_release: {tag} may be released"
        f"{' as a pre-release' if prerelease else ''}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
