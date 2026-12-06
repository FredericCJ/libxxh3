#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Measure feedback time, delivery friction and escaped errors.

Usage:
  tools/delivery_metrics.py window [--since DATE --until DATE]
  tools/delivery_metrics.py pulls --since DATE --until DATE < PULLS
  tools/delivery_metrics.py first-day --since DATE --until DATE < PULLS
  tools/delivery_metrics.py runs --since DATE --until DATE < RUNS
  tools/delivery_metrics.py report --since DATE --until DATE
                                   --repository OWNER/NAME DIR

The window runs from 00:00 UTC on its first date up to, but not including,
00:00 UTC on its second date. window checks the two dates and prints them;
without dates, it prints those of the previous calendar month.

PULLS and RUNS are what "gh api --paginate --slurp" gives for the closed
pull requests and for the runs of the CI workflow. pulls prints the number
of each pull request merged in the window. first-day prints the day on
which the oldest of them was opened, or the first day of the window if
that is earlier: the CI runs of those pull requests start on that day at
the earliest. runs prints the id of each CI run created in the window that
passed or failed: the runs whose jobs the report counts.

report reads what ci/delivery_metrics.sh collected in DIR: pulls.json,
pulls/N/commits.json and pulls/N/timeline.json for each merged pull
request, runs.json, jobs/ID.json for each run of the window, issues.json
and releases.json. It writes DIR/report.md and DIR/report.json, and prints
one line per measure. doc/metrics.md defines the measures. Each figure
comes with the number of values that it summarizes, the population that
they come from and the window.

