# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_commits.py.

Callers: the commit-msg hook (--message-file FILE) and the CI conformance
job (--signatures RANGE, where RANGE is BASE..HEAD or a single commit).
"""

import pathlib

import pytest

import check_commits
from tests.support import (
    INITIAL_MESSAGE,
    REVOKED_SIGNERS,
    Key,
    Repo,
    lines,
    signer_line,
)

TYPES = (
    "build, chore, ci, docs, feat, fix, perf, refactor, revert, style, test"
)
SCOPES = (
    "api, arm, backend, bench, ci, cmake, core, cpu, deps, dispatch, docs, "
    "example, release, riscv, scalar, stream, test, tools, x86"
)
SEE_CONTRIBUTING = "See CONTRIBUTING.md for the commit message format."
NO_SIGNATURE = "no valid signature from a key of .github/allowed_signers"


@pytest.mark.parametrize(
    "message",
    [
        "feat: add a thing",
        "fix(stream): reject a NULL digest pointer",
        "chore(release): 1.0.0",
        "feat(api)!: change the signature",
        "revert: feat: add a thing",
        "docs: x\n\nA body paragraph.\n\nRefs: #12\nCo-Authored-By: A <a@b>",
        "feat: x\n\nRefs: #1\n  continued\nBREAKING-CHANGE: z",
        "feat: x\n\nBREAKING CHANGE: the API changed",
        "feat: x\n\nbody\n\nRefs #12",
        "\n\n# a git comment\nfeat: x\n\n",
        (
            "feat: x\n# ------------------------ >8 ------------------------\n"
            "diff --git a/x b/x\nnot: checked"
        ),
        "feat: x   \n",
        "build: " + "x" * 65,
        "docs: x\n\nBreaking changes are listed in the changelog.",
        "docs: x\n\nBREAKING CHANGE: y\n\nCo-Authored-By: A <a@b>",
    ],
)
def test_accepted_messages(message: str) -> None:
    assert check_commits.check_message(message) == []


@pytest.mark.parametrize(
    ("message", "problems"),
    [
        ("", ["empty message"]),
        ("# only a comment\n\n", ["empty message"]),
        (
            "Add stuff",
            ["header is not 'type(scope)!: subject': 'Add stuff'"],
        ),
        (
            "Feat: x",
            ["header is not 'type(scope)!: subject': 'Feat: x'"],
        ),
        ("feat: ", ["header is not 'type(scope)!: subject': 'feat:'"]),
        (
            "feature: x",
            [f"unknown type 'feature'; use one of {TYPES}"],
        ),
        (
            "feat(gui): x",
            [f"unknown scope 'gui'; use one of {SCOPES}"],
        ),
        ("feat(): x", [f"unknown scope ''; use one of {SCOPES}"]),
        (
            "feature(gui): x.",
            [
                f"unknown type 'feature'; use one of {TYPES}",
                f"unknown scope 'gui'; use one of {SCOPES}",
                "subject ends with a period",
            ],
        ),
        ("feat:  x", ["subject is empty or has surrounding spaces"]),
        ("feat: x.", ["subject ends with a period"]),
        (
            "build: " + "x" * 66,
            ["header is 73 characters long; the limit is 72"],
        ),
        # The headers that git writes for --fixup, --squash and
        # --fixup=amend: get the actionable message, alone.
        ("fixup!: x", ["fixup, squash and amend commits must be squashed"]),
        (
            "fixup! feat: x",
            ["fixup, squash and amend commits must be squashed"],
        ),
        (
            "squash! fix(core): y",
            ["fixup, squash and amend commits must be squashed"],
        ),
        (
            "amend! docs: z\n\nNew text.",
            ["fixup, squash and amend commits must be squashed"],
        ),
        ("feat: x\nbody", ["the header must be followed by a blank line"]),
        (
            "feat: x\n\nbreaking change: y",
            ["malformed breaking-change footer: 'breaking change: y'"],
        ),
        (
            "feat: x\n\nBREAKING CHANGE #12",
            ["malformed breaking-change footer: 'BREAKING CHANGE #12'"],
        ),
        (
            "feat: x\n\nRefs: #1\nnot a footer",
            ["footer line without a token: 'not a footer'"],
        ),
        # A last paragraph whose first line looks like a footer is read
        # as footers, which git reads as trailers only when every other
        # line is a footer or an indented continuation.
        (
            "feat: x\n\nNote: this\ncontinues here",
            ["footer line without a token: 'continues here'"],
        ),
        # tools/release.py reads "BREAKING CHANGE: " on any line, so a
        # malformed one is rejected wherever it is, not only in the last
        # paragraph: here, the trailers come after it.
        (
            "feat: x\n\nbreaking change: y\n\nCo-Authored-By: A <a@b>",
            ["malformed breaking-change footer: 'breaking change: y'"],
        ),
        (
            "feat: x\n\nBody.\nBREAKING CHANGES: y\n\nRefs: #1",
            ["malformed breaking-change footer: 'BREAKING CHANGES: y'"],
        ),
        (
            "fix: x\n\nBreaking-Change #3\nmore text\n\nRefs: #1",
            ["malformed breaking-change footer: 'Breaking-Change #3'"],
        ),
    ],
)
def test_rejected_messages(message: str, problems: list[str]) -> None:
    assert check_commits.check_message(message) == problems


def test_clean_drops_comments_scissors_and_blank_edges() -> None:
    message = (
        "\n# comment\nfeat: x  \n\nbody\n\n"
        "# ------------------------ >8 ------------------------\n"
        "ignored\n"
    )
    assert check_commits.clean(message) == ["feat: x", "", "body"]


# Command line: the commit-msg hook form.


def write_message(tmp_path: pathlib.Path, text: str) -> pathlib.Path:
    path = tmp_path / "COMMIT_EDITMSG"
    path.write_text(text, encoding="utf-8")
    return path


def test_message_file_accepted(repo: Repo, tmp_path: pathlib.Path) -> None:
    path = write_message(tmp_path, "fix(core): handle a short input\n")
    result = repo.tool("check_commits.py", "--message-file", str(path))
    assert result.returncode == 0
    assert result.stdout == ""
    assert result.stderr == ""


def test_message_file_rejected(repo: Repo, tmp_path: pathlib.Path) -> None:
    path = write_message(tmp_path, "Feature: Added things.\nmore\n")
    result = repo.tool("check_commits.py", "--message-file", str(path))
    assert result.returncode == 1
    assert result.stdout == ""
    assert lines(result.stderr) == [
        (
            "check_commits: header is not 'type(scope)!: subject': "
            "'Feature: Added things.'"
        ),
        SEE_CONTRIBUTING,
    ]


def test_message_file_reports_every_problem(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    path = write_message(tmp_path, "feat(gui): x.\nbody\n")
    result = repo.tool("check_commits.py", "--message-file", str(path))
    assert result.returncode == 1
    assert lines(result.stderr) == [
        f"check_commits: unknown scope 'gui'; use one of {SCOPES}",
        "check_commits: subject ends with a period",
        "check_commits: the header must be followed by a blank line",
        SEE_CONTRIBUTING,
    ]


def test_message_file_ignores_signatures_option(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    path = write_message(tmp_path, "docs: explain\n")
    result = repo.tool(
        "check_commits.py", "--signatures", "--message-file", str(path)
    )
    assert result.returncode == 0


@pytest.mark.parametrize(
    "arguments",
    [
        [],
        ["--signatures"],
        ["--message-file", "message.txt", "HEAD"],
    ],
)
def test_needs_exactly_one_input(repo: Repo, arguments: list[str]) -> None:
    result = repo.tool("check_commits.py", *arguments)
    assert result.returncode == 2
    assert result.stderr.startswith("usage: check_commits.py")
    assert result.stderr.endswith(
        "error: give either --message-file or revision ranges\n"
    )


def test_help(repo: Repo) -> None:
    result = repo.tool("check_commits.py", "--help")
    assert result.returncode == 0
    assert "Check commit messages against Conventional Commits 1.0.0." in (
        result.stdout
    )
    assert "--message-file" in result.stdout
    assert "--signatures" in result.stdout


# Command line: revision ranges, as CI runs it.


def test_range_of_good_commits(repo: Repo) -> None:
    base = repo.git("rev-parse", "HEAD").strip()
    repo.commit("feat: one")
    repo.commit("fix(core): two\n\nWhy it is needed.\n")
    result = repo.tool("check_commits.py", f"{base}..HEAD")
    assert result.returncode == 0
    assert result.stdout == ""
    assert lines(result.stderr) == [
        f"check_commits: 2 commits in {base}..HEAD"
    ]


def test_range_reports_each_bad_commit(repo: Repo) -> None:
    base = repo.git("rev-parse", "HEAD").strip()
    bad = repo.commit("Bad header")
    repo.commit("feat: fine")
    worse = repo.commit("feat: x.\nbody")
    result = repo.tool("check_commits.py", f"{base}..HEAD")
    assert result.returncode == 1
    assert result.stdout == ""
    assert lines(result.stderr) == [
        f"check_commits: 3 commits in {base}..HEAD",
        (
            f"check_commits: {bad[:12]}: header is not "
            "'type(scope)!: subject': 'Bad header'"
        ),
        f"check_commits: {worse[:12]}: subject ends with a period",
        (
            f"check_commits: {worse[:12]}: the header must be followed "
            "by a blank line"
        ),
    ]


def test_single_revision_checks_all_history(repo: Repo) -> None:
    repo.commit("feat: one")
    result = repo.tool("check_commits.py", "HEAD")
    assert result.returncode == 0
    assert lines(result.stderr) == ["check_commits: 2 commits in HEAD"]


def test_several_ranges(repo: Repo) -> None:
    first = repo.commit("feat: one")
    repo.commit("feat: two")
    result = repo.tool("check_commits.py", f"{first}..HEAD", "HEAD~1..HEAD")
    assert result.returncode == 0
    assert lines(result.stderr) == [
        f"check_commits: 1 commits in {first}..HEAD",
        "check_commits: 1 commits in HEAD~1..HEAD",
    ]


def test_empty_range(repo: Repo) -> None:
    result = repo.tool("check_commits.py", "HEAD..HEAD")
    assert result.returncode == 0
    assert lines(result.stderr) == ["check_commits: 0 commits in HEAD..HEAD"]


def test_merge_commit_is_rejected(repo: Repo) -> None:
    base = repo.git("rev-parse", "HEAD").strip()
    repo.git("switch", "--quiet", "--create", "topic")
    repo.write("topic.txt", "topic\n")
    repo.commit("feat: on the topic")
    repo.git("switch", "--quiet", "main")
    repo.write("main.txt", "main\n")
    repo.commit("fix: on main")
    repo.git(
        "merge",
        "--quiet",
        "--no-ff",
        "--no-edit",
        "-m",
        "chore: merge",
        "topic",
    )
    merge = repo.git("rev-parse", "HEAD").strip()
    result = repo.tool("check_commits.py", f"{base}..HEAD")
    assert result.returncode == 1
    assert lines(result.stderr) == [
        f"check_commits: 3 commits in {base}..HEAD",
        f"check_commits: {merge[:12]}: merge commit; history must be linear",
    ]


def test_unknown_revision_fails(repo: Repo) -> None:
    result = repo.tool("check_commits.py", "no-such-branch..HEAD")
    assert result.returncode == 1
    assert "CalledProcessError" in result.stderr


def test_runs_git_in_its_own_repository(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    result = repo.tool("check_commits.py", "HEAD", cwd=elsewhere)
    assert result.returncode == 0
    assert lines(result.stderr) == ["check_commits: 1 commits in HEAD"]


# --signatures: the allowed_signers file is .github/allowed_signers of the
# repository that holds the tool.


@pytest.fixture
def signed_repo(repo: Repo, maintainer: Key) -> Repo:
    repo.write(".github/allowed_signers", maintainer.allowed_signer)
    repo.write(".github/revoked_signers", REVOKED_SIGNERS)
    repo.commit("ci: trust the maintainer", key=maintainer)
    return repo


def test_signed_commits_pass(signed_repo: Repo, maintainer: Key) -> None:
    base = signed_repo.git("rev-parse", "HEAD~1").strip()
    signed_repo.commit("feat: signed", key=maintainer)
    result = signed_repo.tool(
        "check_commits.py", "--signatures", f"{base}..HEAD"
    )
    assert result.returncode == 0
    assert lines(result.stderr) == [
        f"check_commits: 2 commits in {base}..HEAD"
    ]


def test_unsigned_commit_fails(signed_repo: Repo) -> None:
    unsigned = signed_repo.commit("feat: unsigned")
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD~1..")
    assert result.returncode == 1
    assert lines(result.stderr) == [
        "check_commits: 1 commits in HEAD~1..",
        f"check_commits: {unsigned[:12]}: {NO_SIGNATURE}",
    ]


def test_commit_signed_by_unknown_key_fails(
    signed_repo: Repo, stranger: Key
) -> None:
    foreign = signed_repo.commit("feat: foreign", key=stranger)
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD~1..")
    assert result.returncode == 1
    assert lines(result.stderr) == [
        "check_commits: 1 commits in HEAD~1..",
        f"check_commits: {foreign[:12]}: {NO_SIGNATURE}",
    ]


def test_signature_and_message_problems_are_combined(
    signed_repo: Repo,
) -> None:
    initial = signed_repo.git("rev-list", "--max-parents=0", "HEAD").strip()
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD")
    assert result.returncode == 1
    assert lines(result.stderr) == [
        "check_commits: 2 commits in HEAD",
        f"check_commits: {initial[:12]}: {NO_SIGNATURE}",
    ]
    assert INITIAL_MESSAGE.startswith("build: ")


def test_signatures_not_checked_without_option(signed_repo: Repo) -> None:
    signed_repo.commit("feat: unsigned")
    result = signed_repo.tool("check_commits.py", "HEAD~1..")
    assert result.returncode == 0


def test_revoked_key_fails(signed_repo: Repo, maintainer: Key) -> None:
    """Revocation refuses every signature of the key, old ones included."""
    signed = signed_repo.commit("feat: signed", key=maintainer)
    signed_repo.write(".github/revoked_signers", maintainer.public + "\n")
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD~1..")
    assert result.returncode == 1
    assert lines(result.stderr) == [
        "check_commits: 1 commits in HEAD~1..",
        f"check_commits: {signed[:12]}: {NO_SIGNATURE}",
    ]


def test_revocation_list_must_exist(
    signed_repo: Repo, maintainer: Key
) -> None:
    signed_repo.commit("feat: signed", key=maintainer)
    (signed_repo.path / ".github" / "revoked_signers").unlink()
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD~1..")
    assert (result.returncode, result.stdout) == (1, "")
    assert lines(result.stderr) == [
        (
            "check_commits: .github/revoked_signers is missing; git would "
            "accept revoked keys"
        )
    ]
    assert signed_repo.tool("check_commits.py", "HEAD~1..").returncode == 0


@pytest.mark.parametrize(
    ("signer", "date", "valid"),
    [
        ("maintainer", "2026-03-01T00:00:00Z", True),
        ("maintainer", "2026-09-01T00:00:00Z", False),
        ("successor", "2026-09-01T00:00:00Z", True),
        ("successor", "2026-03-01T00:00:00Z", False),
    ],
)
def test_key_rotation_follows_the_validity_dates(  # noqa: PLR0913
    signed_repo: Repo,
    maintainer: Key,
    successor: Key,
    signer: str,
    date: str,
    *,
    valid: bool,
) -> None:
    """The maintainer's key retires on 2026-06-01; its successor starts."""
    signed_repo.write(
        ".github/allowed_signers",
        signer_line(maintainer, valid_before="20260601Z")
        + signer_line(successor, valid_after="20260601Z"),
    )
    signed_repo.commit("ci: rotate the key", key=maintainer, date=date)
    key = maintainer if signer == "maintainer" else successor
    commit = signed_repo.commit("feat: signed", key=key, date=date)
    result = signed_repo.tool("check_commits.py", "--signatures", "HEAD~1..")
    problems = (
        [] if valid else [f"check_commits: {commit[:12]}: {NO_SIGNATURE}"]
    )
    assert lines(result.stderr) == [
        "check_commits: 1 commits in HEAD~1..",
        *problems,
    ]
