#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Release libxxh3 from a reviewed commit that passed CI.

Usage:
  tools/release.py prepare [--dry-run] [--date YYYY-MM-DD] [--force]
                           [--remote NAME] [--trailer TRAILER]... VERSION
  tools/release.py finish [--dry-run] [--remote NAME]
                          [--workflows-reviewed] VERSION

VERSION has no v prefix: X.Y.Z or X.Y.Z-rc.N, such as 1.2.0 or
2.0.0-rc.1 (see tools/version_source.py).

prepare runs on main, or on release/X.Y for a patch of an older line,
with a clean tree that matches the remote branch. VERSION must be newer
than every release tag on that branch, must not be a release candidate
of a version already released, and must be at least the bump that the
Conventional Commits since the last stable release call for. A patch
holds only bug fixes (SemVer 2.0.0, item 6), so Added, Deprecated or
Removed changes in [Unreleased] call for at least a minor version, as
the change types of Keep a Changelog 1.1.0. --force accepts a smaller
bump. prepare then:
1. creates the branch chore/release-VERSION;
2. sets VERSION in cmake/Xxh3Version.cmake. For a stable version, it
   also moves the [Unreleased] changes of CHANGELOG.md, everything since
   the last stable release, to a VERSION section dated today (UTC). A
   release candidate leaves the changelog alone: its notes are the
   [Unreleased] section as it stands, so that the stable version which
   follows needs no edit;
3. commits "chore(release): VERSION", signed;
4. pushes the branch and opens its pull request with gh.

finish runs once CI has passed on the head of that pull request. It
checks that:
- the pull request is open, from this repository, and its head is the
  local and pushed release commit;
- the release commit declares VERSION, is signed by a key of
  .github/allowed_signers, and is the only commit on top of the base
  branch, which can therefore be fast-forwarded to it;
- the latest "CI result" check of .github/workflows/ci.yml on that
  exact commit succeeded (tools/github_ci.py);
- the release commit changes nothing under .github/, unless
  --workflows-reviewed says that the workflow changes were reviewed:
  CI on a pull request runs the workflows of the pull request itself;
- the tag vVERSION does not exist, and VERSION still follows the tags.
It then creates the annotated tag vVERSION on the commit, signed, with
the release notes as message, and verifies it against
.github/release_signers. It pushes the base branch and the tag in one
atomic push, which starts the release workflow, and deletes the release
branch. If main moved first, finish refuses: delete the release branch
and run prepare again, so that CI runs on the new commit.