Exit status: 0 on success, 1 when the data is missing or malformed, 2 on a
usage error.
"""

import argparse
import dataclasses
import datetime
import json
import math
import pathlib
import re
import statistics
import sys
from typing import Any

DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
# The version that the bug report form asks for.
REPORTED_VERSION = re.compile(
    r"^### Version\s*\n\s*\n\s*v?(\S+)\s*$", re.MULTILINE
)
# The longest excerpt of an item in a message.
SHORT = 80
# Fewer values make a 90th percentile that is only the maximum.
P90_MINIMUM = 10
# Fewer failures make a ranking of the jobs noise.
RANKING_MINIMUM = 10
# A report that maintainers turned down, for whatever reason.
DISMISSED = frozenset({"duplicate", "invalid", "wontfix"})
COMPATIBILITY = "compatibility"
GATED = frozenset({"success", "failure"})
# The job that sums up the others: CI-2 counts its results.
GATE_JOB = "CI result"


class MetricsError(Exception):
    """Data that is missing or malformed."""


@dataclasses.dataclass(frozen=True)
class Window:
    """From 00:00 UTC on since, up to but not including until."""

    since: datetime.date
    until: datetime.date

    @property
    def start(self) -> datetime.datetime:
        """Return the first moment of the window."""
        return midnight(self.since)

    @property
    def end(self) -> datetime.datetime:
        """Return the first moment after the window."""
        return midnight(self.until)

    def holds(self, moment: datetime.datetime) -> bool:
        """Tell whether a moment falls in the window."""
        return self.start <= moment < self.end


@dataclasses.dataclass(frozen=True)
class Sample:
    """Durations, in seconds, drawn from a population."""

    measure: str
    name: str
    values: list[float]
    population: int
    of: str

    @property
    def median(self) -> float | None:
        """Return the median, or None for no value."""
        return statistics.median(self.values) if self.values else None

    @property
    def p90(self) -> float | None:
        """Return the nearest-rank 90th percentile, if there are enough."""
        if len(self.values) < P90_MINIMUM:
            return None
        ordered = sorted(self.values)
        return ordered[math.ceil(0.9 * len(ordered)) - 1]

    def record(self) -> dict[str, object]:
        """Return the sample as JSON data."""
        return {
            "measure": self.measure,
            "name": self.name,
            "count": len(self.values),
            "population": self.population,
            "of": self.of,
            "median_seconds": self.median,
            "p90_seconds": self.p90,
        }


@dataclasses.dataclass(frozen=True)
class Report:
    """Every measure of one window."""

    repository: str
    window: Window
    samples: list[Sample]
    merged: int
    ungated: list[int]
    outcomes: dict[str, int]
    jobs: dict[str, tuple[int, int]]
    issues: dict[str, int]


def midnight(day: datetime.date) -> datetime.datetime:
    """Return 00:00 UTC on a day."""
    return datetime.datetime.combine(day, datetime.time(), datetime.UTC)


def day_of(text: str) -> datetime.date:
    """Return the date that YYYY-MM-DD names."""
    if not DATE.fullmatch(text):
        message = f"not a date (YYYY-MM-DD): {text}"
        raise ValueError(message)
    try:
        return datetime.date.fromisoformat(text)
    except ValueError:
        message = f"not a date: {text}"
        raise ValueError(message) from None


def previous_month(today: datetime.date) -> Window:
    """Return the calendar month before the one of today."""
    first = today.replace(day=1)
    return Window((first - datetime.timedelta(days=1)).replace(day=1), first)


def moment(item: dict[str, Any], key: str) -> datetime.datetime:
    """Return the time stamp of an item, which must have one."""
    value = item.get(key)
    if not isinstance(value, str):
        message = f"no time stamp {key} in {short(item)}"
        raise MetricsError(message)
    try:
        stamp = datetime.datetime.fromisoformat(value)
    except ValueError as error:
        message = f"not a time stamp: {key} = {value}"
        raise MetricsError(message) from error
    if stamp.tzinfo is None:
        message = f"time stamp without a time zone: {key} = {value}"
        raise MetricsError(message)
    return stamp


def short(item: object) -> str:
    """Return the start of an item, for a message."""
    text = json.dumps(item, sort_keys=True)
    if len(text) <= SHORT:
        return text
    return text[: SHORT - 3] + "..."


def items(pages: object, key: str = "") -> list[dict[str, Any]]:
    """Return the items of pages that "gh api --paginate --slurp" gave.

    Pages are lists of items, or objects that hold their items under key.
    """
    if not isinstance(pages, list):
        message = "not a list of pages"
        raise MetricsError(message)
    found: list[dict[str, Any]] = []
    for page in pages:
        if key and not isinstance(page, dict):
            message = f"not a page of {key}: {short(page)}"
            raise MetricsError(message)
        entries = page.get(key) if key else page
        if not isinstance(entries, list):
            message = f"not a page of {key or 'items'}: {short(page)}"
            raise MetricsError(message)
        for entry in entries:
            if not isinstance(entry, dict):
                message = f"not an item: {short(entry)}"
                raise MetricsError(message)
            found.append(entry)
    return found


def complete_runs(pages: object) -> list[dict[str, Any]]:
    """Return the runs of the pages, which must hold all of them.

    GitHub lists at most 1,000 runs for a search by date: a longer listing
    would leave runs out without saying so.
    """
    runs = items(pages, "workflow_runs")
    first = pages[0] if isinstance(pages, list) and pages else {}
    total = first.get("total_count")
    if isinstance(total, int) and total > len(runs):
        message = (
            f"GitHub listed {len(runs)} of {total} runs: shorten the window"
        )
        raise MetricsError(message)
    return runs


def field(item: dict[str, Any], *path: str) -> Any:
    """Return a nested field of an item, which must have it."""
    value: Any = item
    for key in path:
        if not isinstance(value, dict) or key not in value:
            message = f"no field {'.'.join(path)} in {short(item)}"
            raise MetricsError(message)
        value = value[key]
    return value


def merged_pulls(
    pulls: list[dict[str, Any]], window: Window
) -> list[dict[str, Any]]:
    """Return the pull requests merged in the window, oldest merge first."""
    merged = [
        pull
        for pull in pulls
        if pull.get("merged_at") is not None
        and window.holds(moment(pull, "merged_at"))
    ]
    return sorted(merged, key=lambda pull: moment(pull, "merged_at"))


def ready_at(
    pull: dict[str, Any], timeline: list[dict[str, Any]]
) -> datetime.datetime:
    """Return when a pull request was last made ready for review."""
    ready = [
        moment(event, "created_at")
        for event in timeline
        if event.get("event") == "ready_for_review"
    ]
    return max(ready, default=moment(pull, "created_at"))


def first_commit(
    pull: dict[str, Any], commits: list[dict[str, Any]]
) -> datetime.datetime:
    """Return the committer date of the oldest commit of a pull request."""
    if not commits:
        message = f"pull request {pull.get('number')} has no commit"
        raise MetricsError(message)
    return min(
        moment(field(commit, "commit", "committer"), "date")
        for commit in commits
    )


def runs_of(
    pull: dict[str, Any], runs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Return the CI runs of a pull request, which may have been deleted.

    GitHub forgets which pull request a run belonged to once its branch is
    deleted: a run belongs to the pull request when it ran for the same
    branch of the same repository while the pull request was open.
    """
    branch = field(pull, "head", "ref")
    source = field(pull, "head", "repo", "full_name")
    opened = moment(pull, "created_at")
    merged = moment(pull, "merged_at")
    return [
        run
        for run in runs
        if run.get("event") == "pull_request"
        and run.get("head_branch") == branch
        and field(run, "head_repository", "full_name") == source
        and opened <= moment(run, "created_at") <= merged
    ]


