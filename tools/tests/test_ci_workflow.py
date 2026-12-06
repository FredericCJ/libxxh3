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
other than success. They also check repository-wide workflow rules,
among them the pinned inputs of the jobs: the container image, by digest,
and the Ubuntu archive snapshot.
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
DOCKERFILE = ROOT / "ci" / "docker" / "Dockerfile"
PINNED_IMAGE = re.compile(r"^(?P<tag>[\w.-]+:[\w.-]+)@sha256:[0-9a-f]{64}$")
INSTALL_DEPS = re.compile(r"ci/install_deps\.sh(?P<options>(?: --[\w-]+)*)")
# Jobs that follow the rolling inputs on purpose: (workflow, job).
ROLLING = {("upstream.yml", "rolling")}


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


def pinned_image() -> str:
    """Return the image that the development image is built from."""
    lines = DOCKERFILE.read_text(encoding="utf-8").splitlines()
    images = [line.split()[1] for line in lines if line.startswith("FROM ")]
    assert len(images) == 1
    assert PINNED_IMAGE.match(images[0])
    return images[0]


def job_scripts(job: dict[str, Any]) -> list[str]:
    return [str(step["run"]) for step in job.get("steps", []) if "run" in step]


def test_the_development_image_installs_from_the_snapshot() -> None:
    text = DOCKERFILE.read_text(encoding="utf-8")
    assert INSTALL_DEPS.findall(text) == [" --snapshot"]


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_containers_use_the_pinned_image(path: pathlib.Path) -> None:
    image = pinned_image()
    match = PINNED_IMAGE.match(image)
    assert match is not None
    for name, job in jobs(path).items():
        if "container" not in job:
            continue
        container = job["container"]
        if isinstance(container, dict):
            container = container["image"]
        if (path.name, name) in ROLLING:
            assert container == match.group("tag"), name
        else:
            assert container == image, name


@pytest.mark.parametrize("path", WORKFLOWS, ids=lambda path: path.name)
def test_packages_come_from_the_snapshot(path: pathlib.Path) -> None:
    for name, job in jobs(path).items():
        rolling = (path.name, name) in ROLLING
        for script in job_scripts(job):
            for options in INSTALL_DEPS.findall(script):
                assert ("--snapshot" in options) != rolling, (name, script)


def test_the_rolling_lane_installs_packages() -> None:
    for workflow, name in ROLLING:
        job = jobs(ROOT / ".github" / "workflows" / workflow)[name]
        scripts = job_scripts(job)
        assert any(INSTALL_DEPS.search(script) for script in scripts)


def test_a_release_needs_ci_on_the_tagged_commit() -> None:
    """The verify job asks GitHub whether CI passed before the tag."""
    verify = jobs(ROOT / ".github" / "workflows" / "release.yml")["verify"]
    assert verify["permissions"] == {
        "contents": "read",
        "checks": "read",
        "actions": "read",
    }
    check = next(step for step in verify["steps"] if step.get("id") == "check")
    assert check["run"] == (
        'python3 tools/check_release.py --require-ci "${TAG}"'
    )
    # The workflow's own read-only token, never a stored secret.
    assert check["env"] == {
        "TAG": "${{ github.ref_name }}",
        "GH_TOKEN": "${{ github.token }}",
    }
    installs = [step["run"] for step in verify["steps"] if "run" in step]
    assert "ci/install_deps.sh --snapshot base release" in installs
    assert verify["outputs"]["notes"] == "${{ steps.check.outputs.notes }}"


def test_release_notes_come_from_the_verified_section() -> None:
    publish = jobs(ROOT / ".github" / "workflows" / "release.yml")["publish"]
    assemble = next(
        step
        for step in publish["steps"]
        if step["name"] == "Assemble the assets"
    )
    assert assemble["env"]["NOTES"] == "${{ needs.verify.outputs.notes }}"
    assert 'check_changelog.py --notes "${NOTES}"' in assemble["run"]


def test_releases_are_published_through_a_checked_draft() -> None:
    """The publish job uses the pinned gh and tools/publish_release.py."""
    publish = jobs(ROOT / ".github" / "workflows" / "release.yml")["publish"]
    runs = [step.get("run", "") for step in publish["steps"]]
    assert any(
        'install_tools.sh --lock ci/gh.lock "${RUNNER_TEMP}/tools"' in run
        for run in runs
    )
    assert not any("gh release create" in run for run in runs)
    [step] = [
        step
        for step in publish["steps"]
        if "publish_release" in step.get("run", "")
    ]
    assert (
        'python3 tools/publish_release.py "$@" "${TAG}" dist/*' in step["run"]
    )
    assert step["env"]["TAG"] == "${{ github.ref_name }}"


def test_ci_inventories_the_archives_that_it_built() -> None:
    """The SBOM job gates CI and hands the inventory to the release."""
    workflow = jobs(ROOT / ".github" / "workflows" / "ci.yml")
    sbom = workflow["sbom"]
    assert set(sbom["needs"]) == {"package", "docs"}
    assert "sbom" in workflow[GATE]["needs"]
    runs = [step.get("run", "") for step in sbom["steps"]]
    assert "ci/run_job.sh sbom" in runs
    [upload] = [
        step
        for step in sbom["steps"]
        if step.get("uses", "").startswith("actions/upload-artifact@")
    ]
    assert upload["with"]["name"] == "package-sbom"


