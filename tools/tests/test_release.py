# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/release.py prepare and finish, one rule at a time.

Caller: the maintainer, as doc/branching_and_release.md describes:
tools/release.py prepare X.Y.Z opens the release pull request; once CI
has passed on it, tools/release.py finish X.Y.Z tags it and pushes. The
repository has a bare origin and a simulated GitHub (the github fixture),
and signs with a throwaway key. test_release_scenarios.py runs whole
release sequences.
"""

import datetime
import os
import pathlib

import pytest

import release
import version_source
from tests.support import (
    REPOSITORY,
    FakeGitHub,
    Key,
    Repo,
    add_origin,
    changelog,
    create_project,
    lines,
    signer_line,
)
from tests.support import version_source as source_text

UNRELEASED = "### Fixed\n\n- A short input is handled."
NOTES = "### Fixed\n\n- A short input is handled.\n"
SOURCE = "cmake/Xxh3Version.cmake"
BRANCH = "chore/release-1.0.1"
URL = "https://github.com/FredericCJ/libxxh3/pull/1"


@pytest.fixture
def project(
    tmp_path: pathlib.Path, maintainer: Key, github: FakeGitHub
) -> Repo:
    """Version 1.0.0 is tagged and pushed; a fix waits under [Unreleased]."""
    del github
    repo = create_project(tmp_path / "repo", maintainer)
    repo.tag("v1.0.0", "libxxh3 1.0.0", key=maintainer)
    repo.write(
        "CHANGELOG.md", changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    )
    repo.commit("fix(core): handle a short input", key=maintainer)
    add_origin(repo, tmp_path / "origin.git")
    return repo


def state(repo: Repo) -> tuple[str, ...]:
    """Everything that prepare or finish may change, here and on origin."""
    return (
        repo.git("rev-parse", "HEAD"),
        repo.git("for-each-ref"),
        repo.git("status", "--porcelain"),
        repo.git("ls-remote", "origin"),
        repo.read("CHANGELOG.md") + repo.read(SOURCE),
    )


def run(repo: Repo, *arguments: str) -> tuple[int, str, str]:
    """Run tools/release.py; return its status and outputs."""
    result = repo.tool("release.py", *arguments)
    return result.returncode, result.stdout, result.stderr


def prepare(repo: Repo, *arguments: str) -> tuple[int, str, str]:
    """Run prepare, dated 2026-03-01."""
    return run(repo, "prepare", "--date", "2026-03-01", *arguments)


def refused(repo: Repo, *arguments: str) -> list[str]:
    """Run a command that must refuse; return its problems.

    Nothing may change, here or on origin.
    """
    before = state(repo)
    status, stdout, stderr = run(repo, *arguments)
    assert (status, stdout) == (1, ""), stderr
    assert state(repo) == before
    return lines(stderr)


def open_pull_request(github: FakeGitHub, branch: str, commit: str) -> None:
    """Record the pull request of a release branch made by hand."""
    state_ = github.load()
    state_["prs"][branch] = {
        "number": 9,
        "state": "OPEN",
        "url": URL,
        "headRefName": branch,
        "headRefOid": commit,
        "baseRefName": "main",
        "isCrossRepository": False,
    }
    github.save(state_)


# Blank context lines of a unified diff hold one space.
DIFF = "\n".join(
    [
        f"--- a/{SOURCE}",
        f"+++ b/{SOURCE}",
        "@@ -2,6 +2,6 @@",
        " # Copyright (c) 2026 FredericCJF",
        " ",
        " # The version of libxxh3.",
        '-set(XXH3_VERSION "1.0.0")',
        '+set(XXH3_VERSION "1.0.1")',
        " ",
        " # The grammar check of the real file follows.",
        "--- a/CHANGELOG.md",
        "+++ b/CHANGELOG.md",
        "@@ -3,6 +3,8 @@",
        " All notable changes are documented in this file.",
        " ",
        " ## [Unreleased]",
        "+",
        "+## [1.0.1] - 2026-03-01",
        " ",
        " ### Fixed",
        " ",
        "@@ -14,5 +16,6 @@",
        " ",
        " - The features of 1.0.0.",
        " ",
        f"-[unreleased]: {REPOSITORY}/compare/v1.0.0...HEAD",
        f"+[unreleased]: {REPOSITORY}/compare/v1.0.1...HEAD",
        f"+[1.0.1]: {REPOSITORY}/compare/v1.0.0...v1.0.1",
        f" [1.0.0]: {REPOSITORY}/releases/tag/v1.0.0",
        "",
    ]
)


def body(version: str, notes: str = NOTES, kind: str = "release") -> str:
    """The description of the pull request that prepare opens."""
    return (
        f"Prepares the {kind} {version} of libxxh3.\n\n"
        f"## Release notes\n\n{notes}\n"
        "## How this pull request is released\n\n"
        f"`tools/release.py prepare {version}` opened it. Once `CI result` "
        f"has passed on its head commit, `tools/release.py finish {version}` "
        "fast-forwards `main` to that commit and pushes the signed tag "
        f"`v{version}`. The release workflow then builds, checks and "
        "publishes the release (see doc/branching_and_release.md).\n"
    )


# prepare.


def test_prepare_dry_run(project: Repo, github: FakeGitHub) -> None:
    before = state(project)
    assert prepare(project, "--dry-run", "1.0.1") == (
        0,
        DIFF + f"\nBranch {BRANCH}, commit and pull request "
        "'chore(release): 1.0.1':\n" + body("1.0.1"),
        "",
    )
    assert state(project) == before
    assert github.calls() == []


def test_prepare_opens_the_pull_request(
    project: Repo, github: FakeGitHub
) -> None:
    base = project.git("rev-parse", "HEAD").strip()
    status, stdout, stderr = prepare(
        project,
        "--trailer",
        "Co-Authored-By: Someone <someone@example.com>",
        "1.0.1",
    )
    assert (status, stderr) == (0, "")
    commit = project.git("rev-parse", "HEAD").strip()
    assert stdout == (
        f"Pushed the release commit {commit} on {BRANCH} and opened {URL}.\n"
        "Once CI result has passed on it, run:\n"
        "  tools/release.py finish 1.0.1\n"
    )
    assert project.git("rev-parse", "--abbrev-ref", "HEAD") == f"{BRANCH}\n"
    assert project.git("rev-parse", "HEAD~1").strip() == base
    assert project.git("log", "-1", "--format=%B") == (
        "chore(release): 1.0.1\n\n"
        "Co-Authored-By: Someone <someone@example.com>\n\n"
    )
    assert project.git("status", "--porcelain") == ""
    assert project.read(SOURCE) == source_text("1.0.1")
    expected = changelog([("1.0.1", "2026-03-01"), ("1.0.0", "2026-01-01")])
    assert project.read("CHANGELOG.md") == expected.replace(
        "### Added\n\n- The features of 1.0.1.", UNRELEASED
    )
    assert project.git("ls-remote", "origin", BRANCH).split()[0] == commit
    signatures = project.tool(
        "check_commits.py", "--signatures", "v1.0.0..HEAD"
    )
    assert signatures.returncode == 0, signatures.stderr
    assert project.git("tag", "--list") == "v1.0.0\n"
    pr = github.pr(BRANCH)
    assert (pr["baseRefName"], pr["headRefOid"], pr["title"]) == (
        "main",
        commit,
        "chore(release): 1.0.1",
    )
    assert pr["body"] == body("1.0.1")
    assert github.calls() == [
        [
            "pr", "create", "--repo", "FredericCJ/libxxh3", "--base", "main",
            "--head", BRANCH, "--title", "chore(release): 1.0.1",
            "--body-file", "-",
        ]
    ]  # fmt: skip


def test_prepare_release_candidate_leaves_the_changelog(
    project: Repo, github: FakeGitHub
) -> None:
    before = project.read("CHANGELOG.md")
    assert prepare(project, "1.0.1-rc.1")[0] == 0
    assert project.read("CHANGELOG.md") == before
    assert project.read(SOURCE) == source_text("1.0.1-rc.1")
    assert project.git("show", "--name-only", "--format=", "HEAD") == (
        f"{SOURCE}\n"
    )
    pr = github.pr("chore/release-1.0.1-rc.1")
    assert pr["body"] == body("1.0.1-rc.1", kind="release candidate")


def test_first_release(
    tmp_path: pathlib.Path, maintainer: Key, github: FakeGitHub
) -> None:
    del github
    repo = create_project(
        tmp_path / "repo", maintainer, releases=(), unreleased=UNRELEASED
    )
    repo.commit("feat!: start over", key=maintainer)
    add_origin(repo, tmp_path / "origin.git")
    assert prepare(repo, "1.0.0")[0] == 0
    assert repo.read("CHANGELOG.md").endswith(
        f"[unreleased]: {REPOSITORY}/compare/v1.0.0...HEAD\n"
        f"[1.0.0]: {REPOSITORY}/releases/tag/v1.0.0\n"
    )


def test_default_date_is_today_in_utc(project: Repo) -> None:
    before = datetime.datetime.now(datetime.UTC).date().isoformat()
    status, stdout, _ = run(project, "prepare", "--dry-run", "1.0.1")
    after = datetime.datetime.now(datetime.UTC).date().isoformat()
    assert status == 0
    assert (
        f"+## [1.0.1] - {before}\n" in stdout
        or f"+## [1.0.1] - {after}\n" in stdout
    )


@pytest.mark.parametrize(
    ("message", "version", "problem"),
    [
        ("fix: x", "1.0.1", None),
        ("fix: x", "1.1.0", None),
        ("fix: x", "2.0.0", None),
        ("fix: x", "1.0.1-rc.1", None),
        ("feat: x", "1.1.0", None),
        ("feat(api): x", "1.1.0-rc.1", None),
        ("feat: x", "1.0.1", "minor"),
        ("feat(api): x", "1.0.1-rc.1", "minor"),
        ("feat!: x", "1.1.0", "major"),
        ("fix(core)!: x", "1.0.1", "major"),
        ("fix: x\n\nBREAKING CHANGE: y", "1.1.0", "major"),
        ("fix: x\n\nBREAKING-CHANGE: y", "1.1.0", "major"),
        ("feat!: x", "2.0.0", None),
        ("docs: feat: x", "1.0.1", None),
    ],
)
def test_bump_follows_the_commits(
    project: Repo,
    maintainer: Key,
    message: str,
    version: str,
    problem: str | None,
) -> None:
    project.commit(message, key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    arguments = ("prepare", "--dry-run", version)
    if problem is None:
        assert run(project, *arguments)[0] == 0
        return
    assert refused(project, *arguments) == [
        (
            f"release: the commits since v1.0.0 call for a {problem} bump "
            "(--force to override)"
        )
    ]
    assert run(project, "prepare", "--dry-run", "--force", version)[0] == 0


@pytest.mark.parametrize(
    ("unreleased", "version", "problem"),
    [
        ("### Added\n\n- x", "1.0.1", "### Added"),
        ("### Added\n\n- x", "1.0.1-rc.1", "### Added"),
        ("### Deprecated\n\n- x", "1.0.1", "### Deprecated"),
        (
            "### Added\n\n- x\n\n### Removed\n\n- y",
            "1.0.1",
            "### Added, ### Removed",
        ),
        ("### Added\n\n- x", "1.1.0", None),
        ("### Added\n\n- x", "1.1.0-rc.1", None),
        ("### Removed\n\n- x", "2.0.0", None),
        ("### Changed\n\n- x\n\n### Security\n\n- y", "1.0.1", None),
    ],
)
def test_bump_follows_the_changes(
    project: Repo,
    maintainer: Key,
    unreleased: str,
    version: str,
    problem: str | None,
) -> None:
    # A patch holds only bug fixes (SemVer 2.0.0, item 6).
    project.write(
        "CHANGELOG.md", changelog([("1.0.0", "2026-01-01")], unreleased)
    )
    project.commit("docs: describe the changes", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    arguments = ("prepare", "--dry-run", version)
    if problem is None:
        assert run(project, *arguments)[0] == 0
        return
    assert refused(project, *arguments) == [
        (
            "release: the [Unreleased] changes call for a minor bump: "
            f"{problem} (--force to override)"
        )
    ]
    assert run(project, "prepare", "--dry-run", "--force", version)[0] == 0


def test_bump_reports_the_commits_and_the_changes(
    project: Repo, maintainer: Key
) -> None:
    project.write(
        "CHANGELOG.md",
        changelog([("1.0.0", "2026-01-01")], "### Added\n\n- x"),
    )
    project.commit("feat: add a thing", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "prepare", "--dry-run", "1.0.1") == [
        (
            "release: the commits since v1.0.0 call for a minor bump "
            "(--force to override)"
        ),
        (
            "release: the [Unreleased] changes call for a minor bump: "
            "### Added (--force to override)"
        ),
    ]


def test_bump_counts_from_the_last_stable_release(
    project: Repo, maintainer: Key
) -> None:
    project.commit("feat: x", key=maintainer)
    project.tag("v1.1.0-rc.1", "libxxh3 1.1.0-rc.1", key=maintainer)
    project.commit("fix: y", key=maintainer)
    project.git("push", "--quiet", "origin", "main", "v1.1.0-rc.1")
    assert run(project, "prepare", "--dry-run", "1.1.0-rc.2")[0] == 0
    assert refused(project, "prepare", "--dry-run", "1.0.1") == [
        "release: 1.0.1 is not newer than 1.1.0-rc.1",
        (
            "release: the commits since v1.0.0 call for a minor bump "
            "(--force to override)"
        ),
    ]


def test_breaking_change_before_1_0_needs_a_minor_bump(
    tmp_path: pathlib.Path, maintainer: Key, github: FakeGitHub
) -> None:
    del github
    repo = create_project(
        tmp_path / "repo", maintainer, releases=[("0.1.0", "2026-01-01")]
    )
    repo.tag("v0.1.0", "libxxh3 0.1.0", key=maintainer)
    repo.write(
        "CHANGELOG.md", changelog([("0.1.0", "2026-01-01")], UNRELEASED)
    )
    repo.commit("feat!: break it", key=maintainer)
    add_origin(repo, tmp_path / "origin.git")
    assert refused(repo, "prepare", "--dry-run", "0.1.1") == [
        (
            "release: the commits since v0.1.0 call for a minor bump "
            "(--force to override)"
        )
    ]
    assert run(repo, "prepare", "--dry-run", "0.2.0")[0] == 0


@pytest.mark.parametrize(
    ("version", "problem"),
    [
        ("1.0.0", "tag v1.0.0 already exists"),
        ("0.9.0", "0.9.0 is not newer than 1.0.0"),
        (
            "1.0.0-rc.1",
            (
                "v1.0.0 is released; a release candidate of it would come "
                "after it"
            ),
        ),
    ],
)
def test_version_must_follow_the_tags(
    project: Repo, version: str, problem: str
) -> None:
    assert refused(project, "prepare", "--force", version) == [
        f"release: {problem}"
    ]


def test_a_tag_on_another_branch_counts(
    project: Repo, maintainer: Key
) -> None:
    project.git("switch", "--quiet", "--create", "release/1.0", "v1.0.0")
    project.commit("fix: backport", key=maintainer)
    project.tag("v1.0.1", "libxxh3 1.0.1", key=maintainer)
    project.git("switch", "--quiet", "main")
    assert refused(project, "prepare", "1.0.1") == [
        "release: tag v1.0.1 already exists"
    ]


@pytest.mark.parametrize(
    "version",
    [
        "1.0",
        "v1.0.1",
        "1.0.1+build",
        "01.0.0",
        "1.0.1-beta.1",
        "1.0.1-rc.0",
        "1.0.1-rc.01",
        "1.100.0",
    ],
)
@pytest.mark.parametrize("command", ["prepare", "finish"])
def test_version_must_follow_the_grammar(
    project: Repo, command: str, version: str
) -> None:
    status, stdout, stderr = run(project, command, version)
    assert (status, stdout) == (2, "")
    assert stderr.startswith("usage: release.py")
    assert stderr.endswith(
        f"error: {version} is not a version X.Y.Z or X.Y.Z-rc.N "
        "(see tools/version_source.py)\n"
    )


@pytest.mark.parametrize("arguments", [[], ["1.0.1"], ["publish", "1.0.1"]])
def test_command_is_required(project: Repo, arguments: list[str]) -> None:
    status, stdout, stderr = run(project, *arguments)
    assert (status, stdout) == (2, "")
    assert stderr.startswith("usage: release.py")


def test_tree_must_be_clean(project: Repo) -> None:
    project.write("untracked.txt", "fine\n")
    assert run(project, "prepare", "--dry-run", "1.0.1")[0] == 0
    project.write(SOURCE, source_text() + "\n")
    assert refused(project, "prepare", "1.0.1") == [
        "release: commit or stash the changes first"
    ]


def test_staged_changes_also_count(project: Repo) -> None:
    project.write("new.txt", "staged\n")
    project.git("add", "new.txt")
    assert refused(project, "prepare", "1.0.1") == [
        "release: commit or stash the changes first"
    ]


def test_tools_leave_the_tree_clean(project: Repo) -> None:
    """Importing the sibling modules writes nothing into the repository."""
    assert run(project, "--help")[0] == 0
    assert project.git("status", "--porcelain", "--ignored") == ""


@pytest.mark.parametrize(
    ("branch", "allowed"),
    [
        ("release/1.0", True),
        ("release/10.20", True),
        ("topic", False),
        ("release/1.0.1", False),
        ("release/1", False),
        ("release/01.0", False),
        ("mainline", False),
    ],
)
def test_base_must_be_main_or_a_release_branch(
    project: Repo, branch: str, *, allowed: bool
) -> None:
    project.git("switch", "--quiet", "--create", branch)
    project.git("push", "--quiet", "origin", branch)
    if allowed:
        assert run(project, "prepare", "--dry-run", "1.0.1")[0] == 0
    else:
        assert refused(project, "prepare", "1.0.1") == [
            f"release: on {branch}; release from main or release/X.Y"
        ]


def test_detached_head(project: Repo) -> None:
    project.git("switch", "--quiet", "--detach")
    assert refused(project, "prepare", "1.0.1") == [
        "release: on HEAD; release from main or release/X.Y"
    ]


def test_base_must_be_what_was_pushed(project: Repo, maintainer: Key) -> None:
    project.commit("fix: not pushed", key=maintainer)
    assert refused(project, "prepare", "1.0.1") == [
        (
            "release: main differs from origin/main; release what was pushed "
            "and reviewed (git merge --ff-only origin/main)"
        )
    ]


def test_base_must_be_up_to_date(
    project: Repo, maintainer: Key, tmp_path: pathlib.Path
) -> None:
    other = tmp_path / "other"
    project.git("clone", "--quiet", str(tmp_path / "origin.git"), str(other))
    clone = Repo(other)
    for name, value in (("user.name", "Other"), ("user.email", "o@x")):
        clone.git("config", name, value)
    clone.commit("fix: pushed by someone else", key=maintainer)
    clone.git("push", "--quiet", "origin", "main")
    assert lines(prepare(project, "1.0.1")[2]) == [
        (
            "release: main differs from origin/main; release what was pushed "
            "and reviewed (git merge --ff-only origin/main)"
        )
    ]


def test_base_must_exist_on_the_remote(project: Repo) -> None:
    project.git("switch", "--quiet", "--create", "release/1.0")
    assert refused(project, "prepare", "1.0.1") == [
        "release: origin has no branch release/1.0"
    ]


@pytest.mark.parametrize("where", ["here", "origin"])
def test_release_branch_must_not_exist(project: Repo, where: str) -> None:
    if where == "origin":
        project.git("push", "--quiet", "origin", f"HEAD:refs/heads/{BRANCH}")
    else:
        project.git("branch", BRANCH)
    assert refused(project, "prepare", "1.0.1") == [
        (
            f"release: the branch {BRANCH} exists; to start over, delete it "
            "here and on origin"
        )
    ]


def test_every_problem_is_reported(project: Repo, maintainer: Key) -> None:
    project.commit("feat: unpushed", key=maintainer)
    project.write("new.txt", "staged\n")
    project.git("add", "new.txt")
    assert refused(project, "prepare", "1.0.0-rc.1") == [
        "release: commit or stash the changes first",
        (
            "release: main differs from origin/main; release what was pushed "
            "and reviewed (git merge --ff-only origin/main)"
        ),
        (
            "release: v1.0.0 is released; a release candidate of it would "
            "come after it"
        ),
        (
            "release: the commits since v1.0.0 call for a minor bump "
            "(--force to override)"
        ),
    ]


@pytest.mark.parametrize("version", ["1.0.1", "1.0.1-rc.1"])
def test_unreleased_changes_are_required(
    project: Repo, maintainer: Key, version: str
) -> None:
    project.write("CHANGELOG.md", changelog([("1.0.0", "2026-01-01")]))
    project.commit("docs: drop the entry", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "prepare", version) == [
        "release: CHANGELOG.md has no [Unreleased] changes"
    ]


def test_unreleased_text_without_a_change_type(
    project: Repo, maintainer: Key
) -> None:
    project.write(
        "CHANGELOG.md",
        changelog([("1.0.0", "2026-01-01")], "- Not under a heading."),
    )
    project.commit("docs: misplace the entry", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "prepare", "1.0.1") == [
        "release: CHANGELOG.md has no [Unreleased] changes"
    ]


def test_unreleased_link_is_required(project: Repo, maintainer: Key) -> None:
    text = project.read("CHANGELOG.md").replace("[unreleased]:", "[next]:")
    project.write("CHANGELOG.md", text)
    project.commit("docs: break the link", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "prepare", "1.0.1") == [
        "release: the [unreleased] link is missing"
    ]


def test_release_candidate_needs_a_valid_changelog(
    project: Repo, maintainer: Key
) -> None:
    text = project.read("CHANGELOG.md").replace("# Changelog", "# Changes")
    project.write("CHANGELOG.md", text)
    project.commit("docs: rename the changelog", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "prepare", "1.0.1-rc.1") == [
        "release: the new changelog is invalid:",
        "release: 1: the first line must be '# Changelog'",
    ]


def test_new_changelog_must_be_valid(project: Repo) -> None:
    assert refused(
        project, "prepare", "--date", "2025-12-31", "--dry-run", "1.0.1"
    ) == [
        "release: the new changelog is invalid:",
        "release: 13: 1.0.0 is not older than 1.0.1",
    ]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        (
            source_text().replace("XXH3_VERSION", "XXH3_OTHER"),
            f"{SOURCE}: 0 set(XXH3_VERSION ...) lines instead of 1",
        ),
        (
            source_text() + 'set(XXH3_VERSION "1.0.0")\n',
            f"{SOURCE}: 2 set(XXH3_VERSION ...) lines instead of 1",
        ),
        (None, f"{SOURCE} is missing"),
    ],
)
def test_version_source_must_declare_one_version(
    project: Repo, maintainer: Key, text: str | None, problem: str
) -> None:
    if text is None:
        project.git("rm", "--quiet", SOURCE)
    else:
        project.write(SOURCE, text)
    project.commit("build: break the version source", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    before = state(project) if text is not None else None
    status, stdout, stderr = run(project, "prepare", "1.0.1")
    assert (status, stdout, lines(stderr)) == (1, "", [f"release: {problem}"])
    if before is not None:
        assert state(project) == before


def test_git_failure_is_reported(project: Repo) -> None:
    env = dict(os.environ)
    env["GIT_DIR"] = str(project.path / "missing")
    result = project.tool("release.py", "prepare", "1.0.1", env=env)
    assert result.returncode == 1
    assert result.stderr.startswith(
        "release: git fetch --quiet --tags origin failed:\n"
    )


def test_gh_failure_after_the_push_is_reported(
    project: Repo, github: FakeGitHub
) -> None:
    github.break_down()
    status, stdout, stderr = prepare(project, "1.0.1")
    assert (status, stdout) == (1, "")
    assert stderr == (
        "release: gh pr create failed:\ngh: HTTP 502: Bad Gateway\n"
    )
    assert project.git("ls-remote", "origin", BRANCH) != ""


# finish.


@pytest.fixture
def prepared(project: Repo) -> str:
    """The release commit of 1.0.1, pushed, with its pull request."""
    assert prepare(project, "1.0.1")[0] == 0
    return project.git("rev-parse", "HEAD").strip()


def remote_refs(repo: Repo) -> dict[str, str]:
    """Return the commit of every reference of origin, by name."""
    pairs = (
        line.split("\t")
        for line in repo.git("ls-remote", "origin").splitlines()
    )
    return {name: commit for commit, name in pairs}


def test_finish_tags_and_pushes(
    project: Repo, github: FakeGitHub, prepared: str
) -> None:
    github.ci(prepared, "success")
    status, stdout, stderr = run(project, "finish", "1.0.1")
    assert (status, stderr) == (0, "")
    assert stdout == (
        f"Released v1.0.1: origin/main is at {prepared}, which holds the "
        f"signed tag v1.0.1, and {URL} is merged. The release workflow now "
        "builds, checks and publishes it.\n"
    )
    remote = remote_refs(project)
    assert remote["refs/heads/main"] == prepared
    assert remote["refs/tags/v1.0.1^{}"] == prepared
    assert f"refs/heads/{BRANCH}" not in remote
    assert project.git("branch", "--list", BRANCH) == ""
    assert project.git("rev-parse", "--abbrev-ref", "HEAD") == "main\n"
    assert project.git("rev-parse", "main").strip() == prepared
    message = project.git("tag", "--list", "--format=%(contents)", "v1.0.1")
    assert message.startswith(
        f"libxxh3 1.0.1\n\n{NOTES}-----BEGIN SSH SIGNATURE-----\n"
    )
    check = project.tool("check_release.py", "--require-ci", "v1.0.1")
    assert (check.returncode, check.stdout) == (
        0,
        "check_release: v1.0.1 may be released\n",
    ), check.stderr


def test_finish_from_another_branch(
    project: Repo, github: FakeGitHub, prepared: str
) -> None:
    github.ci(prepared, "success")
    project.git("switch", "--quiet", "--create", "elsewhere", "v1.0.0")
    assert run(project, "finish", "1.0.1")[0] == 0
    assert project.git("rev-parse", "--abbrev-ref", "HEAD") == "elsewhere\n"
    assert project.git("rev-parse", "main").strip() == prepared


def test_finish_dry_run(
    project: Repo, github: FakeGitHub, prepared: str
) -> None:
    github.ci(prepared, "success")
    before = state(project)
    assert run(project, "finish", "--dry-run", "1.0.1") == (
        0,
        (
            f"Would tag {prepared} as v1.0.1, push it to origin/main with the "
            f"tag, and delete {BRANCH}. Tag message:\nlibxxh3 1.0.1\n\n{NOTES}"
        ),
        "",
    )
    assert state(project) == before


@pytest.mark.parametrize(
    ("conclusion", "problem"),
    [
        ("failure", "CI result concluded failure on {}: "),
        (None, "CI result is in_progress on {}: "),
        (
            "missing",
            "no CI result check of .github/workflows/ci.yml ran on {}",
        ),
    ],
)
def test_finish_needs_ci_on_the_commit(
    project: Repo,
    github: FakeGitHub,
    prepared: str,
    conclusion: str | None,
    problem: str,
) -> None:
    if conclusion != "missing":
        github.ci(prepared, conclusion)
    problems = refused(project, "finish", "1.0.1")
    assert len(problems) == 1
    assert problems[0].startswith("release: " + problem.format(prepared))


def test_finish_reports_a_github_failure(
    project: Repo, github: FakeGitHub, prepared: str
) -> None:
    del prepared
    github.break_down()
    assert refused(project, "finish", "1.0.1") == [
        "release: gh pr view failed:",
        "gh: HTTP 502: Bad Gateway",
    ]


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"state": "CLOSED"}, f"the pull request of {BRANCH} is CLOSED"),
        ({"state": "MERGED"}, f"the pull request of {BRANCH} is MERGED"),
        (
            {"isCrossRepository": True},
            f"the pull request of {BRANCH} is from a fork",
        ),
        (
            {"headRefOid": "f" * 40},
            (
                f"the head of the pull request is {'f' * 40}, not the release "
                "commit {}"
            ),
        ),
    ],
)
def test_finish_checks_the_pull_request(
    project: Repo,
    github: FakeGitHub,
    prepared: str,
    fields: dict[str, object],
    problem: str,
) -> None:
    github.ci(prepared, "success")
    github.update_pr(BRANCH, **fields)
    assert refused(project, "finish", "1.0.1") == [
        "release: " + problem.format(prepared)
    ]


def test_finish_needs_a_valid_base(
    project: Repo, github: FakeGitHub, prepared: str
) -> None:
    github.ci(prepared, "success")
    github.update_pr(BRANCH, baseRefName="develop")
    assert refused(project, "finish", "1.0.1") == [
        "release: the pull request targets develop, not main or release/X.Y"
    ]


def test_finish_needs_the_pull_request(project: Repo) -> None:
    project.git("branch", BRANCH)
    assert refused(project, "finish", "1.0.1") == [
        "release: gh pr view failed:",
        f'no pull requests found for branch "{BRANCH}"',
    ]


def test_finish_needs_the_local_branch(project: Repo) -> None:
    assert refused(project, "finish", "1.0.1") == [
        f"release: no branch {BRANCH} here; run prepare first"
    ]


def test_finish_needs_the_pushed_commit(
    project: Repo, github: FakeGitHub, maintainer: Key, prepared: str
) -> None:
    github.ci(prepared, "success")
    later = project.commit("docs: not pushed", key=maintainer)
    assert refused(project, "finish", "1.0.1") == [
        f"release: {BRANCH} differs from origin/{BRANCH}",
        (
            f"release: the head of the pull request is {prepared}, not the "
            f"release commit {later}"
        ),
        "release: the release commit is 'docs: not pushed'",
        (
            "release: the release branch holds 2 commits on top of "
            "refs/remotes/origin/main; it must hold only the release commit"
        ),
        (
            "release: no CI result check of .github/workflows/ci.yml ran on "
            f"{later}"
        ),
    ]


def test_finish_refuses_when_the_base_moved(
    project: Repo, github: FakeGitHub, maintainer: Key, prepared: str
) -> None:
    github.ci(prepared, "success")
    project.git("switch", "--quiet", "main")
    project.commit("fix: meanwhile", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "finish", "1.0.1") == [
        (
            "release: refs/remotes/origin/main moved since the release "
            "commit; delete the release branch, here and on the remote, and "
            "run prepare again: CI must pass on the new commit"
        )
    ]


def test_finish_needs_a_reviewed_workflow_change(
    project: Repo, github: FakeGitHub, maintainer: Key
) -> None:
    project.git("switch", "--quiet", "--create", BRANCH)
    project.write(SOURCE, source_text("1.0.1"))
    project.write(
        "CHANGELOG.md",
        release.roll_changelog(
            project.read("CHANGELOG.md"), "1.0.1", "2026-03-01"
        ),
    )
    project.write(".github/workflows/ci.yml", "name: CI\n")
    commit = project.commit("chore(release): 1.0.1", key=maintainer)
    project.git("push", "--quiet", "origin", BRANCH)
    open_pull_request(github, BRANCH, commit)
    github.ci(commit, "success")
    assert refused(project, "finish", "1.0.1") == [
        (
            "release: the release commit changes .github/workflows/ci.yml: CI "
            "ran the workflows of the pull request itself; review them, then "
            "give --workflows-reviewed"
        )
    ]
    assert run(project, "finish", "--workflows-reviewed", "1.0.1")[0] == 0


@pytest.mark.parametrize(
    ("version", "problem"),
    [
        ("1.0.2", "the release commit is 'chore(release): 1.0.1'"),
        ("1.0.1", "the release commit declares 1.0.2, not 1.0.1"),
    ],
)
def test_finish_checks_the_release_commit(
    project: Repo,
    github: FakeGitHub,
    maintainer: Key,
    version: str,
    problem: str,
) -> None:
    branch = f"chore/release-{version}"
    project.git("switch", "--quiet", "--create", branch)
    project.write(SOURCE, source_text("1.0.2"))
    project.write(
        "CHANGELOG.md",
        release.roll_changelog(
            project.read("CHANGELOG.md"), version, "2026-03-01"
        ),
    )
    commit = project.commit("chore(release): 1.0.1", key=maintainer)
    project.git("push", "--quiet", "origin", branch)
    open_pull_request(github, branch, commit)
    github.ci(commit, "success")
    assert refused(project, "finish", version) == [f"release: {problem}"]


def test_finish_needs_a_signed_release_commit(
    project: Repo, github: FakeGitHub, stranger: Key
) -> None:
    project.git("config", "user.signingkey", str(stranger.private))
    assert prepare(project, "1.0.1")[0] == 0
    commit = project.git("rev-parse", "HEAD").strip()
    github.ci(commit, "success")
    problems = refused(project, "finish", "1.0.1")
    assert problems[0].startswith(
        f"release: the signature of {commit} does not verify against "
    )
    assert problems[0].endswith("/.github/allowed_signers:")


def test_finish_refuses_a_tag_that_exists(
    project: Repo, github: FakeGitHub, maintainer: Key, prepared: str
) -> None:
    github.ci(prepared, "success")
    project.git("switch", "--quiet", "main")
    project.tag("v1.0.1", "libxxh3 1.0.1", key=maintainer)
    project.git("push", "--quiet", "origin", "v1.0.1")
    project.git("tag", "--delete", "v1.0.1")
    assert lines(run(project, "finish", "1.0.1")[2]) == [
        "release: tag v1.0.1 already exists"
    ]


def test_finish_keeps_no_tag_when_the_push_fails(
    project: Repo, github: FakeGitHub, prepared: str, tmp_path: pathlib.Path
) -> None:
    github.ci(prepared, "success")
    hook = tmp_path / "origin.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\necho 'refused by a rule' >&2\nexit 1\n")
    hook.chmod(0o755)
    before = state(project)
    status, stdout, stderr = run(project, "finish", "1.0.1")
    assert (status, stdout) == (1, "")
    assert stderr.startswith(
        "release: origin refused the push; nothing was published:\n"
    )
    assert "refused by a rule" in stderr
    assert state(project) == before


def test_keys_must_exist_on_the_base(
    project: Repo, github: FakeGitHub, maintainer: Key, prepared: str
) -> None:
    github.ci(prepared, "success")
    project.git("switch", "--quiet", "main")
    project.git("rm", "--quiet", ".github/revoked_signers")
    project.commit("ci: drop the revocation list", key=maintainer)
    project.git("push", "--quiet", "origin", "main")
    assert refused(project, "finish", "1.0.1") == [
        "release: refs/remotes/origin/main has no .github/revoked_signers"
    ]


# Functions shared with nothing else, tested directly.


def version(text: str) -> version_source.Version:
    parsed = version_source.parse(text)
    assert parsed is not None
    return parsed


@pytest.mark.parametrize(
    ("old", "new", "bump", "problem"),
    [
        ("1.0.0", "1.0.1", "patch", None),
        ("1.0.0", "1.0.0", "patch", "patch"),
        ("1.0.0", "1.0.1", "minor", "minor"),
        ("1.0.0", "1.1.0", "major", "major"),
        ("1.0.0", "2.0.0", "major", None),
        ("1.0.0", "1.1.0-rc.1", "minor", None),
        ("0.3.0", "0.4.0", "major", None),
        ("0.3.0", "0.3.1", "major", "minor"),
    ],
)
def test_check_bump(
    old: str, new: str, bump: release.Bump, problem: str | None
) -> None:
    expected = (
        None
        if problem is None
        else f"the commits since v{old} call for a {problem} bump"
    )
    assert release.check_bump(version(old), version(new), bump) == expected


def test_set_version() -> None:
    assert release.set_version(source_text(), version("2.3.4-rc.1")) == (
        source_text("2.3.4-rc.1")
    )


def test_roll_changelog() -> None:
    text = changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    rolled = release.roll_changelog(text, "1.1.0", "2026-02-01")
    assert lines(rolled) == lines(
        changelog([("1.1.0", "2026-02-01"), ("1.0.0", "2026-01-01")]).replace(
            "### Added\n\n- The features of 1.1.0.", UNRELEASED
        )
    )


def test_roll_changelog_whatever_the_case_of_the_link() -> None:
    # check_changelog accepts [Unreleased]: as well as [unreleased]:.
    text = changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    upper = text.replace("[unreleased]:", "[Unreleased]:")
    assert upper != text
    assert release.roll_changelog(upper, "1.1.0", "2026-02-01") == (
        release.roll_changelog(text, "1.1.0", "2026-02-01")
    )


@pytest.mark.parametrize(
    ("unreleased", "bump", "types"),
    [
        ("### Fixed\n\n- x", "patch", []),
        ("### Changed\n\n- x\n\n### Security\n\n- y", "patch", []),
        ("### Added\n\n- x", "minor", ["Added"]),
        ("### Deprecated\n\n- x", "minor", ["Deprecated"]),
        (
            "### Added\n\n- x\n\n### Fixed\n\n- y\n\n### Removed\n\n- z",
            "minor",
            ["Added", "Removed"],
        ),
        ("- Not under a heading.\n\nAdded later.", "patch", []),
    ],
)
def test_notes_bump(
    unreleased: str, bump: release.Bump, types: list[str]
) -> None:
    text = changelog([("1.0.0", "2026-01-01")], unreleased)
    assert release.notes_bump(text) == (bump, types)


def test_notes_bump_reads_only_unreleased() -> None:
    # Every release section of the helper has an Added entry.
    text = changelog([("1.1.0", "2026-02-01"), ("1.0.0", "2026-01-01")])
    assert release.notes_bump(text) == ("patch", [])


def test_roll_changelog_errors() -> None:
    with pytest.raises(release.ReleaseError) as error:
        release.roll_changelog(changelog(), "1.0.0", "2026-01-01")
    assert error.value.args == ("CHANGELOG.md has no [Unreleased] changes",)
    text = changelog(unreleased=UNRELEASED).replace("[unreleased]", "[x]")
    with pytest.raises(release.ReleaseError) as error:
        release.roll_changelog(text, "1.0.0", "2026-01-01")
    assert error.value.args == ("the [unreleased] link is missing",)


def test_signer_line_options(maintainer: Key) -> None:
    line = signer_line(maintainer, "20260101Z", "20270101Z")
    assert line.startswith(
        'test@example.com namespaces="git",valid-after="20260101Z",'
        'valid-before="20270101Z" ssh-ed25519 '
    )