def change_samples(
    directory: pathlib.Path,
    merged: list[dict[str, Any]],
    runs: list[dict[str, Any]],
) -> tuple[list[Sample], list[int]]:
    """Return the measures of the merged pull requests.

    Also return the pull requests merged without a successful CI run of
    their final head.
    """
    ages: list[float] = []
    first: list[float] = []
    gate: list[float] = []
    ungated: list[int] = []
    for pull in merged:
        number = field(pull, "number")
        base = directory / "pulls" / str(number)
        commits = items(load(base / "commits.json"))
        timeline = items(load(base / "timeline.json"))
        merged_at = moment(pull, "merged_at")
        ready = ready_at(pull, timeline)
        ages.append((merged_at - first_commit(pull, commits)).total_seconds())
        own = runs_of(pull, runs)
        results = [
            moment(run, "updated_at")
            for run in own
            if run.get("status") == "completed"
            and moment(run, "created_at") >= ready
        ]
        if results:
            first.append((min(results) - ready).total_seconds())
        passed = [
            moment(run, "updated_at")
            for run in own
            if run.get("conclusion") == "success"
            and run.get("head_sha") == field(pull, "head", "sha")
        ]
        if passed:
            # A head that passed while the pull request was a draft was
            # green as soon as it was ready.
            gate.append(max(0.0, (min(passed) - ready).total_seconds()))
        else:
            ungated.append(int(number))
    population = len(merged)
    of = "merged pull requests"
    return [
        Sample("BR-1", "Branch age", ages, population, of),
        Sample("FB-1", "Ready to first CI result", first, population, of),
        Sample("FB-2", "Ready to passing final gate", gate, population, of),
    ], ungated


def ci_samples(
    directory: pathlib.Path, runs: list[dict[str, Any]], window: Window
) -> tuple[Sample, dict[str, int], dict[str, tuple[int, int]]]:
    """Return the CI measures of the runs created in the window.

    These are the durations of the runs that passed or failed, the count
    of each conclusion, and, for each job, its failures and the runs in
    which it passed or failed.
    """
    own = [run for run in runs if window.holds(moment(run, "created_at"))]
    outcomes: dict[str, int] = {}
    durations: list[float] = []
    jobs: dict[str, tuple[int, int]] = {}
    for run in own:
        conclusion = str(run.get("conclusion") or run.get("status"))
        outcomes[conclusion] = outcomes.get(conclusion, 0) + 1
        if conclusion not in GATED:
            continue
        durations.append(
            (
                moment(run, "updated_at") - moment(run, "run_started_at")
            ).total_seconds()
        )
        path = directory / "jobs" / f"{field(run, 'id')}.json"
        for job in items(load(path), "jobs"):
            result = job.get("conclusion")
            name = str(field(job, "name"))
            if result not in GATED or name == GATE_JOB:
                continue
            failed, ran = jobs.get(name, (0, 0))
            jobs[name] = (failed + (result == "failure"), ran + 1)
    sample = Sample(
        "CI-1",
        "CI run duration",
        durations,
        len(own),
        "CI runs",
    )
    return sample, outcomes, jobs


def reported_version(issue: dict[str, Any]) -> str:
    """Return the version that a bug report names, or an empty string."""
    match = REPORTED_VERSION.search(str(issue.get("body") or ""))
    return match.group(1) if match else ""