The keys of .github/ are read from the base branch, which was reviewed,
not from the release commit. --dry-run prints what would be done and
changes nothing; prepare --dry-run also prints the changes.
"""

import argparse
import dataclasses
import datetime
import difflib
import json
import pathlib
import re
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from typing import Any, Literal

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog
import github_ci
import signers
import version_source

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = version_source.SOURCE
CHANGELOG = ROOT / "CHANGELOG.md"
REPOSITORY = check_changelog.REPOSITORY
SLUG = github_ci.REPOSITORY
BRANCH_PREFIX = "chore/release-"
BASE_BRANCH = re.compile(r"main|release/(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")
BREAKING = re.compile(
    r"^[a-z]+(\([^()]*\))?!:|^BREAKING[ -]CHANGE: ", re.MULTILINE
)
WORKFLOWS = ".github/"
# The change types that a patch, which holds only bug fixes, cannot carry
# (SemVer 2.0.0, items 6 and 7).
MINOR_CHANGES = ("Added", "Deprecated", "Removed")
DESCRIPTION = (__doc__ or "").partition("\n")[0]

Bump = Literal["major", "minor", "patch"]
# The index, in MAJOR.MINOR.PATCH, of the number that each bump raises.
BUMP_POSITION: dict[Bump, int] = {"major": 0, "minor": 1, "patch": 2}
Version = version_source.Version


class Options(argparse.Namespace):
    """The parsed command line."""

    command: Literal["prepare", "finish"]
    version: str
    date: str
    dry_run: bool
    force: bool
    remote: str
    trailer: list[str]
    workflows_reviewed: bool


class ReleaseError(Exception):
    """A release may not go on; the arguments are the problems."""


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


# Git.


def git_result(
    *arguments: str, stdin: str | None = None
) -> subprocess.CompletedProcess[str]:
    """Run git in the repository; return the completed process."""
    return subprocess.run(
        ["git", *arguments],
        cwd=ROOT,
        input=stdin,
        check=False,
        capture_output=True,
        text=True,
    )


def git(*arguments: str, stdin: str | None = None) -> str:
    """Run git in the repository; return its stripped standard output.

    Exit with git's error output when git fails.
    """
    result = git_result(*arguments, stdin=stdin)
    if result.returncode != 0:
        sys.exit(
            f"release: git {' '.join(arguments)} failed:\n{result.stderr}"
        )
    return result.stdout.strip()


def resolve(reference: str) -> str | None:
    """Return the commit that a reference names, or None."""
    result = git_result("rev-parse", "--verify", "--quiet", reference)
    return result.stdout.strip() if result.returncode == 0 else None


def is_ancestor(ancestor: str, descendant: str) -> bool:
    """Tell whether ancestor is reachable from descendant."""
    result = git_result("merge-base", "--is-ancestor", ancestor, descendant)
    return result.returncode == 0


def show(revision: str, path: str) -> str | None:
    """Return the text of a file at a revision, or None if it is absent."""
    result = git_result("show", f"{revision}:{path}")
    return result.stdout if result.returncode == 0 else None


def remote_branch_exists(remote: str, branch: str) -> bool:
    """Tell whether the remote has the branch, asking the remote."""
    return bool(git("ls-remote", "--heads", remote, f"refs/heads/{branch}"))


# Versions and tags.


def release_tags(merged: str | None = None) -> list[Version]:
    """Return the versions of the release tags, oldest first.

    With merged, only the tags reachable from that revision count.
    """
    arguments = ["tag", "--list", "v[0-9]*"]
    if merged is not None:
        arguments += ["--merged", merged]
    versions = [
        version_source.parse(name.removeprefix("v"))
        for name in git(*arguments).split()
    ]
    return sorted(
        (version for version in versions if version is not None),
        key=lambda version: check_changelog.version_key(version.text),
    )


def required_bump(since: str | None, until: str) -> Bump:
    """Return the smallest bump that the commits since a tag call for."""
    revision_range = f"{since}..{until}" if since else until
    messages = git("log", "--format=%B%x00", revision_range).split("\0")
    bump: Bump = "patch"
    for raw in messages:
        message = raw.strip()
        if BREAKING.search(message):
            return "major"
        if re.match(r"feat(\([^()]*\))?:", message):
            bump = "minor"
    return bump


def check_bump(old: Version, new: Version, bump: Bump) -> str | None:
    """Return a problem when new is a smaller bump of old than bump.

    old is the last stable release. Before 1.0.0, a breaking change
    calls for a minor bump.
    """
    old_core = (old.major, old.minor, old.patch)
    new_core = (new.major, new.minor, new.patch)
    if old.major == 0 and bump == "major":
        bump = "minor"
    position = BUMP_POSITION[bump]
    if new_core[: position + 1] == old_core[: position + 1]:
        return f"the commits since v{old.text} call for a {bump} bump"
    return None


def order_problems(version: Version, revision: str) -> list[str]:
    """Return the problems of version against the existing release tags.

    The tag must not exist; a release candidate must not follow the
    release of its version; and the version must be newer than every
    release tag reachable from revision.
    """
    every = {tag.text for tag in release_tags()}
    if version.text in every:
        return [f"tag v{version.text} already exists"]
    if version.prerelease and version.core in every:
        return [
            (
                f"v{version.core} is released; a release candidate of it "
                "would come after it"
            )
        ]
    reachable = release_tags(revision)
    key = check_changelog.version_key
    if reachable and key(version.text) <= key(reachable[-1].text):
        return [f"{version.text} is not newer than {reachable[-1].text}"]
    return []


def notes_bump(changelog: str) -> tuple[Bump, list[str]]:
    """Return the smallest bump that the [Unreleased] changes call for.

    Also return the change types that call for more than a patch.
    """
    body = check_changelog.notes(changelog, check_changelog.UNRELEASED)
    prefix = check_changelog.CHANGE_TYPE_PREFIX
    types = [
        line.removeprefix(prefix)
        for line in (body or "").splitlines()
        if line.startswith(prefix)
        and line.removeprefix(prefix) in MINOR_CHANGES
    ]
    return ("minor" if types else "patch"), types


def bump_problems(version: Version, revision: str) -> list[str]:
    """Return the problems of a smaller bump than required."""
    stable = [tag for tag in release_tags(revision) if not tag.prerelease]
    if not stable:
        return []
    last = stable[-1]
    problems = []
    problem = check_bump(
        last, version, required_bump(f"v{last.text}", revision)
    )
    if problem:
        problems.append(f"{problem} (--force to override)")
    bump, types = notes_bump(show(revision, "CHANGELOG.md") or "")
    if types and check_bump(last, version, bump):
        headings = ", ".join(f"### {name}" for name in types)
        problems.append(
            f"the [Unreleased] changes call for a {bump} bump: {headings} "
            "(--force to override)"
        )
    return problems


# Release files.


def set_version(text: str, version: Version) -> str:
    """Return the text of the version source, set to version."""
    try:
        return version_source.replace(text, version)
    except version_source.SourceError as error:
        raise ReleaseError(str(error)) from None


def roll_changelog(text: str, version: str, date: str) -> str:
    """Move the [Unreleased] changes to a new release section.

    The new section links to the comparison with the release below it,
    the last stable release, since release candidates add no section.
    """
    match = re.search(
        r"^## \[Unreleased\]\n(.*?)(?=^## \[|^\[)",
        text,
        re.MULTILINE | re.DOTALL,
    )
    if match is None or "### " not in match.group(1):
        raise ReleaseError("CHANGELOG.md has no [Unreleased] changes")
    previous = check_changelog.RELEASE.search(text)
    changes = match.group(1).strip("\n")
    section = f"## [{version}] - {date}\n\n{changes}\n\n"
    text = (
        text[: match.start()]
        + f"## [Unreleased]\n\n{section}"
        + text[match.end() :]
    )
    if previous:
        link = (
            f"[{version}]: {REPOSITORY}/compare/"
            f"v{previous.group(1)}...v{version}"
        )
    else:
        link = f"[{version}]: {REPOSITORY}/releases/tag/v{version}"
    text, count = re.subn(
        r"^\[unreleased\]: \S+$",
        f"[unreleased]: {REPOSITORY}/compare/v{version}...HEAD\n{link}",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if count != 1:
        raise ReleaseError("the [unreleased] link is missing")
    return text


def release_notes(changelog: str, version: Version) -> str:
    """Return the notes of version from the changelog of its commit."""
    label = check_changelog.UNRELEASED if version.prerelease else version.text
    if not check_changelog.has_changes(changelog, label):
        raise ReleaseError(f"CHANGELOG.md has no [{label}] changes")
    notes = check_changelog.notes(changelog, label)
    assert notes is not None  # noqa: S101 - has_changes found the section
    return notes


def release_changes(version: Version, date: str) -> list[Change]:
    """Return the changes of the release files for version."""
    try:
        old_source = SOURCE.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ReleaseError(f"{version_source.NAME} is missing") from None
    changes = [Change(SOURCE, old_source, set_version(old_source, version))]
    if not version.prerelease:
        old = CHANGELOG.read_text(encoding="utf-8")
        changes.append(
            Change(CHANGELOG, old, roll_changelog(old, version.text, date))
        )
    return changes


# GitHub.


def gh(*arguments: str, stdin: str | None = None) -> str:
    """Run gh; return its stripped standard output, or exit on failure."""
    result = subprocess.run(
        ["gh", *arguments],
        cwd=ROOT,
        input=stdin,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        sys.exit(
            f"release: gh {' '.join(arguments[:2])} failed:\n"
            f"{result.stderr.strip()}"
        )
    return result.stdout.strip()


def pull_request(branch: str) -> dict[str, Any]:
    """Return the fields of the pull request of a branch."""
    fields = (
        "number,state,url,headRefName,headRefOid,baseRefName,isCrossRepository"
    )
    answer = gh("pr", "view", branch, "--repo", SLUG, "--json", fields)
    try:
        pr: dict[str, Any] = json.loads(answer)
    except json.JSONDecodeError:
        sys.exit(f"release: gh pr view {branch} returned no JSON")
    return pr


def pull_request_body(version: Version, base: str, notes: str) -> str:
    """Return the description of the release pull request."""
    kind = "release candidate" if version.prerelease else "release"
    return (
        f"Prepares the {kind} {version.text} of libxxh3.\n\n"
        f"## Release notes\n\n{notes}\n"
        "## How this pull request is released\n\n"
        f"`tools/release.py prepare {version.text}` opened it. Once "
        "`CI result` has passed on its head commit, "
        f"`tools/release.py finish {version.text}` fast-forwards `{base}` "
        f"to that commit and pushes the signed tag `v{version.text}`. The "
        "release workflow then builds, checks and publishes the release "
        "(see doc/branching_and_release.md).\n"
    )


# prepare.


def base_problems(remote: str) -> tuple[str, list[str]]:
    """Return the base branch and the problems of releasing from it."""
    problems = []
    if git("status", "--porcelain", "--untracked-files=no"):
        problems.append("commit or stash the changes first")
    base = git("rev-parse", "--abbrev-ref", "HEAD")
    if BASE_BRANCH.fullmatch(base) is None:
        problems.append(f"on {base}; release from main or release/X.Y")
        return base, problems
    pushed = resolve(f"refs/remotes/{remote}/{base}")
    if pushed is None:
        problems.append(f"{remote} has no branch {base}")
    elif pushed != resolve("HEAD"):
        problems.append(
            f"{base} differs from {remote}/{base}; release what was pushed "
            f"and reviewed (git merge --ff-only {remote}/{base})"
        )
    return base, problems


def prepare_problems(
    version: Version, remote: str, *, force: bool
) -> tuple[str, list[str]]:
    """Return the base branch and the problems of preparing version."""
    base, problems = base_problems(remote)
    branch = BRANCH_PREFIX + version.text
    if resolve(f"refs/heads/{branch}") or remote_branch_exists(remote, branch):
        problems.append(
            f"the branch {branch} exists; to start over, delete it here "
            f"and on {remote}"
        )
    problems += order_problems(version, "HEAD")
    if not force:
        problems += bump_problems(version, "HEAD")
    return base, problems


def prepare(options: Options, version: Version) -> int:
    """Create, push and propose the release commit of version."""
    git("fetch", "--quiet", "--tags", options.remote)
    base, problems = prepare_problems(
        version, options.remote, force=options.force
    )
    if problems:
        raise ReleaseError(*problems)
    changes = release_changes(version, options.date)
    changelog = next(
        (change.new for change in changes if change.path == CHANGELOG),
        CHANGELOG.read_text(encoding="utf-8"),
    )
    invalid = check_changelog.check(
        changelog, None if version.prerelease else version.text
    )
    if invalid:
        raise ReleaseError("the new changelog is invalid:", *invalid)
    notes = release_notes(changelog, version)
    branch = BRANCH_PREFIX + version.text
    title = f"chore(release): {version.text}"
    body = pull_request_body(version, base, notes)
    if options.dry_run:
        for change in changes:
            sys.stdout.writelines(change.diff())
        print(f"\nBranch {branch}, commit and pull request {title!r}:")
        print(body, end="")
        return 0

    git("switch", "--quiet", "--create", branch)
    for change in changes:
        change.path.write_text(change.new, encoding="utf-8")
    git("add", "--", *(str(change.path) for change in changes))
    trailers = [
        item for value in options.trailer for item in ("--trailer", value)
    ]
    git("commit", "--quiet", "--gpg-sign", "--message", title, *trailers)
    git("push", "--quiet", "--set-upstream", options.remote, branch)
    url = gh(
        "pr", "create", "--repo", SLUG, "--base", base, "--head", branch,
        "--title", title, "--body-file", "-", stdin=body,
    )  # fmt: skip
    print(
        f"Pushed the release commit {resolve('HEAD')} on {branch} and "
        f"opened {url}.\nOnce CI result has passed on it, run:\n"
        f"  tools/release.py finish {version.text}"
    )
    return 0


# finish.


@dataclasses.dataclass(frozen=True)
class Keys:
    """The key files of the base branch, copied to a directory."""

    directory: pathlib.Path

    @classmethod
    def copy(cls, revision: str, directory: pathlib.Path) -> "Keys":
        """Copy the key files of a revision; raise if one is missing."""
        missing = []
        for name in (signers.ALLOWED, signers.RELEASE, signers.REVOKED):
            text = show(revision, name.as_posix())
            if text is None:
                missing.append(f"{revision} has no {name}")
                continue
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        if missing:
            raise ReleaseError(*missing)
        return cls(directory)

    def verify(
        self, kind: signers.ObjectKind, revision: str, trusted: pathlib.Path
    ) -> str | None:
        """Check a signature against the trusted keys of the base branch."""
        return signers.verify(
            kind,
            revision,
            self.directory / trusted,
            self.directory / signers.REVOKED,
        )


def pull_request_problems(
    pr: dict[str, Any], branch: str, commit: str
) -> list[str]:
    """Return the problems of the release pull request."""
    problems = []
    if pr.get("state") != "OPEN":
        problems.append(f"the pull request of {branch} is {pr.get('state')}")
    if pr.get("isCrossRepository") is not False:
        problems.append(f"the pull request of {branch} is from a fork")
    if pr.get("headRefName") != branch or pr.get("headRefOid") != commit:
        problems.append(
            f"the head of the pull request is {pr.get('headRefOid')}, "
            f"not the release commit {commit}"
        )
    if BASE_BRANCH.fullmatch(str(pr.get("baseRefName"))) is None:
        problems.append(
            f"the pull request targets {pr.get('baseRefName')}, "
            "not main or release/X.Y"
        )
    return problems


def history_problems(commit: str, base: str, *, reviewed: bool) -> list[str]:
    """Return the problems of the commits between base and commit."""
    if not is_ancestor(base, commit):
        return [
            (
                f"{base} moved since the release commit; delete the release "
                "branch, here and on the remote, and run prepare again: CI "
                "must pass on the new commit"
            )
        ]
    commits = git("rev-list", f"{base}..{commit}").split()
    if commits != [commit]:
        return [
            (
                f"the release branch holds {len(commits)} commits on top "
                f"of {base}; it must hold only the release commit"
            )
        ]
    changed = git("diff", "--name-only", base, commit).split()
    workflows = [name for name in changed if name.startswith(WORKFLOWS)]
    if workflows and not reviewed:
        return [
            (
                f"the release commit changes {', '.join(workflows)}: CI ran "
                "the workflows of the pull request itself; review them, "
                "then give --workflows-reviewed"
            )
        ]
    return []


def commit_problems(commit: str, version: Version, keys: Keys) -> list[str]:
    """Return the problems of the release commit itself."""
    problems = []
    subject = git("log", "-1", "--format=%s", commit)
    if subject != f"chore(release): {version.text}":
        problems.append(f"the release commit is {subject!r}")
    text = show(commit, version_source.NAME) or ""
    try:
        declared = version_source.declared(text)
    except version_source.SourceError as error:
        declared = str(error)
    if declared != version.text:
        problems.append(
            f"the release commit declares {declared}, not {version.text}"
        )
    problem = keys.verify("commit", commit, signers.ALLOWED)
    if problem:
        problems.append(problem)
    return problems


def finish_problems(
    options: Options,
    version: Version,
    commit: str,
    pr: dict[str, Any],
    keys: Keys,
) -> list[str]:
    """Return the problems of finishing version."""
    branch = BRANCH_PREFIX + version.text
    problems = []
    if git("status", "--porcelain", "--untracked-files=no"):
        problems.append("commit or stash the changes first")
    if resolve(f"refs/remotes/{options.remote}/{branch}") != commit:
        problems.append(f"{branch} differs from {options.remote}/{branch}")
    problems += pull_request_problems(pr, branch, commit)
    base = f"refs/remotes/{options.remote}/{pr.get('baseRefName')}"
    problems += commit_problems(commit, version, keys)
    problems += history_problems(
        commit, base, reviewed=options.workflows_reviewed
    )
    problems += order_problems(version, commit)
    try:
        problem = github_ci.ci_problem(commit)
    except github_ci.GitHubError as error:
        problem = str(error)
    if problem:
        problems.append(problem)
    return problems


def tag(version: Version, commit: str, notes: str, keys: Keys) -> str:
    """Create the signed tag of version on commit, and verify it.

    A tag whose signature does not verify against the release signers
    is deleted before anyone saw it: it was never pushed.
    """
    name = f"v{version.text}"
    git(
        "tag", "--sign", "--cleanup=verbatim", "--file=-", name, commit,
        stdin=f"libxxh3 {version.text}\n\n{notes}",
    )  # fmt: skip
    problem = keys.verify("tag", name, signers.RELEASE)
    if problem:
        git("tag", "--delete", name)
        raise ReleaseError(problem)
    return name


def commit_notes(commit: str, version: Version) -> tuple[str, list[str]]:
    """Return the release notes from the changelog of the release commit.

    The changelog must be valid there; the problems say why it is not.
    """
    changelog = show(commit, "CHANGELOG.md") or ""
    latest = None if version.prerelease else version.text
    problems = [
        f"CHANGELOG.md of the release commit: {problem}"
        for problem in check_changelog.check(changelog, latest)
    ]
    try:
        return release_notes(changelog, version), problems
    except ReleaseError as error:
        return "", [*problems, *error.args]


def push(remote: str, branch_update: str, name: str) -> None:
    """Push the base branch and the tag together, or neither.

    When the remote refuses, nothing was pushed, so the local tag is
    deleted: a later run creates it again.
    """
    result = git_result(
        "push", "--quiet", "--atomic", remote, branch_update,
        f"refs/tags/{name}",
    )  # fmt: skip
    if result.returncode != 0:
        git("tag", "--delete", name)
        raise ReleaseError(
            f"{remote} refused the push; nothing was published:\n"
            f"{result.stderr.strip()}"
        )


def clean_up(remote: str, base: str, branch: str, commit: str) -> None:
    """Move the local base branch to commit; delete the release branch."""
    if git("rev-parse", "--abbrev-ref", "HEAD") in {base, branch}:
        git("switch", "--quiet", base)
        git("merge", "--quiet", "--ff-only", commit)
    else:
        local = resolve(f"refs/heads/{base}")
        if local is not None and is_ancestor(local, commit):
            git("update-ref", f"refs/heads/{base}", commit, local)
    git("branch", "--quiet", "--delete", branch)
    git("push", "--quiet", remote, "--delete", branch)


def finish(options: Options, version: Version) -> int:
    """Tag the release commit that passed CI; push it with its branch."""
    git("fetch", "--quiet", "--tags", options.remote)
    branch = BRANCH_PREFIX + version.text
    commit = resolve(f"refs/heads/{branch}")
    if commit is None:
        raise ReleaseError(f"no branch {branch} here; run prepare first")
    pr = pull_request(branch)
    base = str(pr.get("baseRefName"))
    if BASE_BRANCH.fullmatch(base) is None:
        raise ReleaseError(*pull_request_problems(pr, branch, commit))
    with tempfile.TemporaryDirectory() as directory:
        keys = Keys.copy(
            f"refs/remotes/{options.remote}/{base}", pathlib.Path(directory)
        )
        problems = finish_problems(options, version, commit, pr, keys)
        notes, notes_problems = commit_notes(commit, version)
        if problems or notes_problems:
            raise ReleaseError(*problems, *notes_problems)
        if options.dry_run:
            print(
                f"Would tag {commit} as v{version.text}, push it to "
                f"{options.remote}/{base} with the tag, and delete "
                f"{branch}. Tag message:\nlibxxh3 {version.text}\n\n{notes}",
                end="",
            )
            return 0
        name = tag(version, commit, notes, keys)
    push(options.remote, f"{commit}:refs/heads/{base}", name)
    clean_up(options.remote, base, branch, commit)
    print(
        f"Released {name}: {options.remote}/{base} is at {commit}, which "
        f"holds the signed tag {name}, and {pr.get('url')} is merged. The "
        "release workflow now builds, checks and publishes it."
    )
    return 0


# Command line.


def parse_arguments(arguments: Sequence[str] | None = None) -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser(
        "prepare", help="open the release pull request"
    )
    finish_parser = commands.add_parser(
        "finish", help="tag and push the release commit that passed CI"
    )
    for command in (prepare_parser, finish_parser):
        command.add_argument("version")
        command.add_argument("--dry-run", action="store_true")
        command.add_argument("--remote", default="origin")
    prepare_parser.add_argument(
        "--date",
        default=datetime.datetime.now(datetime.UTC).date().isoformat(),
    )
    prepare_parser.add_argument(
        "--force",
        action="store_true",
        help="accept a smaller bump than the commits ask",
    )
    prepare_parser.add_argument(
        "--trailer",
        action="append",
        default=[],
        help="trailer for the release commit, such as "
        "'Co-Authored-By: Name <address>'",
    )
    finish_parser.add_argument(
        "--workflows-reviewed",
        action="store_true",
        help="the release commit changes .github/, and that was reviewed",
    )
    options = parser.parse_args(arguments, namespace=Options())
    if version_source.parse(options.version) is None:
        parser.error(
            f"{options.version} is not a version X.Y.Z or X.Y.Z-rc.N "
            "(see tools/version_source.py)"
        )
    return options


def main() -> int:
    """Run the command given on the command line; return 0 or 1."""
    options = parse_arguments()
    version = version_source.parse(options.version)
    assert version is not None  # noqa: S101 - parse_arguments checked it
    command = prepare if options.command == "prepare" else finish
    try:
        return command(options, version)
    except ReleaseError as error:
        for problem in error.args:
            print(f"release: {problem}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