def test_a_release_attests_its_inventory() -> None:
    publish = jobs(ROOT / ".github" / "workflows" / "release.yml")["publish"]
    attest = {
        step["uses"].partition("@")[0]: step["with"]
        for step in publish["steps"]
        if step.get("uses", "").startswith("actions/attest")
    }
    assert attest["actions/attest-build-provenance"][
        "subject-path"
    ].split() == [
        "dist/*.tar.gz",
        "dist/*.spdx.json",
        "dist/*.md",
    ]
    assert attest["actions/attest"] == {
        "subject-path": "dist/*.tar.gz",
        "sbom-path": (
            "dist/libxxh3-${{ needs.verify.outputs.version }}.spdx.json"
        ),
    }


def test_ci_keeps_the_reports_that_a_release_publishes() -> None:
    """The release downloads package-*: the reports must be among them."""
    workflow = jobs(ROOT / ".github" / "workflows" / "ci.yml")
    uploads = {
        job: [
            step["with"]
            for step in workflow[job]["steps"]
            if step.get("uses", "").startswith("actions/upload-artifact@")
        ]
        for job in ("docs", "validation")
    }
    [noarch] = [u for u in uploads["docs"] if u["name"] == "package-noarch"]
    assert "build/packages/libxxh3-*-compliance.md" in noarch["path"].split()
    assert uploads["validation"] == [
        {
            "name": "package-validation",
            "path": "libxxh3-*-validation.md",
            "if-no-files-found": "error",
            "retention-days": 14,
        }
    ]


def test_a_release_is_verified_as_a_consumer_would() -> None:
    """After publishing, a fresh job verifies what GitHub serves."""
    workflow = jobs(ROOT / ".github" / "workflows" / "release.yml")
    job = workflow["verify-release"]
    assert job["needs"] == ["verify", "publish"]
    assert job["permissions"] == {
        "contents": "read",
        "attestations": "read",
    }
    runs = " ".join(step.get("run", "") for step in job["steps"])
    assert "ci/install_tools.sh --lock ci/gh.lock" in runs
    assert "ci/verify_release.sh" in runs
    assert '--commit "$(git rev-parse HEAD)"' in runs


def test_the_site_publishes_what_ci_and_the_releases_built() -> None:
    """docs.yml builds nothing; it runs only for trusted, successful runs."""
    workflow = load(ROOT / ".github" / "workflows" / "docs.yml")
    # YAML 1.1 reads the key "on" as the boolean true.
    document: Any = workflow
    triggers = document[True]
    assert triggers["workflow_run"] == {
        "workflows": ["CI", "Release"],
        "types": ["completed"],
    }
    assert "workflow_dispatch" in triggers
    site = workflow["jobs"]["site"]
    gate = " ".join(site["if"].split())
    for clause in (
        (
            "(github.event_name == 'workflow_dispatch' && "
            "github.ref == 'refs/heads/main')"
        ),
        "github.event.workflow_run.conclusion == 'success'",
        "github.event.workflow_run.event == 'push'",
        (
            "github.event.workflow_run.head_repository.full_name == "
            "github.repository"
        ),
        (
            "(github.event.workflow_run.path == '.github/workflows/ci.yml' && "
            "github.event.workflow_run.head_branch == 'main')"
        ),
        "github.event.workflow_run.path == '.github/workflows/release.yml'",
    ):
        assert clause in gate
    assert site["permissions"] == {
        "contents": "read",
        "actions": "read",
        "attestations": "read",
    }
    [checkout] = [
        step
        for step in site["steps"]
        if step.get("uses", "").startswith("actions/checkout@")
    ]
    assert checkout["with"] == {"ref": "main", "persist-credentials": False}
    runs = "\n".join(step.get("run", "") for step in site["steps"])
    assert "ci/docs_site.sh" in runs
    assert "cmake" not in runs
    assert "GITHUB_ENV" not in runs
    assert "GITHUB_PATH" not in runs
    deploy = workflow["jobs"]["deploy"]
    assert deploy["if"] == "needs.site.outputs.deploy == 'true'"
    assert deploy["permissions"] == {"pages": "write", "id-token": "write"}
    # The artifact that the site takes from CI outlives a quiet period.
    [docs_html] = [
        step["with"]
        for step in jobs(ROOT / ".github" / "workflows" / "ci.yml")["docs"][
            "steps"
        ]
        if step.get("with", {}).get("name") == "docs-html"
    ]
    assert docs_html["retention-days"] == 90


def test_the_metrics_only_read_and_report() -> None:
    """metrics.yml reads the repository; it commits and gates nothing."""
    path = ROOT / ".github" / "workflows" / "metrics.yml"
    workflow = load(path)
    document: Any = workflow
    triggers = document[True]
    assert triggers["schedule"] == [{"cron": "17 6 1 * *"}]
    assert set(triggers["workflow_dispatch"]["inputs"]) == {"since", "until"}
    assert workflow["concurrency"] == {
        "group": "metrics",
        "cancel-in-progress": False,
    }
    [job] = workflow["jobs"].values()
    assert job["permissions"] == {
        "contents": "read",
        "actions": "read",
        "pull-requests": "read",
        "issues": "read",
    }
    text = path.read_text(encoding="utf-8")
    assert "write" not in re.sub(r"#.*", "", text)
    runs = "\n".join(step.get("run", "") for step in job["steps"])
    assert "ci/delivery_metrics.sh" in runs
    for forbidden in (
        "${{",
        "GITHUB_ENV",
        "GITHUB_PATH",
        "git push",
        "git commit",
    ):
        assert forbidden not in runs, forbidden
    [measure] = [
        s for s in job["steps"] if "delivery_metrics" in s.get("run", "")
    ]
    assert measure["env"] == {
        "GH_TOKEN": "${{ github.token }}",
        "SINCE": "${{ inputs.since }}",
        "UNTIL": "${{ inputs.until }}",
    }
