# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/github_ci.py, against a simulated GitHub.

Callers: tools/release.py finish and tools/check_release.py --require-ci,
which ask whether "CI result" of ci.yml passed on a release commit.
"""

import json
import os
import pathlib

import pytest

import github_ci
from tests.support import FakeGitHub, write_program

COMMIT = "a" * 40
OTHER = "b" * 40
CHECK_URL = "https://github.example/check/"


def test_success(github: FakeGitHub) -> None:
    github.ci(COMMIT, "success")
    assert github_ci.ci_problem(COMMIT) is None
    runs = f"actions/runs?head_sha={COMMIT}&per_page=100"
    checks = (
        f"commits/{COMMIT}/check-runs"
        "?check_name=CI%20result&filter=all&per_page=100"
    )
    assert github.calls() == [
        ["api", f"repos/FredericCJ/libxxh3/{runs}"],
        ["api", f"repos/FredericCJ/libxxh3/{checks}"],
    ]


def test_no_run(github: FakeGitHub) -> None:
    github.ci(OTHER, "success")
    assert github_ci.ci_problem(COMMIT) == (
        f"no CI result check of .github/workflows/ci.yml ran on {COMMIT}"
    )


@pytest.mark.parametrize("conclusion", ["failure", "cancelled", "skipped"])
def test_failure(github: FakeGitHub, conclusion: str) -> None:
    github.ci(COMMIT, conclusion)
    assert github_ci.ci_problem(COMMIT) == (
        f"CI result concluded {conclusion} on {COMMIT}: {CHECK_URL}1"
    )


def test_still_running(github: FakeGitHub) -> None:
    github.ci(COMMIT, None)
    assert github_ci.ci_problem(COMMIT) == (
        f"CI result is in_progress on {COMMIT}: {CHECK_URL}1"
    )


def test_the_latest_run_decides(github: FakeGitHub) -> None:
    github.ci(COMMIT, "failure")
    github.ci(COMMIT, "success", event="push")
    assert github_ci.ci_problem(COMMIT) is None
    github.ci(COMMIT, "failure")
    assert github_ci.ci_problem(COMMIT) == (
        f"CI result concluded failure on {COMMIT}: {CHECK_URL}3"
    )


@pytest.mark.parametrize(
    "run",
    [
        {"workflow": ".github/workflows/release.yml"},
        {"workflow": ".github/workflows/docs.yml"},
        {"check": "CI / CI result"},
        {"check": "Conformance"},
        {"app": "some-other-app"},
    ],
    ids=["release-workflow", "docs-workflow", "nested", "job", "app"],
)
def test_other_checks_do_not_count(
    github: FakeGitHub, run: dict[str, str]
) -> None:
    github.ci(COMMIT, "success", **run)
    assert github_ci.ci_problem(COMMIT) == (
        f"no CI result check of .github/workflows/ci.yml ran on {COMMIT}"
    )


def test_a_success_elsewhere_does_not_hide_a_failure(
    github: FakeGitHub,
) -> None:
    github.ci(COMMIT, "failure")
    github.ci(COMMIT, "success", workflow=".github/workflows/release.yml")
    assert github_ci.ci_problem(COMMIT) == (
        f"CI result concluded failure on {COMMIT}: {CHECK_URL}1"
    )


def test_gh_failure(github: FakeGitHub) -> None:
    github.break_down()
    with pytest.raises(github_ci.GitHubError) as error:
        github_ci.ci_problem(COMMIT)
    assert str(error.value) == (
        "gh api GET repos/FredericCJ/libxxh3/actions/runs"
        f"?head_sha={COMMIT}&per_page=100 failed: gh: HTTP 502: Bad Gateway"
    )


def fake_answer(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, answer: str
) -> None:
    """Install a gh that prints answer to every call."""
    directory = tmp_path / "answer-bin"
    write_program(directory / "gh", f"print({answer!r})\n")
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")


def test_answer_that_is_not_json(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_answer(tmp_path, monkeypatch, "<html>")
    with pytest.raises(github_ci.GitHubError) as error:
        github_ci.ci_problem(COMMIT)
    assert "returned no JSON" in str(error.value)


@pytest.mark.parametrize(
    "answer",
    [{}, [], {"total_count": 0}, {"workflow_runs": [{}], "total_count": 1}],
)
def test_answer_of_another_shape(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch, answer: object
) -> None:
    fake_answer(tmp_path, monkeypatch, json.dumps(answer))
    with pytest.raises(github_ci.GitHubError) as error:
        github_ci.ci_problem(COMMIT)
    assert str(error.value).startswith(
        f"unexpected answer from GitHub about {COMMIT}: "
    )


def test_truncated_listing(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    answer = {"total_count": 101, "workflow_runs": []}
    fake_answer(tmp_path, monkeypatch, json.dumps(answer))
    with pytest.raises(github_ci.GitHubError) as error:
        github_ci.ci_problem(COMMIT)
    assert "lists 101 items, more than one page" in str(error.value)
