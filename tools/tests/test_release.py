# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/release.py.

Caller: the maintainer, as doc/branching_and_release.md describes:
tools/release.py --dry-run X.Y.Z, then tools/release.py X.Y.Z, then a
push of the branch and the tag. The release commit and tag are signed
with a throwaway key that the test repository is configured to use.
"""

import datetime
import os
import pathlib

import pytest

import release
from tests.support import (
    REPOSITORY,
    Key,
    Repo,
    changelog,
    create_project,
    lines,
    version_source,
)

UNRELEASED = "### Fixed\n\n- A short input is handled."
NOTES = "### Fixed\n\n- A short input is handled.\n"
CALL_FOR = "the commits since"
SOURCE = "cmake/Xxh3Version.cmake"


@pytest.fixture
def project(tmp_path: pathlib.Path, maintainer: Key) -> Repo:
    """Version 1.0.0 is tagged; a fix is waiting under [Unreleased]."""
    repo = create_project(tmp_path / "repo", maintainer)
    repo.tag("v1.0.0", "libxxh3 1.0.0", key=maintainer)
    repo.write(
        "CHANGELOG.md", changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    )
    repo.commit("fix(core): handle a short input", key=maintainer)
    return repo


def state(repo: Repo) -> tuple[str, str, str, str]:
    return (
        repo.git("rev-parse", "HEAD"),
        repo.git("tag", "--list"),
        repo.git("status", "--porcelain"),
        repo.read("CHANGELOG.md") + repo.read(SOURCE),
    )


def dry_run(repo: Repo, *arguments: str) -> tuple[int, str, str]:
    before = state(repo)
    result = repo.tool(
        "release.py", "--dry-run", "--date", "2026-03-01", *arguments
    )
    assert state(repo) == before
    return result.returncode, result.stdout, result.stderr


# Blank context lines of a unified diff hold one space.
DRY_RUN = "\n".join(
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
        "Tag v1.0.1 message:",
        "libxxh3 1.0.1",
        "",
        NOTES,
        "",
    ]
)


def test_dry_run_prints_the_changes(project: Repo) -> None:
    assert dry_run(project, "1.0.1") == (0, DRY_RUN, "")


def test_release_commit_and_tag(project: Repo) -> None:
    result = project.tool(
        "release.py",
        "--date",
        "2026-03-01",
        "--trailer",
        "Co-Authored-By: Someone <someone@example.com>",
        "--trailer",
        "Refs: #12",
        "1.0.1",
    )
    assert result.returncode == 0
    assert result.stderr == ""
    assert result.stdout == (
        "Created the release commit and the signed tag v1.0.1.\n"
        "Publish them with:\n"
        "  git push --atomic origin main v1.0.1\n"
    )
    assert project.git("log", "-1", "--format=%B") == (
        "chore(release): 1.0.1\n\n"
        "Co-Authored-By: Someone <someone@example.com>\n"
        "Refs: #12\n\n"
    )
    assert project.git("status", "--porcelain") == ""
    assert project.git("cat-file", "-t", "v1.0.1") == "tag\n"
    message = project.git("tag", "--list", "--format=%(contents)", "v1.0.1")
    # git's default message cleanup drops the "### Fixed" heading, which
    # the dry run shows.
    assert message.startswith(
        "libxxh3 1.0.1\n\n- A short input is handled.\n"
        "-----BEGIN SSH SIGNATURE-----\n"
    )
    assert project.read(SOURCE) == version_source("1.0.1")
    expected = changelog([("1.0.1", "2026-03-01"), ("1.0.0", "2026-01-01")])
    assert project.read("CHANGELOG.md") == expected.replace(
        "### Added\n\n- The features of 1.0.1.", UNRELEASED
    )
    for check in (
        ("check_commits.py", "--signatures", "v1.0.0..HEAD"),
        ("check_changelog.py", "--release", "1.0.1"),
    ):
        assert project.tool(*check).returncode == 0, check
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    verify = project.tool("check_release.py", "v1.0.1")
    assert verify.stdout == "check_release: v1.0.1 may be released\n"


def test_first_release(tmp_path: pathlib.Path, maintainer: Key) -> None:
    repo = create_project(
        tmp_path / "repo", maintainer, releases=(), unreleased=UNRELEASED
    )
    repo.commit("feat!: start over", key=maintainer)
    result = repo.tool("release.py", "--date", "2026-01-01", "1.0.0")
    assert result.returncode == 0, result.stderr
    assert repo.read("CHANGELOG.md").endswith(
        f"[unreleased]: {REPOSITORY}/compare/v1.0.0...HEAD\n"
        f"[1.0.0]: {REPOSITORY}/releases/tag/v1.0.0\n"
    )
    assert repo.read(SOURCE) == version_source("1.0.0")
    assert repo.git("describe", "--tags") == "v1.0.0\n"


def test_default_date_is_today_in_utc(project: Repo) -> None:
    before = datetime.datetime.now(datetime.UTC).date().isoformat()
    result = project.tool("release.py", "--dry-run", "1.0.1")
    after = datetime.datetime.now(datetime.UTC).date().isoformat()
    assert result.returncode == 0
    assert (
        f"+## [1.0.1] - {before}\n" in result.stdout
        or f"+## [1.0.1] - {after}\n" in result.stdout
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
        ("feat(api): x", "1.0.1", "minor"),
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
    status, _, stderr = dry_run(project, version)
    if problem is None:
        assert (status, stderr) == (0, "")
    else:
        assert (status, stderr) == (
            1,
            (
                f"release: the commits since v1.0.0 call for a {problem} "
                "bump (--force to override)\n"
            ),
        )
        status, _, stderr = dry_run(project, "--force", version)
        assert (status, stderr) == (0, "")


def test_version_must_be_newer(project: Repo) -> None:
    assert dry_run(project, "1.0.0-rc.1") == (
        1,
        "",
        "release: 1.0.0-rc.1 is not newer than 1.0.0 (--force to override)\n",
    )


def test_force_skips_the_order_but_not_the_changelog(project: Repo) -> None:
    status, stdout, stderr = dry_run(project, "--force", "0.9.0")
    assert (status, stdout) == (1, "")
    assert stderr.startswith("release: the new changelog is invalid:\n")
    assert "0.9.0 is not older" not in stderr
    assert "1.0.0 is not older than 0.9.0" in stderr


def test_breaking_change_before_1_0_needs_a_minor_bump(
    tmp_path: pathlib.Path, maintainer: Key
) -> None:
    repo = create_project(
        tmp_path / "repo", maintainer, releases=[("0.1.0", "2026-01-01")]
    )
    repo.tag("v0.1.0", "libxxh3 0.1.0", key=maintainer)
    repo.write(
        "CHANGELOG.md", changelog([("0.1.0", "2026-01-01")], UNRELEASED)
    )
    repo.commit("feat!: break it", key=maintainer)
    assert dry_run(repo, "0.1.1") == (
        1,
        "",
        (
            "release: the commits since v0.1.0 call for a minor bump "
            "(--force to override)\n"
        ),
    )
    assert dry_run(repo, "0.2.0")[0] == 0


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
def test_version_must_follow_the_grammar(project: Repo, version: str) -> None:
    status, stdout, stderr = dry_run(project, version)
    assert (status, stdout) == (2, "")
    assert stderr.startswith("usage: release.py")
    assert stderr.endswith(
        f"error: {version} is not a version X.Y.Z or X.Y.Z-rc.N "
        "(see tools/version_source.py)\n"
    )


def test_version_is_required(project: Repo) -> None:
    result = project.tool("release.py")
    assert result.returncode == 2
    assert "the following arguments are required: version" in result.stderr


def test_tree_must_be_clean(project: Repo) -> None:
    project.write("untracked.txt", "fine\n")
    assert dry_run(project, "1.0.1")[0] == 0
    project.write(SOURCE, version_source() + "\n")
    assert dry_run(project, "1.0.1") == (
        1,
        "",
        "release: commit or stash the changes first\n",
    )


def test_tools_leave_the_tree_clean(project: Repo) -> None:
    """Importing the sibling modules writes nothing into the repository."""
    assert project.tool("release.py", "--help").returncode == 0
    assert project.git("status", "--porcelain", "--ignored") == ""


def test_staged_changes_also_count(project: Repo) -> None:
    project.write("new.txt", "staged\n")
    project.git("add", "new.txt")
    assert dry_run(project, "1.0.1")[2] == (
        "release: commit or stash the changes first\n"
    )


@pytest.mark.parametrize(
    ("branch", "allowed"),
    [
        ("release/1.0", True),
        ("release/10.20", True),
        ("topic", False),
        ("release/1.0.1", False),
        ("release/1", False),
        ("mainline", False),
    ],
)
def test_branch_must_be_main_or_release(
    project: Repo, branch: str, *, allowed: bool
) -> None:
    project.git("switch", "--quiet", "--create", branch)
    expected = (
        (0, "")
        if allowed
        else (
            1,
            f"release: on {branch}; release from main or release/X.Y\n",
        )
    )
    status, _, stderr = dry_run(project, "1.0.1")
    assert (status, stderr) == expected


def test_detached_head(project: Repo) -> None:
    project.git("switch", "--quiet", "--detach")
    assert dry_run(project, "1.0.1")[2] == (
        "release: on HEAD; release from main or release/X.Y\n"
    )


def test_tag_must_not_exist(project: Repo) -> None:
    project.git("tag", "v1.0.1")
    assert dry_run(project, "1.0.1") == (
        1,
        "",
        "release: tag v1.0.1 already exists\n",
    )


def test_unreleased_changes_are_required(project: Repo) -> None:
    project.write("CHANGELOG.md", changelog([("1.0.0", "2026-01-01")]))
    project.commit("docs: drop the entry")
    assert dry_run(project, "1.0.1") == (
        1,
        "",
        "release: CHANGELOG.md has no [Unreleased] changes\n",
    )


def test_unreleased_text_without_a_change_type(project: Repo) -> None:
    project.write(
        "CHANGELOG.md",
        changelog([("1.0.0", "2026-01-01")], "- Not under a heading."),
    )
    project.commit("docs: misplace the entry")
    assert dry_run(project, "1.0.1")[2] == (
        "release: CHANGELOG.md has no [Unreleased] changes\n"
    )


def test_unreleased_link_is_required(project: Repo) -> None:
    text = project.read("CHANGELOG.md").replace("[unreleased]:", "[next]:")
    project.write("CHANGELOG.md", text)
    project.commit("docs: break the link")
    assert dry_run(project, "1.0.1") == (
        1,
        "",
        "release: the [unreleased] link is missing\n",
    )


@pytest.mark.parametrize(
    ("text", "count"),
    [
        (version_source().replace("XXH3_VERSION", "XXH3_OTHER"), 0),
        (version_source() + 'set(XXH3_VERSION "1.0.0")\n', 2),
    ],
)
def test_version_source_must_declare_one_version(
    project: Repo, text: str, count: int
) -> None:
    project.write(SOURCE, text)
    project.commit("build: break the version source")
    assert dry_run(project, "1.0.1") == (
        1,
        "",
        (
            f"release: {SOURCE}: {count} set(XXH3_VERSION ...) lines "
            "instead of 1\n"
        ),
    )


def test_version_source_must_exist(project: Repo) -> None:
    project.git("rm", "--quiet", SOURCE)
    project.commit("build: drop the version source")
    result = project.tool("release.py", "--dry-run", "1.0.1")
    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        f"release: {SOURCE} is missing\n",
    )


def test_new_changelog_must_be_valid(project: Repo) -> None:
    status, stdout, stderr = dry_run(project, "--date", "2025-12-31", "1.0.1")
    assert (status, stdout) == (1, "")
    assert stderr == (
        "release: the new changelog is invalid:\n"
        "13: 1.0.0 is not older than 1.0.1\n"
    )


def test_git_failure_is_reported(project: Repo) -> None:
    env = dict(os.environ)
    env["GIT_DIR"] = str(project.path / "missing")
    result = project.tool("release.py", "--dry-run", "1.0.1", env=env)
    assert result.returncode == 1
    assert result.stderr.startswith(
        "release: git status --porcelain --untracked-files=no failed:\n"
    )


# Functions shared with nothing else, tested directly.


@pytest.mark.parametrize(
    ("old", "new", "bump", "problem"),
    [
        ("1.0.0", "1.0.1", "patch", None),
        ("1.0.0", "1.0.0", "patch", "1.0.0 is not newer than 1.0.0"),
        ("1.0.0", "0.9.9", "patch", "0.9.9 is not newer than 1.0.0"),
        (
            "1.0.0",
            "1.0.1",
            "minor",
            f"{CALL_FOR} v1.0.0 call for a minor bump",
        ),
        (
            "1.0.0",
            "1.1.0",
            "major",
            f"{CALL_FOR} v1.0.0 call for a major bump",
        ),
        ("1.0.0", "2.0.0", "major", None),
        ("0.3.0", "0.4.0", "major", None),
        (
            "0.3.0",
            "0.3.1",
            "major",
            f"{CALL_FOR} v0.3.0 call for a minor bump",
        ),
        ("1.1.0-rc.1", "1.1.0", "minor", None),
        ("1.1.0-rc.1", "1.1.0-rc.2", "major", None),
        ("1.0.0", "1.1.0-rc.1", "minor", None),
    ],
)
def test_check_bump(
    old: str, new: str, bump: release.Bump, problem: str | None
) -> None:
    assert release.check_bump(old, new, bump) == problem


def test_set_version() -> None:
    assert release.set_version(version_source(), "2.3.4-rc.1") == (
        version_source("2.3.4-rc.1")
    )


def test_set_version_needs_one_declaration() -> None:
    text = version_source() + 'set(XXH3_VERSION "1.0.0")\n'
    with pytest.raises(SystemExit) as error:
        release.set_version(text, "1.1.0")
    assert error.value.code == (
        f"release: {SOURCE}: 2 set(XXH3_VERSION ...) lines instead of 1"
    )


def test_set_version_rejects_an_invalid_version() -> None:
    with pytest.raises(SystemExit) as error:
        release.set_version(version_source(), "1.1")
    assert error.value.code == "release: invalid version 1.1"


def test_roll_changelog() -> None:
    text = changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    rolled = release.roll_changelog(text, "1.1.0", "2026-02-01", "v1.0.0")
    assert lines(rolled) == lines(
        changelog([("1.1.0", "2026-02-01"), ("1.0.0", "2026-01-01")]).replace(
            "### Added\n\n- The features of 1.1.0.", UNRELEASED
        )
    )


def test_roll_changelog_links_to_the_given_tag() -> None:
    text = changelog([("1.0.0", "2026-01-01")], UNRELEASED)
    rolled = release.roll_changelog(text, "1.1.0", "2026-02-01", "v0.9.0")
    assert f"[1.1.0]: {REPOSITORY}/compare/v0.9.0...v1.1.0\n" in rolled


def test_roll_changelog_errors() -> None:
    with pytest.raises(SystemExit) as error:
        release.roll_changelog(changelog(), "1.0.0", "2026-01-01", None)
    assert error.value.code == (
        "release: CHANGELOG.md has no [Unreleased] changes"
    )
    text = changelog(unreleased=UNRELEASED).replace("[unreleased]", "[x]")
    with pytest.raises(SystemExit) as error:
        release.roll_changelog(text, "1.0.0", "2026-01-01", None)
    assert error.value.code == "release: the [unreleased] link is missing"