def issue_counts(
    issues: list[dict[str, Any]],
    releases: list[dict[str, Any]],
    window: Window,
) -> dict[str, int]:
    """Count the bug reports opened in the window, by outcome."""
    published = {
        str(field(release, "tag_name")).removeprefix("v")
        for release in releases
        if release.get("draft") is False
    }
    counts = dict.fromkeys(
        ("reports", "dismissed", "open", "fixed", "escaped", "compatibility"),
        0,
    )
    for issue in issues:
        labels = {
            str(field(label, "name")) for label in issue.get("labels", [])
        }
        if (
            "pull_request" in issue
            or "bug" not in labels
            or not window.holds(moment(issue, "created_at"))
        ):
            continue
        counts["reports"] += 1
        if labels & DISMISSED or issue.get("state_reason") == "not_planned":
            counts["dismissed"] += 1
        elif issue.get("state") != "closed":
            counts["open"] += 1
        else:
            counts["fixed"] += 1
            if reported_version(issue) in published:
                counts["escaped"] += 1
                counts[COMPATIBILITY] += COMPATIBILITY in labels
    return counts


def load(path: pathlib.Path) -> object:
    """Read one JSON file of the collected data."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        message = f"{path}: {error}"
        raise MetricsError(message) from error


def measure(
    directory: pathlib.Path, repository: str, window: Window
) -> Report:
    """Compute every measure from the collected data."""
    pulls = items(load(directory / "pulls.json"))
    runs = complete_runs(load(directory / "runs.json"))
    merged = merged_pulls(pulls, window)
    changes, ungated = change_samples(directory, merged, runs)
    duration, outcomes, jobs = ci_samples(directory, runs, window)
    issues = items(load(directory / "issues.json"))
    releases = items(load(directory / "releases.json"))
    return Report(
        repository,
        window,
        [*changes, duration],
        len(merged),
        ungated,
        outcomes,
        jobs,
        issue_counts(issues, releases, window),
    )


def duration_text(seconds: float | None) -> str:
    """Return a duration for readers."""
    if seconds is None:
        return "—"
    minutes = seconds / 60
    if minutes < 120:  # noqa: PLR2004
        return f"{minutes:.1f} min"
    hours = minutes / 60
    if hours < 48:  # noqa: PLR2004
        return f"{hours:.1f} h"
    return f"{hours / 24:.1f} d"


def share(part: int, whole: int) -> str:
    """Return part of whole as a count and a percentage."""
    if whole == 0:
        return f"{part} of 0"
    return f"{part} of {whole} ({100 * part / whole:.0f} %)"


def job_lines(jobs: dict[str, tuple[int, int]]) -> list[str]:
    """Return the failures of each job, ranked only when they are enough."""
    failing = {name: value for name, value in jobs.items() if value[0]}
    total = sum(failed for failed, _ in failing.values())
    if not failing:
        return [f"No job failed, in {len(jobs)} jobs that ran."]
    if total >= RANKING_MINIMUM:
        order = sorted(failing, key=lambda name: (-failing[name][0], name))
        lead = f"{total} failures, most frequent first:"
    else:
        order = sorted(failing)
        lead = (
            f"{total} failures, fewer than {RANKING_MINIMUM}: listed by"
            " name, not ranked."
        )
    lines = [lead, "", "| Job | Failed runs |", "| --- | --- |"]
    lines += [f"| {name} | {share(*failing[name])} |" for name in order]
    return lines


def markdown(report: Report) -> str:
    """Return the report for readers."""
    window = report.window
    last = window.until - datetime.timedelta(days=1)
    lines = [
        f"# Delivery metrics, {window.since} to {last}",
        "",
        (
            f"Repository {report.repository}, from {window.since} 00:00 UTC up"
            f" to {window.until} 00:00 UTC. The measures are defined in"
            " `doc/metrics.md`. A 90th percentile needs at least"
            f" {P90_MINIMUM} values."
        ),
        "",
        "| Measure | Values | Population | Median | 90th percentile |",
        "| --- | --- | --- | --- | --- |",
    ]
    lines += [
        f"| {sample.measure} {sample.name} | {len(sample.values)} |"
        f" {sample.population} {sample.of} |"
        f" {duration_text(sample.median)} | {duration_text(sample.p90)} |"
        for sample in report.samples
    ]
    ungated = ", ".join(f"#{number}" for number in report.ungated)
    outcomes = report.outcomes
    gated = outcomes.get("success", 0) + outcomes.get("failure", 0)
    issues = report.issues
    lines += [
        "",
        "## Changes",
        "",
        "Merged without a successful CI run of their final head:"
        f" {share(len(report.ungated), report.merged)}"
        + (f": {ungated}." if ungated else "."),
        "",
        "## CI",
        "",
        "Conclusions of the CI runs created in the window: "
        + (
            ", ".join(f"{key} {outcomes[key]}" for key in sorted(outcomes))
            or "none"
        )
        + ".",
        "",
        (
            f"CI-2 Passed runs: {share(outcomes.get('success', 0), gated)} of"
            " the runs that passed or failed."
        ),
        "",
        (
            f"CI-3 Job failures, in the runs that passed or failed, {GATE_JOB}"
            " aside:"
        ),
        "",
        *job_lines(report.jobs),
        "",
        "## Escaped errors",
        "",
        (
            f"Bug reports opened in the window: {issues['reports']}; dismissed"
            f" {issues['dismissed']}, open {issues['open']}, fixed"
            f" {issues['fixed']}."
        ),
        "",
        (
            f"ES-1 Fixed defects found in a release: {issues['escaped']} of"
            f" {issues['fixed']} fixed."
        ),
        "",
        (
            "ES-2 Compatibility failures among them:"
            f" {issues['compatibility']} of {issues['escaped']}."
        ),
        "",
    ]
    return "\n".join(lines)


def record(report: Report) -> dict[str, object]:
    """Return the report as JSON data."""
    return {
        "repository": report.repository,
        "since": report.window.since.isoformat(),
        "until": report.window.until.isoformat(),
        "samples": [sample.record() for sample in report.samples],
        "merged": report.merged,
        "merged_without_gate": report.ungated,
        "run_conclusions": report.outcomes,
        "jobs": {
            name: {"failed": failed, "ran": ran}
            for name, (failed, ran) in sorted(report.jobs.items())
        },
        "issues": report.issues,
    }


def window_of(options: argparse.Namespace) -> Window:
    """Return the window of the options, checked."""
    if options.since is None and options.until is None:
        return previous_month(datetime.datetime.now(datetime.UTC).date())
    if options.since is None or options.until is None:
        message = "give both --since and --until, or neither"
        raise ValueError(message)
    window = Window(day_of(options.since), day_of(options.until))
    if window.until <= window.since:
        message = f"{options.until} does not follow {options.since}"
        raise ValueError(message)
    return window


def parse_arguments() -> argparse.Namespace:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").partition("\n")[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("window", "print the window"),
        ("pulls", "the pull requests merged in the window"),
        ("first-day", "the first day of their CI runs"),
        ("runs", "the CI runs of the window"),
        ("report", "compute the measures"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--since", help="first day, YYYY-MM-DD")
        command.add_argument("--until", help="day after the last one")
        if name == "report":
            command.add_argument("--repository", required=True)
            command.add_argument("directory", type=pathlib.Path)
    options = parser.parse_args()
    try:
        options.window = window_of(options)
    except ValueError as error:
        parser.error(str(error))
    if options.command != "window" and options.since is None:
        parser.error(f"{options.command} needs --since and --until")
    repository = getattr(options, "repository", None)
    if repository is not None and not REPOSITORY.fullmatch(repository):
        parser.error(f"not a repository: {repository}")
    return options


def run_command(options: argparse.Namespace) -> list[str]:
    """Run a command; return the lines to print."""
    window: Window = options.window
    if options.command == "window":
        return [f"{window.since} {window.until}"]
    if options.command in {"pulls", "first-day"}:
        merged = merged_pulls(items(json.load(sys.stdin)), window)
        if options.command == "pulls":
            return [str(field(pull, "number")) for pull in merged]
        opened = [moment(pull, "created_at").date() for pull in merged]
        return [str(min([window.since, *opened]))]
    if options.command == "runs":
        runs = complete_runs(json.load(sys.stdin))
        return [
            str(field(run, "id"))
            for run in runs
            if run.get("conclusion") in GATED
            and window.holds(moment(run, "created_at"))
        ]
    report = measure(options.directory, options.repository, window)
    options.directory.joinpath("report.md").write_text(
        markdown(report), encoding="utf-8"
    )
    options.directory.joinpath("report.json").write_text(
        json.dumps(record(report), indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return [
        f"delivery_metrics: {sample.measure} {sample.name}:"
        f" {len(sample.values)} of {sample.population},"
        f" median {duration_text(sample.median)},"
        f" p90 {duration_text(sample.p90)}"
        for sample in report.samples
    ]


def main() -> int:
    """Run a command; return its exit status."""
    options = parse_arguments()
    try:
        lines = run_command(options)
    except (OSError, ValueError, MetricsError) as error:
        print(f"delivery_metrics: {error}", file=sys.stderr)
        return 1
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
