# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Ask GitHub whether CI passed on a commit.

Not a command: tools/release.py and tools/check_release.py import it.
It runs gh api, so gh must be installed and authenticated: with gh auth
login on a workstation, with GH_TOKEN in a workflow, where the token
needs the checks: read and actions: read permissions.

The check that counts is the one that gates main: the job "CI result"
of the workflow .github/workflows/ci.yml, run on the exact commit for a
push or a pull request. The release workflow also runs ci.yml, as a
reusable workflow, but those check runs belong to a run of release.yml
and do not count. When CI ran on the commit more than once, the latest
"CI result" check run decides, whatever the earlier ones concluded.
"""

import json
import subprocess
import urllib.parse
from typing import Any

import check_changelog

REPOSITORY = check_changelog.REPOSITORY.removeprefix("https://github.com/")
CHECK = "CI result"
WORKFLOW = ".github/workflows/ci.yml"
# The most items that one page of the REST API returns.
PAGE = 100


class GitHubError(Exception):
    """gh failed, or GitHub answered something unexpected."""


def api(path: str, method: str = "GET", body: object = None) -> Any:
    """Return the JSON that gh api returns for a REST path.

    body, when given, is sent as JSON. An empty answer, such as that of a
    deletion, gives None.
    """
    command = ["gh", "api", path]
    if method != "GET":
        command[2:2] = ["--method", method]
    if body is not None:
        command += ["--input", "-"]
    result = subprocess.run(
        command,
        input=None if body is None else json.dumps(body),
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise GitHubError(
            f"gh api {method} {path} failed: {result.stderr.strip()}"
        )
    if not result.stdout.strip():
        return None
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise GitHubError(f"gh api {path} returned no JSON: {error}") from None


def listing(path: str, key: str) -> list[Any]:
    """Return the items of a one-page listing; refuse a truncated one."""
    answer = api(f"{path}&per_page={PAGE}")
    items = answer[key]
    if answer["total_count"] > len(items):
        raise GitHubError(
            f"{path} lists {answer['total_count']} items, more than one "
            "page; the check does not handle that"
        )
    return list(items)


def ci_suites(commit: str, repository: str) -> set[int]:
    """Return the check suites of the ci.yml runs on commit."""
    runs = listing(
        f"repos/{repository}/actions/runs?head_sha={commit}", "workflow_runs"
    )
    return {
        run["check_suite_id"]
        for run in runs
        if run["path"].partition("@")[0] == WORKFLOW
        and run["head_sha"] == commit
    }


def latest_check(commit: str, repository: str) -> dict[str, Any] | None:
    """Return the latest CI result check run of ci.yml on commit."""
    suites = ci_suites(commit, repository)
    name = urllib.parse.quote(CHECK)
    checks = listing(
        f"repos/{repository}/commits/{commit}/check-runs"
        f"?check_name={name}&filter=all",
        "check_runs",
    )
    ours: list[dict[str, Any]] = [
        check
        for check in checks
        if check["name"] == CHECK
        and check["head_sha"] == commit
        and check["app"]["slug"] == "github-actions"
        and check["check_suite"]["id"] in suites
    ]
    if not ours:
        return None
    return max(ours, key=lambda check: (check["started_at"], check["id"]))


def ci_problem(commit: str, repository: str = REPOSITORY) -> str | None:
    """Return why CI did not pass on commit, or None when it passed.

    Raise GitHubError when gh fails or the answer is unexpected.
    """
    try:
        return verdict(commit, repository)
    except (KeyError, TypeError, AttributeError) as error:
        raise GitHubError(
            f"unexpected answer from GitHub about {commit}: {error!r}"
        ) from None


def verdict(commit: str, repository: str) -> str | None:
    """Return why CI did not pass on commit, or None when it passed."""
    check = latest_check(commit, repository)
    if check is None:
        return f"no {CHECK} check of {WORKFLOW} ran on {commit}"
    if check["status"] != "completed":
        return f"{CHECK} is {check['status']} on {commit}: {check['html_url']}"
    if check["conclusion"] != "success":
        return (
            f"{CHECK} concluded {check['conclusion']} on {commit}: "
            f"{check['html_url']}"
        )
    return None
