# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of delivery_metrics.py: the window and each measure."""

import datetime
import json
import pathlib
import subprocess
import sys
from collections.abc import Callable

import pytest

import delivery_metrics

TOOL = pathlib.Path(delivery_metrics.__file__)
REPOSITORY = "o/r"
WINDOW = ("--since", "2026-11-01", "--until", "2026-12-01")
SHA = {name: name * 40 for name in "abcdef"}


def tool(*arguments: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *arguments],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def write(path: pathlib.Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def pull(  # noqa: PLR0913, PLR0917 - one argument per field of a fixture
    number: int,
    opened: str,
    merged: str | None,
    branch: str,
    head: str,
    source: str = REPOSITORY,
) -> dict[str, object]:
    return {
        "number": number,
        "created_at": opened,
        "merged_at": merged,
        "head": {"ref": branch, "sha": head, "repo": {"full_name": source}},
    }


def run(  # noqa: PLR0913, PLR0917 - one argument per field of a fixture
    number: int,
    created: str,
    updated: str,
    conclusion: str | None,
    head: str,
    branch: str = "main",
    event: str = "pull_request",
    source: str = REPOSITORY,
) -> dict[str, object]:
    return {
        "id": number,
        "event": event,
        "head_branch": branch,
        "head_sha": head,
        "head_repository": {"full_name": source},
        "status": "completed" if conclusion else "in_progress",
        "conclusion": conclusion,
        "created_at": created,
        "run_started_at": created,
        "updated_at": updated,
    }


def jobs(*results: tuple[str, str]) -> list[dict[str, object]]:
    return [
        {"total_count": len(results), "jobs": []},
        {
            "total_count": len(results),
            "jobs": [{"name": n, "conclusion": c} for n, c in results],
        },
    ]


def issue(
    created: str,
    labels: list[str],
    state: str = "closed",
    reason: str | None = "completed",
    version: str = "1.0.0",
) -> dict[str, object]:
    return {
        "created_at": created,
        "labels": [{"name": label} for label in labels],
        "state": state,
        "state_reason": reason,
        "body": f"### Version\n\n{version}\n\n### Platform\n\nx86_64\n",
    }


PULLS = [
    [
        pull(
            1,
            "2026-11-02T10:00:00Z",
            "2026-11-02T12:00:00Z",
            "feat/a",
            SHA["a"],
        ),
        pull(
            2,
            "2026-10-30T08:00:00Z",
            "2026-11-03T09:00:00Z",
            "fix/b",
            SHA["d"],
        ),
        pull(4, "2026-11-04T08:00:00Z", None, "feat/x", SHA["f"]),
    ],
    [
        pull(
            3,
            "2026-11-10T10:00:00Z",
            "2026-11-10T10:30:00Z",
            "docs/c",
            SHA["c"],
        ),
        pull(
            5, "2026-11-30T20:00:00Z", "2026-12-01T00:00:00Z", "ci/e", SHA["f"]
        ),
        pull(
            6,
            "2026-11-20T10:00:00Z",
            "2026-11-20T11:00:00Z",
            "feat/a",
            SHA["e"],
            source="x/r",
        ),
    ],
]
COMMITS = {
    1: ["2026-11-02T09:30:00Z", "2026-11-02T09:00:00Z"],
    2: ["2026-10-30T07:00:00Z"],
    3: ["2026-11-10T09:50:00Z"],
    6: ["2026-11-20T09:00:00Z"],
}
TIMELINES = {
    2: [
        {"event": "ready_for_review", "created_at": "2026-11-01T08:00:00Z"},
        {"event": "convert_to_draft", "created_at": "2026-11-02T08:00:00Z"},
        {"event": "ready_for_review", "created_at": "2026-11-03T08:00:00Z"},
    ],
}
RUNS = [
    run(101, "2026-11-02T10:01:00Z", "2026-11-02T10:11:00Z", "failure",
        SHA["b"], "feat/a"),
    run(102, "2026-11-02T11:00:00Z", "2026-11-02T11:06:00Z", "success",
        SHA["a"], "feat/a"),
    run(103, "2026-10-30T08:05:00Z", "2026-10-30T08:10:00Z", "success",
        SHA["d"], "fix/b"),
    run(104, "2026-11-03T08:01:00Z", "2026-11-03T08:09:00Z", "success",
        SHA["d"], "fix/b"),
    run(105, "2026-11-10T10:01:00Z", "2026-11-10T10:05:00Z", "success",
        SHA["b"], "docs/c"),
    run(106, "2026-11-20T10:10:00Z", "2026-11-20T10:15:00Z", "success",
        SHA["e"], "feat/a"),
    run(108, "2026-11-15T00:01:00Z", "2026-11-15T00:06:00Z", "success",
        SHA["a"], event="push"),
    run(109, "2026-11-16T00:00:00Z", "2026-11-16T00:01:00Z", "cancelled",
        SHA["a"], event="push"),
    run(110, "2026-11-17T00:00:00Z", "2026-11-17T00:10:00Z", "failure",
        SHA["a"], event="push"),
    run(111, "2026-11-18T00:00:00Z", "2026-11-18T00:01:00Z", None, SHA["a"]),
    # The final head of #3 passed, but only after #3 was merged.
    run(112, "2026-11-10T10:40:00Z", "2026-11-10T10:45:00Z", "success",
        SHA["c"], "docs/c"),
]  # fmt: skip
PASSED = (
    ("Build", "success"),
    ("Tooling", "success"),
    ("CI result", "success"),
)
JOBS = {
    101: jobs(
        ("Build", "success"),
        ("Tooling", "failure"),
        ("Benchmark", "skipped"),
        ("CI result", "failure"),
    ),
    110: jobs(
        ("Build", "failure"), ("Tooling", "success"), ("CI result", "failure")
    ),
    **{number: jobs(*PASSED) for number in (102, 104, 105, 106, 108, 112)},
}
ISSUES = [
    [
        issue("2026-11-05T00:00:00Z", ["bug", "compatibility"]),
        issue("2026-11-06T00:00:00Z", ["bug"], version="abc1234"),
        issue("2026-11-07T00:00:00Z", ["bug"], state="open", reason=None),
        issue("2026-11-08T00:00:00Z", ["bug", "duplicate"]),
        issue("2026-11-09T00:00:00Z", ["bug"], reason="not_planned"),
    ],
    [
        issue("2026-10-20T00:00:00Z", ["bug"]),
        issue("2026-11-11T00:00:00Z", ["bug"]) | {"pull_request": {}},
        issue("2026-11-12T00:00:00Z", ["enhancement"]),
        issue("2026-11-13T00:00:00Z", ["bug"], version="v1.1.0-rc.1"),
    ],
]
RELEASES = [
    [
        {"tag_name": "v1.0.0", "draft": False},
        {"tag_name": "v1.1.0-rc.1", "draft": True},
    ]
]


def runs_pages(runs: list[dict[str, object]]) -> list[dict[str, object]]:
    """Return runs as two pages of the GitHub listing."""
    return [
        {"total_count": len(runs), "workflow_runs": runs[:4]},
        {"total_count": len(runs), "workflow_runs": runs[4:]},
    ]


def write_data(directory: pathlib.Path) -> pathlib.Path:
    """Write what ci/delivery_metrics.sh would collect."""
    write(directory / "pulls.json", PULLS)
    for number, dates in COMMITS.items():
        commits = [{"commit": {"committer": {"date": d}}} for d in dates]
        write(directory / "pulls" / str(number) / "commits.json", [commits])
        write(
            directory / "pulls" / str(number) / "timeline.json",
            [TIMELINES.get(number, [])],
        )
    write(directory / "runs.json", runs_pages(RUNS))
    for number, pages in JOBS.items():
        write(directory / "jobs" / f"{number}.json", pages)
    write(directory / "issues.json", ISSUES)
    write(directory / "releases.json", RELEASES)
    return directory


def report(directory: pathlib.Path) -> subprocess.CompletedProcess[str]:
    return tool("report", *WINDOW, "--repository", REPOSITORY, str(directory))


def test_the_measures(tmp_path: pathlib.Path) -> None:
    done = report(write_data(tmp_path))
    assert done.returncode == 0, done.stderr
    record = json.loads((tmp_path / "report.json").read_text())
    hour = 3600.0
    assert record == {
        "repository": REPOSITORY,
        "since": "2026-11-01",
        "until": "2026-12-01",
        "samples": [
            # #1: 3 h, #2: 4 d 2 h, #3: 40 min, #6: 2 h.
            {
                "measure": "BR-1",
                "name": "Branch age",
                "count": 4,
                "population": 4,
                "of": "merged pull requests",
                "median_seconds": 2.5 * hour,
                "p90_seconds": None,
            },
            # #1: 11 min, #2: 9 min from its last ready, #3: 5 min. The run
            # of the same branch in another repository is not #6's.
            {
                "measure": "FB-1",
                "name": "Ready to first CI result",
                "count": 3,
                "population": 4,
                "of": "merged pull requests",
                "median_seconds": 540.0,
                "p90_seconds": None,
            },
            # #1: 66 min; #2: 0, its head passed while it was a draft; #3
            # passed on an older head only.
            {
                "measure": "FB-2",
                "name": "Ready to passing final gate",
                "count": 2,
                "population": 4,
                "of": "merged pull requests",
                "median_seconds": 3960.0 / 2,
                "p90_seconds": None,
            },
            # The runs of the window that passed or failed.
            {
                "measure": "CI-1",
                "name": "CI run duration",
                "count": 8,
                "population": 10,
                "of": "CI runs",
                "median_seconds": 330.0,
                "p90_seconds": None,
            },
        ],
        "merged": 4,
        "merged_without_gate": [3, 6],
        "run_conclusions": {
            "cancelled": 1,
            "failure": 2,
            "in_progress": 1,
            "success": 6,
        },
        "jobs": {
            "Build": {"failed": 1, "ran": 8},
            "Tooling": {"failed": 1, "ran": 8},
        },
        "issues": {
            "reports": 6,
            "dismissed": 2,
            "open": 1,
            "fixed": 3,
            "escaped": 1,
            "compatibility": 1,
        },
    }
    assert done.stdout.splitlines()[0] == (
        "delivery_metrics: BR-1 Branch age: 4 of 4, median 2.5 h, p90 —"
    )


def test_the_report_for_readers(tmp_path: pathlib.Path) -> None:
    done = report(write_data(tmp_path))
    assert done.returncode == 0, done.stderr
    text = (tmp_path / "report.md").read_text()
    lines = text.splitlines()
    assert lines[0] == "# Delivery metrics, 2026-11-01 to 2026-11-30"
    for line in (
        "| BR-1 Branch age | 4 | 4 merged pull requests | 2.5 h | — |",
        (
            "| FB-1 Ready to first CI result | 3 | 4 merged pull requests"
            " | 9.0 min | — |"
        ),
        "| CI-1 CI run duration | 8 | 10 CI runs | 5.5 min | — |",
        (
            "Merged without a successful CI run of their final head:"
            " 2 of 4 (50 %): #3, #6."
        ),
        (
            "Conclusions of the CI runs created in the window: cancelled 1,"
            " failure 2, in_progress 1, success 6."
        ),
        "CI-2 Passed runs: 6 of 8 (75 %) of the runs that passed or failed.",
        "2 failures, fewer than 10: listed by name, not ranked.",
        "| Build | 1 of 8 (12 %) |",
        "Bug reports opened in the window: 6; dismissed 2, open 1, fixed 3.",
        "ES-1 Fixed defects found in a release: 1 of 3 fixed.",
        "ES-2 Compatibility failures among them: 1 of 1.",
    ):
        assert line in lines, line
    assert "| CI result |" not in text


def test_an_empty_window(tmp_path: pathlib.Path) -> None:
    for name in ("pulls.json", "issues.json", "releases.json"):
        write(tmp_path / name, [[]])
    write(tmp_path / "runs.json", runs_pages([]))
    done = report(tmp_path)
    assert done.returncode == 0, done.stderr
    record = json.loads((tmp_path / "report.json").read_text())
    assert [s["median_seconds"] for s in record["samples"]] == [None] * 4
    text = (tmp_path / "report.md").read_text()
    assert "| BR-1 Branch age | 0 | 0 merged pull requests | — | — |" in text
    assert "No job failed, in 0 jobs that ran." in text
    assert "0 of 0." in text


def test_the_lists_that_the_collector_needs(tmp_path: pathlib.Path) -> None:
    pulls = json.dumps(PULLS)
    assert tool("pulls", *WINDOW, stdin=pulls).stdout.split() == [
        "1",
        "2",
        "3",
        "6",
    ]
    assert tool("first-day", *WINDOW, stdin=pulls).stdout == "2026-10-30\n"
    late = json.dumps([[PULLS[0][0]]])
    assert tool("first-day", *WINDOW, stdin=late).stdout == "2026-11-01\n"
    done = tool("runs", *WINDOW, stdin=json.dumps(runs_pages(RUNS)))
    assert done.stdout.split() == [
        "101",
        "102",
        "104",
        "105",
        "106",
        "108",
        "110",
        "112",
    ]
    assert not tmp_path.joinpath("report.md").exists()


def test_a_listing_that_github_cut_short(tmp_path: pathlib.Path) -> None:
    pages = runs_pages(RUNS)
    pages[0]["total_count"] = 1001
    done = tool("runs", *WINDOW, stdin=json.dumps(pages))
    assert (done.returncode, done.stderr) == (
        1,
        (
            "delivery_metrics: GitHub listed 11 of 1001 runs: shorten the"
            " window\n"
        ),
    )
    write_data(tmp_path)
    write(tmp_path / "runs.json", pages)
    assert "GitHub listed 11 of 1001 runs" in report(tmp_path).stderr


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        (
            lambda d: write(d / "pulls.json", {"items": []}),
            "not a list of pages",
        ),
        (
            lambda d: write(d / "runs.json", [[]]),
            "not a page of workflow_runs",
        ),
        (lambda d: write(d / "pulls.json", [[1]]), "not an item: 1"),
        (
            lambda d: (d / "pulls" / "3" / "commits.json").unlink(),
            "commits.json",
        ),
        (
            lambda d: write(d / "pulls" / "3" / "commits.json", [[]]),
            "has no commit",
        ),
        (
            lambda d: write(
                d / "pulls.json",
                [
                    [
                        pull(
                            7,
                            "2026-11-02T10:00:00Z",
                            "2026-11-03T10:00:00",
                            "b",
                            "s",
                        )
                    ]
                ],
            ),
            "time stamp without a time zone",
        ),
        (
            lambda d: write(
                d / "pulls.json",
                [[pull(7, "2026-11-02T10:00:00Z", "yesterday", "b", "s")]],
            ),
            "not a time stamp: merged_at = yesterday",
        ),
        (
            lambda d: write(d / "runs.json", runs_pages([{"id": 1}])),
            "no time stamp created_at",
        ),
        (lambda d: (d / "jobs" / "110.json").unlink(), "110.json"),
    ],
)
def test_data_that_is_not_what_github_gives(
    tmp_path: pathlib.Path,
    change: Callable[[pathlib.Path], object],
    problem: str,
) -> None:
    change(write_data(tmp_path))
    done = report(tmp_path)
    assert done.returncode == 1
    assert done.stderr.startswith("delivery_metrics: ")
    assert problem in done.stderr


