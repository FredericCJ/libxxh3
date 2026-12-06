# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Whole release sequences, as doc/branching_and_release.md describes them.

Each scenario runs tools/release.py prepare and finish, then the checks
of the release workflow (tools/check_release.py --require-ci), in a
repository with a bare origin and a simulated GitHub on which the tests
play CI. The keys are throwaway keys; the maintainer's key retires and a
successor takes over in some scenarios. The rules one at a time are in
test_release.py.
"""

import os
import pathlib

import pytest

from tests.support import (
    REPOSITORY,
    REVOKED_SIGNERS,
    FakeGitHub,
    Key,
    Repo,
    add_origin,
    create_project,
    lines,
    signer_line,
)

FEATURE = "### Added\n\n- A feature."
FIX = "### Fixed\n\n- A fix of the feature."


@pytest.fixture
def project(
    tmp_path: pathlib.Path, maintainer: Key, github: FakeGitHub
) -> Repo:
    """Version 1.0.0 is released; a feature has landed on main since."""
    del github
    repo = create_project(tmp_path / "repo", maintainer)
    repo.tag("v1.0.0", "libxxh3 1.0.0", key=maintainer)
    add_origin(repo, tmp_path / "origin.git")
    land(repo, maintainer, "feat(api): add a feature", FEATURE)
    return repo


def land(repo: Repo, key: Key, message: str, entry: str = "") -> str:
    """Merge a change to main: add its changelog entry, commit, push."""
    repo.git("switch", "--quiet", "main")
    if entry:
        text = repo.read("CHANGELOG.md")
        end = text.index("## [1.0.0]")
        repo.write("CHANGELOG.md", f"{text[:end]}{entry}\n\n{text[end:]}")
    commit = repo.commit(message, key=key)
    repo.git("push", "--quiet", "origin", "main")
    return commit


def release(
    repo: Repo,
    github: FakeGitHub,
    version: str,
    conclusion: str = "success",
) -> str:
    """Prepare version, let CI conclude, and finish; return the commit."""
    result = repo.tool("release.py", "prepare", version)
    assert result.returncode == 0, result.stderr
    commit = repo.git("rev-parse", "HEAD").strip()
    github.ci(commit, conclusion)
    finish = repo.tool("release.py", "finish", version)
    assert finish.returncode == 0, finish.stderr
    return commit


def published(
    repo: Repo, tag: str, tmp_path: pathlib.Path
) -> tuple[int, list[str], list[str]]:
    """Run the checks of the release workflow on a pushed tag.

    Return the exit status, the GITHUB_OUTPUT lines and the problems.
    """
    output = tmp_path / f"output-{tag}"
    result = repo.tool(
        "check_release.py",
        "--require-ci",
        tag,
        env={**os.environ, "GITHUB_OUTPUT": str(output)},
    )
    written = output.read_text(encoding="utf-8") if output.exists() else ""
    return result.returncode, written.splitlines(), lines(result.stderr)


def tag_message(repo: Repo, tag: str) -> str:
    """Return the message of an annotated tag, without its signature."""
    text = repo.git("tag", "--list", "--format=%(contents)", tag)
    return text.partition("-----BEGIN SSH SIGNATURE-----")[0]


def test_candidates_then_the_release_need_no_edit(
    project: Repo, github: FakeGitHub, maintainer: Key, tmp_path: pathlib.Path
) -> None:
    """rc.1, a fix, rc.2, then 1.1.0: only prepare and finish run."""
    release(project, github, "1.1.0-rc.1")
    assert tag_message(project, "v1.1.0-rc.1") == (
        f"libxxh3 1.1.0-rc.1\n\n{FEATURE}\n"
    )
    assert "## [1.1.0" not in project.read("CHANGELOG.md")
    assert published(project, "v1.1.0-rc.1", tmp_path) == (
        0,
        ["version=1.1.0-rc.1", "prerelease=true", "notes=Unreleased"],
        [],
    )

    land(project, maintainer, "fix(api): fix the feature", FIX)
    release(project, github, "1.1.0-rc.2")
    assert tag_message(project, "v1.1.0-rc.2") == (
        f"libxxh3 1.1.0-rc.2\n\n{FEATURE}\n\n{FIX}\n"
    )

    commit = release(project, github, "1.1.0")
    assert tag_message(project, "v1.1.0") == (
        f"libxxh3 1.1.0\n\n{FEATURE}\n\n{FIX}\n"
    )
    text = project.read("CHANGELOG.md")
    assert text.count("## [") == 3
    assert f"[1.1.0]: {REPOSITORY}/compare/v1.0.0...v1.1.0\n" in text
    assert published(project, "v1.1.0", tmp_path) == (
        0,
        ["version=1.1.0", "prerelease=false", "notes=1.1.0"],
        [],
    )
    assert project.git("ls-remote", "origin", "main").split()[0] == commit
    assert project.git("tag", "--list") == (
        "v1.0.0\nv1.1.0\nv1.1.0-rc.1\nv1.1.0-rc.2\n"
    )
    for check in (
        ("check_commits.py", "--signatures", "v1.0.0..origin/main"),
        ("check_changelog.py", "--release", "1.1.0"),
    ):
        result = project.tool(*check)
        assert result.returncode == 0, (check, result.stderr)


def test_rejected_versions(
    project: Repo, github: FakeGitHub, maintainer: Key
) -> None:
    for version in ("1.1.0-rc.01", "1.1.0-rc.0"):
        assert project.tool("release.py", "prepare", version).returncode == 2
    release(project, github, "1.1.0-rc.1")
    land(project, maintainer, "fix(api): fix the feature", FIX)
    result = project.tool("release.py", "prepare", "1.1.0-rc.1")
    assert lines(result.stderr) == ["release: tag v1.1.0-rc.1 already exists"]
    release(project, github, "1.1.0")
    land(project, maintainer, "docs: explain the feature")
    result = project.tool("release.py", "prepare", "1.1.0-rc.3")
    assert lines(result.stderr) == [
        (
            "release: v1.1.0 is released; a release candidate of it would "
            "come after it"
        ),
        (
            "release: the commits since v1.1.0 call for a patch bump "
            "(--force to override)"
        ),
    ]


def test_failed_check_then_a_successful_rerun(
    project: Repo, github: FakeGitHub
) -> None:
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    commit = project.git("rev-parse", "HEAD").strip()
    github.ci(commit, "failure")
    refused = project.tool("release.py", "finish", "1.1.0")
    assert refused.returncode == 1
    assert "CI result concluded failure" in refused.stderr
    assert project.git("tag", "--list", "v1.1.0") == ""
    github.ci(commit, "success")
    assert project.tool("release.py", "finish", "1.1.0").returncode == 0


def test_a_moved_main_needs_a_new_commit_and_new_ci(
    project: Repo, github: FakeGitHub, maintainer: Key
) -> None:
    branch = "chore/release-1.1.0"
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    old = project.git("rev-parse", "HEAD").strip()
    github.ci(old, "success")
    land(project, maintainer, "fix(api): fix the feature", FIX)
    refused = project.tool("release.py", "finish", "1.1.0")
    assert "moved since the release commit" in refused.stderr

    # Start over, as the message says: the release branch goes, prepare
    # runs again on the new main, and CI must pass on the new commit.
    project.git("branch", "-D", branch)
    project.git("push", "--quiet", "origin", "--delete", branch)
    github.update_pr(branch, state="CLOSED")
    state = github.load()
    del state["prs"][branch]
    github.save(state)
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    new = project.git("rev-parse", "HEAD").strip()
    assert new != old
    refused = project.tool("release.py", "finish", "1.1.0")
    assert f"no CI result check of .github/workflows/ci.yml ran on {new}" in (
        refused.stderr
    )
    github.ci(new, "success")
    assert project.tool("release.py", "finish", "1.1.0").returncode == 0
    assert FIX in tag_message(project, "v1.1.0")


def rotate(
    repo: Repo, maintainer: Key, successor: Key, *, revoke: bool
) -> None:
    """Retire the maintainer's release key; the successor takes over.

    Both keys may still sign commits. With revoke, the maintainer's key
    is also revoked, as after a compromise, and no longer signs anything.
    """
    repo.write(
        ".github/allowed_signers",
        maintainer.allowed_signer + signer_line(successor),
    )
    repo.write(
        ".github/release_signers",
        signer_line(maintainer, valid_before="20200101Z")
        + signer_line(successor, valid_after="20200101Z"),
    )
    if revoke:
        repo.write(
            ".github/revoked_signers",
            REVOKED_SIGNERS + maintainer.public + "\n",
        )
    land(repo, successor, "ci: hand the release key over")


def use_key(repo: Repo, key: Key) -> None:
    """Make git sign with key in the repository."""
    repo.git("config", "user.signingkey", str(key.private))


def finish_refused_by_the_tag(repo: Repo, version: str) -> None:
    """finish refuses the tag signature; no tag remains, nothing moved."""
    before = repo.git("ls-remote", "origin")
    result = repo.tool("release.py", "finish", version)
    assert result.returncode == 1
    assert lines(result.stderr)[0].startswith(
        f"release: the signature of v{version} does not verify against "
    )
    assert "release_signers" in lines(result.stderr)[0]
    assert repo.git("tag", "--list", f"v{version}") == ""
    assert repo.git("ls-remote", "origin") == before


def test_a_retired_release_key_is_refused(
    project: Repo, github: FakeGitHub, maintainer: Key, successor: Key
) -> None:
    rotate(project, maintainer, successor, revoke=False)
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    github.ci(project.git("rev-parse", "HEAD").strip(), "success")
    finish_refused_by_the_tag(project, "1.1.0")
    use_key(project, successor)
    assert project.tool("release.py", "finish", "1.1.0").returncode == 0


def test_a_revoked_key_signs_nothing(
    project: Repo, github: FakeGitHub, maintainer: Key, successor: Key
) -> None:
    rotate(project, maintainer, successor, revoke=True)
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    commit = project.git("rev-parse", "HEAD").strip()
    github.ci(commit, "success")
    result = project.tool("release.py", "finish", "1.1.0")
    assert lines(result.stderr)[0].startswith(
        f"release: the signature of {commit} does not verify against "
    )
    signatures = project.tool(
        "check_commits.py", "--signatures", "v1.0.0..origin/main"
    )
    assert signatures.returncode == 1


def test_a_commit_signer_is_not_a_release_signer(
    project: Repo, github: FakeGitHub, maintainer: Key, successor: Key
) -> None:
    project.write(
        ".github/allowed_signers",
        maintainer.allowed_signer + signer_line(successor),
    )
    land(project, maintainer, "ci: trust the successor for commits")
    use_key(project, successor)
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    github.ci(project.git("rev-parse", "HEAD").strip(), "success")
    finish_refused_by_the_tag(project, "1.1.0")


def test_a_release_commit_cannot_trust_its_own_key(
    project: Repo, github: FakeGitHub, stranger: Key
) -> None:
    """The keys come from the reviewed base branch, not the release.

    A stranger's release commit adds the stranger's key to the signer
    lists; even with the workflow change declared reviewed, finish
    checks the signatures against the lists of main.
    """
    use_key(project, stranger)
    branch = "chore/release-1.1.0"
    assert project.tool("release.py", "prepare", "1.1.0").returncode == 0
    project.write(
        ".github/release_signers",
        project.read(".github/release_signers") + signer_line(stranger),
    )
    project.write(
        ".github/allowed_signers",
        project.read(".github/allowed_signers") + signer_line(stranger),
    )
    project.git("add", ".github")
    project.git("commit", "--quiet", "--amend", "--no-edit", "--gpg-sign")
    project.git("push", "--quiet", "--force", "origin", branch)
    commit = project.git("rev-parse", "HEAD").strip()
    github.update_pr(branch, headRefOid=commit)
    github.ci(commit, "success")
    result = project.tool(
        "release.py", "finish", "--workflows-reviewed", "1.1.0"
    )
    assert result.returncode == 1
    assert lines(result.stderr)[0].startswith(
        f"release: the signature of {commit} does not verify against "
    )
    assert project.git("tag", "--list", "v1.1.0") == ""
