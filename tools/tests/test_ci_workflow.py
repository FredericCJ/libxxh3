# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Policy tests of the GitHub Actions workflows.

The required status check of the repository is the "CI result" job of
ci.yml. These tests pin down what it means: it waits for every gating
job, it runs even when one of them fails, and it rejects every outcome
other than success. They also check repository-wide workflow rules.
"""

import pathlib
import re
import shutil
import subprocess
from typing import Any

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))
GATE = "ci-ok"
# Jobs of ci.yml that deliberately do not gate a change, with the reason.
NON_GATING = {
    "bench": "runs on main only and measures, it does not verify",
}
PINNED_ACTION = re.compile(r"^[\w.-]+/[\w./-]+@[0-9a-f]{40}$")


def load(path: pathlib.Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as stream:
        document = yaml.safe_load(stream)
    assert isinstance(document, dict)
    return document


def jobs(path: pathlib.Path) -> dict[str, dict[str, Any]]:
    found = load(path)["jobs"]
    assert isinstance(found, dict)
    return found


def gate_script() -> str:
    steps = jobs(ROOT / ".github" / "workflows" / "ci.yml")[GATE]["steps"]
    scripts = [step["run"] for step in steps if "run" in step]
    assert len(scripts) == 1
    script = scripts[0]
    assert isinstance(script, str)
    return script


def test_ci_result_is_named_for_the_required_check() -> None:
    gate = jobs(ROOT / ".github" / "workflows" / "ci.yml")[GATE]
    assert gate["name"] == "CI result"


def test_ci_result_needs_every_gating_job() -> None:
    ci_jobs = jobs(ROOT / ".github" / "workflows" / "ci.yml")
    gating = set(ci_jobs) - {GATE} - set(NON_GATING)
    assert set(ci_jobs[GATE]["needs"]) == gating
    assert set(NON_GATING) <= set(ci_jobs)


def test_ci_result_runs_when_a_needed_job_fails() -> None:
    gate = jobs(ROOT / ".github" / "workflows" / "ci.yml")[GATE]
    assert gate["if"] == "always()"


SHELLS = [
    pytest.param(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail"], id="bash"
    ),
    pytest.param(["sh", "-e"], id="sh"),
]


@pytest.mark.parametrize("shell", SHELLS)
@pytest.mark.parametrize(
    ("results", "status"),
    [
        ("success", 0),
        ("success success success", 0),
        ("", 1),
        ("failure", 1),
        ("success cancelled", 1),
        ("skipped success", 1),
        ("success success failure", 1),
    ],
)
def test_ci_result_accepts_only_success(
    tmp_path: pathlib.Path, shell: list[str], results: str, status: int
) -> None:
    if shutil.which(shell[0]) is None:
        pytest.skip(f"{shell[0]} is not installed")
    script = tmp_path / "gate.sh"
    script.write_text(gate_script(), encoding="utf-8")
    done = subprocess.run(
        [*shell, str(script)],
        env={"PATH": "/usr/bin:/bin", "RESULTS": results},
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == status, done.stdout + done.stderr


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_top_level_permissions_are_read_only(path: pathlib.Path) -> None:
    assert load(path)["permissions"] == {"contents": "read"}


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_every_job_has_a_timeout(path: pathlib.Path) -> None:
    for name, job in jobs(path).items():
        if "uses" in job:
            continue
        assert isinstance(job.get("timeout-minutes"), int), name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_actions_are_pinned_to_a_commit(path: pathlib.Path) -> None:
    for name, job in jobs(path).items():
        uses = job.get("uses")
        if uses is not None:
            assert uses.startswith("./.github/workflows/"), name
        for step in job.get("steps", []):
            if "uses" in step:
                assert PINNED_ACTION.match(step["uses"]), (name, step)


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_checkouts_do_not_keep_credentials(path: pathlib.Path) -> None:
    for name, job in jobs(path).items():
        for step in job.get("steps", []):
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                options = step.get("with", {})
                assert options.get("persist-credentials") is False, name