def test_a_run_of_a_pull_request_needs_its_repository(
    tmp_path: pathlib.Path,
) -> None:
    write_data(tmp_path)
    runs = [
        {k: v for k, v in r.items() if k != "head_repository"} for r in RUNS
    ]
    write(tmp_path / "runs.json", runs_pages(runs))
    done = report(tmp_path)
    assert done.returncode == 1
    assert "no field head_repository.full_name" in done.stderr


@pytest.mark.parametrize(
    ("arguments", "problem"),
    [
        (("window", "--since", "2026-11-01"), "give both --since and --until"),
        (
            ("window", "--since", "2026-11-01", "--until", "2026-11-01"),
            "2026-11-01 does not follow 2026-11-01",
        ),
        (
            ("window", "--since", "2026-11-1", "--until", "2026-12-01"),
            "not a date",
        ),
        (
            ("window", "--since", "2026-02-30", "--until", "2026-03-01"),
            "not a date: 2026-02-30",
        ),
        (("pulls",), "pulls needs --since and --until"),
        (
            ("report", *WINDOW, "--repository", "o/r/x", "d"),
            "not a repository: o/r/x",
        ),
    ],
)
def test_usage_errors(arguments: tuple[str, ...], problem: str) -> None:
    done = tool(*arguments)
    assert done.returncode == 2
    assert problem in done.stderr


