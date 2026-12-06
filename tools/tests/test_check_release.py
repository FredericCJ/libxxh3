# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_release.py.

Caller: the verify job of the release workflow, with --require-ci, the
pushed tag name and GITHUB_OUTPUT set; the later jobs read version,
prerelease and notes from it. Tags and commits are signed with throwaway
keys; origin/* branches are plain remote-tracking refs, so nothing is
fetched. The github fixture simulates GitHub for --require-ci.
"""

import os
import pathlib

import pytest

from tests.support import (
    FakeGitHub,
    Key,
    Repo,
    create_project,
    lines,
    signer_line,
    version_source,
)

TAG_NOT_VERIFIED = (
    "the signature of {} does not verify against .github/release_signers:"
)
COMMIT_NOT_VERIFIED = (
    "the signature of {}^{{commit}} does not verify against "
    ".github/allowed_signers:"
)


def release(
    repo: Repo,
    key: Key | None,
    tag: str = "v1.0.0",
    branch: str | None = "main",
) -> str:
    """Sign a release commit and tag; publish it on origin/branch."""
    commit = repo.commit(f"chore(release): {tag[1:]}", key=key)
    repo.tag(tag, f"libxxh3 {tag[1:]}", key=key)
    if branch is not None:
        repo.git("update-ref", f"refs/remotes/origin/{branch}", commit)
    return commit


@pytest.fixture
def project(tmp_path: pathlib.Path, maintainer: Key) -> Repo:
    return create_project(tmp_path / "repo", maintainer)


def run(
    repo: Repo, *arguments: str, output: pathlib.Path | None = None
) -> tuple[int, str, list[str]]:
    env = dict(os.environ)
    if output is not None:
        env["GITHUB_OUTPUT"] = str(output)
    result = repo.tool("check_release.py", *arguments, env=env)
    return result.returncode, result.stdout, lines(result.stderr)


def test_release_may_be_published(
    project: Repo, maintainer: Key, tmp_path: pathlib.Path
) -> None:
    release(project, maintainer)
    output = tmp_path / "github_output"
    output.write_text("earlier=1\n", encoding="utf-8")
    assert run(project, "v1.0.0", output=output) == (
        0,
        "check_release: v1.0.0 may be released\n",
        [],
    )
    assert output.read_text(encoding="utf-8") == (
        "earlier=1\nversion=1.0.0\nprerelease=false\nnotes=1.0.0\n"
    )


def test_without_github_output(project: Repo, maintainer: Key) -> None:
    release(project, maintainer)
    assert run(project, "v1.0.0")[0] == 0


def test_prerelease_on_a_release_branch(
    tmp_path: pathlib.Path, maintainer: Key
) -> None:
    repo = create_project(
        tmp_path / "repo", maintainer, unreleased="### Added\n\n- A feature."
    )
    repo.write(SOURCE, version_source("1.1.0-rc.1"))
    release(repo, maintainer, "v1.1.0-rc.1", "release/1.1")
    output = tmp_path / "github_output"
    assert run(repo, "v1.1.0-rc.1", output=output) == (
        0,
        "check_release: v1.1.0-rc.1 may be released as a pre-release\n",
        [],
    )
    assert output.read_text(encoding="utf-8") == (
        "version=1.1.0-rc.1\nprerelease=true\nnotes=Unreleased\n"
    )


@pytest.mark.parametrize(
    "tag",
    [
        "1.0.0",
        "v1.0",
        "v01.0.0",
        "V1.0.0",
        "v",
        "v1.0.0-beta.1",
        "v1.0.0-rc.0",
        "v1.0.0-rc.01",
        "v1.0.0+build.1",
    ],
)
def test_tag_must_be_v_and_a_version(
    project: Repo, tag: str, tmp_path: pathlib.Path
) -> None:
    output = tmp_path / "github_output"
    assert run(project, tag, output=output) == (
        1,
        "",
        [f"check_release: {tag} is not vX.Y.Z or vX.Y.Z-rc.N"],
    )
    assert not output.exists()


@pytest.mark.parametrize(
    "arguments", [[], ["v1.0.0", "v1.0.1"], ["--ci", "v1.0.0"]]
)
def test_usage(project: Repo, arguments: list[str]) -> None:
    result = project.tool("check_release.py", *arguments)
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith(
        "usage: check_release.py [-h] [--require-ci] TAG\n"
    )


SOURCE = "cmake/Xxh3Version.cmake"


def test_version_source_must_match(project: Repo, maintainer: Key) -> None:
    project.write(SOURCE, version_source("1.0.1"))
    release(project, maintainer)
    assert run(project, "v1.0.0") == (
        1,
        "",
        [f"check_release: {SOURCE} declares version 1.0.1, the tag 1.0.0"],
    )


def test_prerelease_must_match_too(
    tmp_path: pathlib.Path, maintainer: Key
) -> None:
    repo = create_project(
        tmp_path / "repo", maintainer, unreleased="### Added\n\n- A feature."
    )
    repo.write(SOURCE, version_source("1.1.0"))
    release(repo, maintainer, "v1.1.0-rc.1")
    assert run(repo, "v1.1.0-rc.1") == (
        1,
        "",
        [
            (
                f"check_release: {SOURCE} declares version 1.1.0, "
                "the tag 1.1.0-rc.1"
            )
        ],
    )


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("# no version\n", "0 set(XXH3_VERSION ...) lines instead of 1"),
        (version_source("1.0"), "invalid version '1.0'"),
    ],
)
def test_version_source_must_declare_a_version(
    project: Repo, maintainer: Key, text: str, problem: str
) -> None:
    project.write(SOURCE, text)
    release(project, maintainer)
    assert run(project, "v1.0.0") == (
        1,
        "",
        [f"check_release: {SOURCE}: {problem}"],
    )


def test_version_source_must_exist(project: Repo, maintainer: Key) -> None:
    project.git("rm", "--quiet", SOURCE)
    release(project, maintainer)
    assert run(project, "v1.0.0") == (
        1,
        "",
        [f"check_release: {SOURCE} is missing"],
    )


def test_changelog_must_be_valid_and_list_the_release(
    project: Repo, maintainer: Key
) -> None:
    project.write(SOURCE, version_source("1.1.0"))
    project.write(
        "CHANGELOG.md",
        project.read("CHANGELOG.md").replace("# Changelog", "# Changes"),
    )
    release(project, maintainer, "v1.1.0")
    assert run(project, "v1.1.0") == (
        1,
        "",
        [
            (
                "check_release: CHANGELOG.md: 1: the first line must be "
                "'# Changelog'"
            ),
            (
                "check_release: CHANGELOG.md: 1.1.0 is not the latest release "
                "section"
            ),
        ],
    )


def test_lightweight_tag(project: Repo, maintainer: Key) -> None:
    project.commit("chore(release): 1.0.0", key=maintainer)
    project.tag("v1.0.0")
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert run(project, "v1.0.0") == (
        1,
        "",
        ["check_release: v1.0.0 is not an annotated tag"],
    )


def test_unsigned_tag(project: Repo, maintainer: Key) -> None:
    project.commit("chore(release): 1.0.0", key=maintainer)
    project.tag("v1.0.0", "libxxh3 1.0.0")
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr[0] == f"check_release: {TAG_NOT_VERIFIED.format('v1.0.0')}"
    assert len(stderr) > 1


def test_tag_signed_by_an_unknown_key(
    project: Repo, maintainer: Key, stranger: Key
) -> None:
    project.commit("chore(release): 1.0.0", key=maintainer)
    project.tag("v1.0.0", "libxxh3 1.0.0", key=stranger)
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr[0] == f"check_release: {TAG_NOT_VERIFIED.format('v1.0.0')}"
    assert not any("v1.0.0^{commit}" in line for line in stderr)


def test_unsigned_commit(project: Repo, maintainer: Key) -> None:
    project.commit("chore(release): 1.0.0")
    project.tag("v1.0.0", "libxxh3 1.0.0", key=maintainer)
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr == [
        f"check_release: {COMMIT_NOT_VERIFIED.format('v1.0.0')}",
        "it has none",
    ]


def test_commit_must_be_on_main_or_its_release_branch(
    project: Repo, maintainer: Key
) -> None:
    release(project, maintainer, branch="release/1.1")
    project.git("update-ref", "refs/remotes/upstream/main", "HEAD")
    project.git("update-ref", "refs/heads/main", "HEAD")
    assert run(project, "v1.0.0") == (
        1,
        "",
        [
            (
                "check_release: the commit of v1.0.0 is on neither "
                "origin/main nor origin/release/1.0"
            )
        ],
    )


def test_commit_behind_origin_main_is_accepted(
    project: Repo, maintainer: Key
) -> None:
    release(project, maintainer, branch=None)
    project.commit("docs: later", key=maintainer)
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert run(project, "v1.0.0")[0] == 0


def test_unknown_tag(project: Repo) -> None:
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr[0] == "check_release: v1.0.0 is not an annotated tag"
    assert (f"check_release: {COMMIT_NOT_VERIFIED.format('v1.0.0')}") in stderr
    assert stderr[-1] == (
        "check_release: the commit of v1.0.0 is on neither origin/main nor "
        "origin/release/1.0"
    )


def test_every_problem_is_reported(
    project: Repo, tmp_path: pathlib.Path
) -> None:
    project.write(SOURCE, version_source("2.0.0"))
    project.commit("chore: unsigned")
    project.tag("v2.0.0")
    output = tmp_path / "github_output"
    status, stdout, stderr = run(project, "v2.0.0", output=output)
    assert (status, stdout) == (1, "")
    assert stderr[:4] == [
        "check_release: CHANGELOG.md: 2.0.0 is not the latest release section",
        "check_release: v2.0.0 is not an annotated tag",
        f"check_release: {COMMIT_NOT_VERIFIED.format('v2.0.0')}",
        "it has none",
    ]
    assert stderr[-1] == (
        "check_release: the commit of v2.0.0 is on neither origin/main nor "
        "origin/release/2.0"
    )
    assert not output.exists()


def test_runs_in_its_own_repository(
    project: Repo, maintainer: Key, tmp_path: pathlib.Path
) -> None:
    release(project, maintainer)
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = project.tool("check_release.py", "v1.0.0", cwd=elsewhere)
    assert result.returncode == 0


# Release signers, revocation and release candidates.


def test_tag_needs_a_release_signer(
    project: Repo, maintainer: Key, successor: Key
) -> None:
    """A key that may sign commits may not sign releases by that alone."""
    project.write(
        ".github/allowed_signers",
        maintainer.allowed_signer + signer_line(successor),
    )
    project.commit("ci: trust the successor for commits", key=maintainer)
    project.commit("chore(release): 1.0.0", key=successor)
    project.tag("v1.0.0", "libxxh3 1.0.0", key=successor)
    project.git("update-ref", "refs/remotes/origin/main", "HEAD")
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr[0] == (f"check_release: {TAG_NOT_VERIFIED.format('v1.0.0')}")
    assert not any("v1.0.0^{commit}" in line for line in stderr)


def test_revoked_key(project: Repo, maintainer: Key) -> None:
    release(project, maintainer)
    project.write(".github/revoked_signers", maintainer.public + "\n")
    status, stdout, stderr = run(project, "v1.0.0")
    assert (status, stdout) == (1, "")
    assert f"check_release: {TAG_NOT_VERIFIED.format('v1.0.0')}" in stderr
    assert f"check_release: {COMMIT_NOT_VERIFIED.format('v1.0.0')}" in stderr


def test_revocation_list_must_exist(project: Repo, maintainer: Key) -> None:
    release(project, maintainer)
    (project.path / ".github" / "revoked_signers").unlink()
    missing = (
        "check_release: .github/revoked_signers is missing; without it git "
        "accepts revoked keys"
    )
    assert run(project, "v1.0.0") == (1, "", [missing, missing])


def candidate_project(path: pathlib.Path, key: Key, unreleased: str) -> Repo:
    """1.0.0 is released; the source declares 1.1.0-rc.1."""
    repo = create_project(path, key, unreleased=unreleased)
    repo.write(SOURCE, version_source("1.1.0-rc.1"))
    return repo


def test_release_candidate_notes_are_the_unreleased_changes(
    tmp_path: pathlib.Path, maintainer: Key
) -> None:
    repo = candidate_project(
        tmp_path / "repo", maintainer, "### Added\n\n- A feature."
    )
    release(repo, maintainer, "v1.1.0-rc.1")
    output = tmp_path / "github_output"
    assert run(repo, "v1.1.0-rc.1", output=output)[0] == 0
    assert output.read_text(encoding="utf-8") == (
        "version=1.1.0-rc.1\nprerelease=true\nnotes=Unreleased\n"
    )


def test_release_candidate_needs_unreleased_changes(
    tmp_path: pathlib.Path, maintainer: Key
) -> None:
    repo = candidate_project(tmp_path / "repo", maintainer, "")
    release(repo, maintainer, "v1.1.0-rc.1")
    assert run(repo, "v1.1.0-rc.1") == (
        1,
        "",
        [
            (
                "check_release: CHANGELOG.md: [Unreleased] lists no changes; "
                "they are the notes of a release candidate"
            )
        ],
    )


# --require-ci asks the simulated GitHub.


def test_ci_must_have_passed(
    project: Repo, maintainer: Key, github: FakeGitHub
) -> None:
    commit = release(project, maintainer)
    assert run(project, "--require-ci", "v1.0.0") == (
        1,
        "",
        [
            (
                "check_release: no CI result check of "
                f".github/workflows/ci.yml ran on {commit}"
            )
        ],
    )
    github.ci(commit, "failure")
    assert run(project, "--require-ci", "v1.0.0")[2] == [
        (
            f"check_release: CI result concluded failure on {commit}: "
            "https://github.example/check/1"
        )
    ]
    github.ci(commit, "success", event="push")
    assert run(project, "--require-ci", "v1.0.0")[0] == 0


def test_ci_question_may_fail(
    project: Repo, maintainer: Key, github: FakeGitHub
) -> None:
    release(project, maintainer)
    github.break_down()
    status, stdout, stderr = run(project, "--require-ci", "v1.0.0")
    assert (status, stdout) == (1, "")
    assert stderr[0].startswith("check_release: gh api GET repos/")
    assert stderr[0].endswith("failed: gh: HTTP 502: Bad Gateway")


def test_ci_of_an_unknown_tag(project: Repo, github: FakeGitHub) -> None:
    status, _, stderr = run(project, "--require-ci", "v1.0.0")
    assert status == 1
    assert stderr[-1] == "check_release: v1.0.0 names no commit"
    assert github.calls() == []
