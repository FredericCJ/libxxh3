# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of ci/delivery_metrics.sh, with a simulated GitHub CLI."""

import datetime
import json
import os
import pathlib
import subprocess

import pytest

import delivery_metrics
from tests.support import write_program
from tests.test_delivery_metrics import write_data

ROOT = pathlib.Path(delivery_metrics.__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "delivery_metrics.sh"
REPOSITORY = "o/r"

# gh as the script calls it: "gh api --paginate --slurp ENDPOINT" answers
# with the file of FAKE_ROOT that holds that endpoint's data. Every call
# goes to FAKE_LOG; FAKE_VERSION sets the version that gh reports.
FAKE_GH = """\
import json
import os
import pathlib
import re
import sys

arguments = sys.argv[1:]
root = pathlib.Path(os.environ["FAKE_ROOT"])
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(arguments) + "\\n")
if arguments == ["--version"]:
    print(f"gh version {os.environ['FAKE_VERSION']} (2026-12-04)")
    sys.exit(0)
if arguments[:3] != ["api", "--paginate", "--slurp"] or len(arguments) != 4:
    sys.exit(f"fake gh: unexpected {arguments}")
repository = "repos/" + os.environ["FAKE_REPOSITORY"]
routes = [
    (r"/pulls\\?state=closed&per_page=100", "pulls.json"),
    (r"/pulls/(\\d+)/commits\\?per_page=100", "pulls/{0}/commits.json"),
    (r"/issues/(\\d+)/timeline\\?per_page=100", "pulls/{0}/timeline.json"),
    (
        r"/actions/workflows/ci\\.yml/runs\\?created=[\\d-]+\\.\\.[\\d-]+"
        r"&per_page=100",
        "runs.json",
    ),
    (
        r"/actions/runs/(\\d+)/jobs\\?filter=latest&per_page=100",
        "jobs/{0}.json",
    ),
    (
        r"/issues\\?state=all&labels=bug&since=[\\d-]+T00:00:00Z"
        r"&per_page=100",
        "issues.json",
    ),
    (r"/releases\\?per_page=100", "releases.json"),
]
for pattern, name in routes:
    match = re.fullmatch(re.escape(repository) + pattern, arguments[3])
    if match:
        path = root / name.format(*match.groups())
        if not path.exists():
            sys.exit(f"fake gh: HTTP 404 for {arguments[3]}")
        print(path.read_text(encoding="utf-8"))
        sys.exit(0)
sys.exit(f"fake gh: unexpected endpoint {arguments[3]}")
"""


@pytest.fixture
def github(tmp_path: pathlib.Path) -> pathlib.Path:
    """What GitHub holds, as test_delivery_metrics describes it."""
    return write_data(tmp_path / "github")


def run(
    github: pathlib.Path, *arguments: str, version: str = "2.106.1"
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run the script with the fake gh; return its result and gh calls."""
    tmp = github.parent
    gh = write_program(tmp / "bin" / "gh", FAKE_GH)
    log = tmp / "gh.jsonl"
    log.write_text("", encoding="utf-8")
    done = subprocess.run(
        ["sh", str(SCRIPT), *arguments],
        env={
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOG": str(log),
            "FAKE_ROOT": str(github),
            "FAKE_REPOSITORY": REPOSITORY,
            "FAKE_VERSION": version,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    return done, calls


def endpoints(calls: list[list[str]]) -> list[str]:
    """Return the endpoints that the script read, in order."""
    prefix = f"repos/{REPOSITORY}/"
    return [call[3].removeprefix(prefix) for call in calls if call[0] == "api"]


def test_a_month_measured(github: pathlib.Path) -> None:
    work = github.parent / "work"
    done, calls = run(
        github,
        "--repository",
        REPOSITORY,
        "--since",
        "2026-11-01",
        "--until",
        "2026-12-01",
        str(work),
    )
    assert done.returncode == 0, done.stderr
    assert calls[0] == ["--version"]
    page = "per_page=100"
    assert endpoints(calls) == [
        f"pulls?state=closed&{page}",
        *(
            endpoint
            for number in (1, 2, 3, 6)
            for endpoint in (
                f"pulls/{number}/commits?{page}",
                f"issues/{number}/timeline?{page}",
            )
        ),
        # Pull request 2 was opened on 2026-10-30.
        f"actions/workflows/ci.yml/runs?created=2026-10-30..2026-12-01&{page}",
        *(
            f"actions/runs/{number}/jobs?filter=latest&{page}"
            for number in (101, 102, 104, 105, 106, 108, 110, 112)
        ),
        f"issues?state=all&labels=bug&since=2026-11-01T00:00:00Z&{page}",
        f"releases?{page}",
    ]
    lines = done.stdout.splitlines()
    assert lines[0] == (
        f"delivery_metrics: {REPOSITORY}, from 2026-11-01 up to 2026-12-01"
    )
    assert lines[-4:] == [
        "delivery_metrics: BR-1 Branch age: 4 of 4, median 2.5 h, p90 —",
        (
            "delivery_metrics: FB-1 Ready to first CI result: 3 of 4,"
            " median 9.0 min, p90 —"
        ),
        (
            "delivery_metrics: FB-2 Ready to passing final gate: 2 of 4,"
            " median 33.0 min, p90 —"
        ),
        (
            "delivery_metrics: CI-1 CI run duration: 8 of 10, median 5.5 min,"
            " p90 —"
        ),
    ]
    record = json.loads((work / "report.json").read_text())
    assert record["merged_without_gate"] == [3, 6]
    assert (
        (work / "report.md")
        .read_text()
        .startswith("# Delivery metrics, 2026-11-01 to 2026-11-30\n")
    )


def test_the_previous_month_by_default(github: pathlib.Path) -> None:
    before = delivery_metrics.previous_month(
        datetime.datetime.now(datetime.UTC).date()
    )
    done, calls = run(
        github, "--repository", REPOSITORY, str(github.parent / "work")
    )
    after = delivery_metrics.previous_month(
        datetime.datetime.now(datetime.UTC).date()
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[0] in {
        f"delivery_metrics: {REPOSITORY}, from {w.since} up to {w.until}"
        for w in (before, after)
    }
    assert endpoints(calls)[-2].startswith(
        tuple(
            f"issues?state=all&labels=bug&since={w.since}T00:00:00Z"
            for w in (before, after)
        )
    )


def test_a_missing_job_listing_stops_the_measure(
    github: pathlib.Path,
) -> None:
    (github / "jobs" / "110.json").unlink()
    done, _ = run(
        github,
        "--repository",
        REPOSITORY,
        "--since",
        "2026-11-01",
        "--until",
        "2026-12-01",
        str(github.parent / "work"),
    )
    assert done.returncode != 0
    assert "HTTP 404" in done.stderr
    assert not (github.parent / "work" / "report.md").exists()


def test_an_old_github_cli(github: pathlib.Path) -> None:
    done, calls = run(
        github,
        "--repository",
        REPOSITORY,
        str(github.parent / "work"),
        version="2.101.0",
    )
    assert done.returncode == 1
    assert "check_gh: gh 2.101.0 is older than 2.102.0" in done.stderr
    assert calls == [["--version"]]


@pytest.mark.parametrize(
    ("arguments", "status"),
    [
        (("--repository", REPOSITORY), 2),
        (("work",), 2),
        (("--repo", REPOSITORY, "work"), 2),
        (("--repository", "", "work"), 2),
        (("--repository", REPOSITORY, "--since", "2026-11-01", "work"), 2),
        (
            (
                "--repository",
                REPOSITORY,
                "--since",
                "2026-11-01",
                "--until",
                "2026-10-01",
                "work",
            ),
            2,
        ),
    ],
)
def test_usage_errors(
    github: pathlib.Path, arguments: tuple[str, ...], status: int
) -> None:
    done, calls = run(github, *arguments)
    assert done.returncode == status
    assert "usage:" in done.stderr or "error:" in done.stderr
    assert calls == []


def test_the_work_directory_must_be_new(github: pathlib.Path) -> None:
    (github.parent / "work").mkdir()
    done, calls = run(
        github, "--repository", REPOSITORY, str(github.parent / "work")
    )
    assert (done.returncode, calls) == (2, [])
    assert (
        done.stderr == f"delivery_metrics: {github.parent / 'work'} exists\n"
    )