def test_the_window() -> None:
    done = tool("window", *WINDOW)
    assert done.stdout == "2026-11-01 2026-12-01\n"
    since, until = tool("window").stdout.split()
    assert since.endswith("-01")
    assert until.endswith("-01")
    assert delivery_metrics.previous_month(
        datetime.date(2026, 1, 15)
    ) == delivery_metrics.Window(
        datetime.date(2025, 12, 1), datetime.date(2026, 1, 1)
    )
    assert delivery_metrics.previous_month(
        datetime.date(2026, 3, 1)
    ) == delivery_metrics.Window(
        datetime.date(2026, 2, 1), datetime.date(2026, 3, 1)
    )


def sample(count: int) -> delivery_metrics.Sample:
    values = [float(value) for value in range(count, 0, -1)]
    return delivery_metrics.Sample("X-1", "x", values, count, "things")


def test_the_median_and_the_90th_percentile() -> None:
    assert (sample(0).median, sample(0).p90) == (None, None)
    assert (sample(3).median, sample(3).p90) == (2.0, None)
    assert (sample(4).median, sample(4).p90) == (2.5, None)
    # Nearest rank: the ceil(0.9 n)-th smallest value.
    assert (sample(9).median, sample(9).p90) == (5.0, None)
    assert sample(10).p90 == 9.0
    assert sample(11).p90 == 10.0
    assert sample(20).p90 == 18.0


def test_jobs_are_ranked_only_with_enough_failures() -> None:
    lines = delivery_metrics.job_lines
    assert lines({"b": (0, 3)}) == ["No job failed, in 1 jobs that ran."]
    few = lines({"b": (5, 9), "a": (4, 9), "c": (0, 9)})
    assert few[0] == "9 failures, fewer than 10: listed by name, not ranked."
    assert few[4:] == ["| a | 4 of 9 (44 %) |", "| b | 5 of 9 (56 %) |"]
    many = lines({"a": (4, 9), "c": (6, 9), "b": (4, 9)})
    assert many[0] == "14 failures, most frequent first:"
    assert many[4:] == [
        "| c | 6 of 9 (67 %) |",
        "| a | 4 of 9 (44 %) |",
        "| b | 4 of 9 (44 %) |",
    ]


@pytest.mark.parametrize(
    ("seconds", "text"),
    [
        (None, "—"),
        (59.0, "1.0 min"),
        (7199.0, "120.0 min"),
        (7200.0, "2.0 h"),
        (172799.0, "48.0 h"),
        (172800.0, "2.0 d"),
    ],
)
def test_durations_for_readers(seconds: float | None, text: str) -> None:
    assert delivery_metrics.duration_text(seconds) == text
