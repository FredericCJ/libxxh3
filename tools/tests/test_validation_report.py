# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/validation_report.py.

Callers: ci/run_job.sh runs collect after each workflow preset that runs
the test suite; render merges the evidence of several jobs. The JUnit
reports have the shape that CTest 4.2 writes; the facts are those that
cmake/Xxh3Evidence.cmake writes.
"""

import json
import pathlib
from typing import Any
from xml.sax.saxutils import escape

import pytest

import check_dist
import version_source
from tests.support import Repo, create_repo

COMMIT = "0123456789abcdef0123456789abcdef01234567"
KERNELS = ["scalar", "sse2", "avx2", "avx512"]
PRESETS = {
    "version": 6,
    "configurePresets": [
        {
            "name": "base",
            "hidden": True,
            "binaryDir": "${sourceDir}/out/${presetName}",
        },
        {"name": "x86", "inherits": "base"},
    ],
    "testPresets": [
        {"name": "test-base", "hidden": True, "environment": {"A": "base"}},
        {"name": "x86", "configurePreset": "x86", "inherits": ["test-base"]},
        {
            "name": "x86-avx512",
            "configurePreset": "x86",
            "inherits": ["test-base"],
            "environment": {
                "QEMU_CPU": "max",
                "XXH3_TEST_REQUIRE_BACKENDS": "avx512",
            },
        },
        {
            "name": "x86-gates",
            "configurePreset": "x86",
            "inherits": ["test-base"],
            "filter": {"include": {"label": "^gate$"}},
        },
    ],
    "workflowPresets": [
        {
            "name": "ci-x86",
            "steps": [
                {"type": "configure", "name": "x86"},
                {"type": "build", "name": "x86"},
                {"type": "test", "name": "x86"},
                {"type": "test", "name": "x86-avx512"},
            ],
        },
        {
            "name": "ci-gates",
            "steps": [
                {"type": "configure", "name": "x86"},
                {"type": "test", "name": "x86-gates"},
            ],
        },
    ],
}
FACTS = {
    "schema": 1,
    "version": "1.1.0-rc.1",
    "system": "Linux",
    "processor": "x86_64",
    "compilers": "C GNU 15.2.0, C++ GNU 15.2.0",
    "cmake": "4.2.3",
    "build_type": "Release",
    "c_flags": "",
    "oracle": "xxHash 0.8.3, commit e626a72",
    "options": [],
    "kernels": KERNELS,
    "emulator": [],
    "launcher": [],
}
CPUINFO = "processor\t: 0\nmodel name\t: Fake CPU @ 3.0GHz\nflags\t: sse2\n"


def evidence(active: str, available: list[str], required: list[str]) -> str:
    document = {
        "library": "1.1.0-rc.1",
        "active": active,
        "available": available,
        "required": required,
    }
    return "evidence: " + json.dumps(document) + "\n"


NATIVE = [
    ("api", "passed", ""),
    ("evidence", "passed", evidence("avx2", KERNELS[:3], [])),
    ("regression.auto", "passed", ""),
    ("regression.shared", "passed", ""),
    ("regression.scalar", "passed", ""),
    ("regression.sse2", "passed", ""),
    ("regression.avx2", "passed", ""),
    ("regression.avx512", "skipped", "SKIP: avx512\n"),
]
EMULATED = [
    ("evidence", "passed", evidence("avx512", KERNELS, ["avx512"])),
    ("regression.auto", "passed", ""),
    ("reference.avx512", "passed", ""),
]


def junit(cases: list[tuple[str, str, str]]) -> str:
    """Return a JUnit report as CTest writes it."""
    parts = ['<?xml version="1.0" encoding="UTF-8"?>\n<testsuite name="x">\n']
    for name, status, output in cases:
        state = "notrun" if status == "skipped" else "run"
        parts.append(f'<testcase name="{name}" status="{state}">\n')
        if status == "skipped":
            parts.append('<skipped message="SKIP_RETURN_CODE=77"/>\n')
        if status == "failed":
            parts.append('<failure message="Failed"/>\n')
        parts.append(f"<system-out>{escape(output)}</system-out>\n")
        parts.append("</testcase>\n")
    parts.append("</testsuite>\n")
    return "".join(parts)


def project(
    tmp_path: pathlib.Path,
    reports: dict[str, list[tuple[str, str, str]]],
    facts: dict[str, Any] | None = None,
) -> Repo:
    """Return a repository with the presets and a build that ran."""
    files = {
        "CMakePresets.json": json.dumps(PRESETS),
        "out/x86/validation-build.json": json.dumps(facts or FACTS),
        "cpuinfo": CPUINFO,
    }
    for preset, cases in reports.items():
        files[f"out/x86/junit-{preset}.xml"] = junit(cases)
    return create_repo(tmp_path / "repo", files)


def collect(repo: Repo, workflow: str = "ci-x86") -> tuple[int, str, Any]:
    """Run collect; return its status, its errors and its document."""
    output = repo.path / "evidence" / "x86.json"
    result = repo.tool(
        "validation_report.py",
        "collect",
        f"--workflow={workflow}",
        "--job=x86",
        f"--commit={COMMIT}",
        f"--cpuinfo={repo.path / 'cpuinfo'}",
        f"--output={output}",
    )
    document = (
        json.loads(output.read_text(encoding="utf-8"))
        if output.exists()
        else None
    )
    return result.returncode, result.stderr, document


def test_collects_the_runs_of_a_workflow(tmp_path: pathlib.Path) -> None:
    repo = project(tmp_path, {"x86": NATIVE, "x86-avx512": EMULATED})
    code, stderr, document = collect(repo)
    assert (code, stderr) == (0, "")
    assert document["commit"] == COMMIT
    assert document["host"]["cpu"] == "Fake CPU @ 3.0GHz"
    assert document["build"] == FACTS
    native, emulated = document["runs"]
    assert native["test_preset"] == "x86"
    assert native["environment"] == {"A": "base"}
    assert native["evidence"]["active"] == "avx2"
    # The selected kernel counts for regression.auto; avx512 was skipped.
    assert native["exercised"] == ["scalar", "sse2", "avx2"]
    assert native["tests"] == {"passed": 7, "skipped": 1, "failed": 0}
    assert emulated["environment"] == {
        "A": "base",
        "QEMU_CPU": "max",
        "XXH3_TEST_REQUIRE_BACKENDS": "avx512",
    }
    assert emulated["exercised"] == ["avx512"]


def test_rejects_a_required_kernel_that_did_not_run(
    tmp_path: pathlib.Path,
) -> None:
    skipped = [
        ("evidence", "passed", evidence("avx2", KERNELS[:3], ["avx512"])),
        ("regression.avx512", "skipped", ""),
    ]
    repo = project(tmp_path, {"x86": NATIVE, "x86-avx512": skipped})
    code, stderr, document = collect(repo)
    assert (code, document) == (1, None)
    assert stderr.endswith(
        "junit-x86-avx512.xml: required kernels not exercised: avx512\n"
    )


def test_rejects_a_run_without_evidence(tmp_path: pathlib.Path) -> None:
    repo = project(tmp_path, {"x86": NATIVE[2:], "x86-avx512": EMULATED})
    code, stderr, _ = collect(repo)
    assert code == 1
    assert stderr.endswith("junit-x86.xml: no evidence line\n")


def test_accepts_a_filtered_run_without_evidence(
    tmp_path: pathlib.Path,
) -> None:
    repo = project(tmp_path, {"x86-gates": [("gate.format", "passed", "")]})
    code, stderr, document = collect(repo, "ci-gates")
    assert (code, stderr) == (0, "")
    (run,) = document["runs"]
    assert (run["filtered"], run["evidence"], run["exercised"]) == (
        True,
        None,
        [],
    )


def test_counts_a_failed_evidence_test_as_no_evidence(
    tmp_path: pathlib.Path,
) -> None:
    failed = [("evidence", "failed", evidence("avx2", KERNELS, []))]
    repo = project(tmp_path, {"x86": failed, "x86-avx512": EMULATED})
    code, stderr, _ = collect(repo)
    assert code == 1
    assert stderr.endswith("junit-x86.xml: no evidence line\n")


@pytest.mark.parametrize(
    ("reports", "facts", "message"),
    [
        ({"x86": NATIVE}, None, "junit-x86-avx512.xml: No such file"),
        (
            {"x86": NATIVE, "x86-avx512": EMULATED},
            {**FACTS, "kernels": "scalar"},
            "validation-build.json: no list 'kernels'",
        ),
        (
            {"x86": NATIVE, "x86-avx512": EMULATED},
            {**FACTS, "schema": 2},
            "validation-build.json: schema 2",
        ),
    ],
    ids=["missing-report", "malformed-facts", "unknown-schema"],
)
def test_rejects_incomplete_evidence(
    tmp_path: pathlib.Path,
    reports: dict[str, list[tuple[str, str, str]]],
    facts: dict[str, Any] | None,
    message: str,
) -> None:
    code, stderr, document = collect(project(tmp_path, reports, facts))
    assert (code, document) == (1, None)
    assert message in stderr


def test_rejects_a_workflow_without_tests(tmp_path: pathlib.Path) -> None:
    repo = project(tmp_path, {})
    presets = json.loads(repo.read("CMakePresets.json"))
    presets["workflowPresets"][1]["steps"].pop()
    repo.write("CMakePresets.json", json.dumps(presets))
    code, stderr, _ = collect(repo, "ci-gates")
    assert code == 1
    assert stderr == "validation_report: workflow ci-gates: no test step\n"


def test_describes_an_arm_host(tmp_path: pathlib.Path) -> None:
    repo = project(tmp_path, {"x86": NATIVE, "x86-avx512": EMULATED})
    repo.write("cpuinfo", "CPU implementer\t: 0x41\nCPU part\t: 0xd49\n")
    _, _, document = collect(repo)
    assert document["host"]["cpu"] == "CPU implementer 0x41, part 0xd49"


def evidence_files(
    tmp_path: pathlib.Path, *changes: dict[str, Any]
) -> tuple[Repo, list[pathlib.Path]]:
    """Return evidence documents collected once, then changed."""
    repo = project(tmp_path, {"x86": NATIVE, "x86-avx512": EMULATED})
    _, _, document = collect(repo)
    paths = []
    for index, change in enumerate(changes):
        path = tmp_path / f"evidence-{index}.json"
        changed = json.loads(json.dumps(document))
        for key, value in change.items():
            target = changed
            *parents, last = key.split(".")
            for parent in parents:
                target = target[int(parent) if parent.isdigit() else parent]
            target[last] = value
        path.write_text(json.dumps(changed), encoding="utf-8")
        paths.append(path)
    return repo, paths


def render(
    repo: Repo, paths: list[pathlib.Path], *options: str
) -> tuple[int, str, str | None]:
    """Run render; return its status, its errors and its report."""
    output = repo.path / "validation.md"
    result = repo.tool(
        "validation_report.py",
        "render",
        f"--output={output}",
        *options,
        *map(str, paths),
    )
    text = output.read_text(encoding="utf-8") if output.exists() else None
    return result.returncode, result.stderr, text


def test_renders_one_row_per_run_and_the_kernel_coverage(
    tmp_path: pathlib.Path,
) -> None:
    repo, paths = evidence_files(
        tmp_path,
        {"job": "x86"},
        {
            "job": "x86-sde",
            "build.launcher": ["sde64", "-skx", "--"],
            "build.options": ["SIMD off|on"],
        },
    )
    code, stderr, text = render(repo, paths, "--require-every-kernel")
    assert (code, stderr) == (0, "")
    assert text is not None
    lines = text.splitlines()
    assert lines[0] == "# Validation evidence of libxxh3 1.1.0-rc.1"
    assert lines[2] == (
        f"Commit `{COMMIT}`: 4 test runs in 2 jobs; 20 tests passed, "
        "2 skipped, 0 failed."
    )
    assert lines[4] == (
        "Oracle of the reference tests: xxHash 0.8.3, commit e626a72."
    )
    # The release checks read the version and commit of this report.
    version = version_source.parse("1.1.0-rc.1")
    assert version is not None
    report = check_dist.Asset(repo.path / "validation.md", "validation")
    assert check_dist.report_commit(report, version) == COMMIT
    assert (
        "| x86 | x86 | x86_64 | Fake CPU @ 3.0GHz | native "
        "| C GNU 15.2.0, C++ GNU 15.2.0; CMake 4.2.3 | - "
        "| scalar, sse2, avx2, avx512 "
        "| avx2 | scalar, sse2, avx2 | 7 passed, 1 skipped |"
    ) in lines
    # QEMU_CPU matters only under an emulator or a launcher.
    assert "| x86 | x86-avx512 | x86_64 | Fake CPU @ 3.0GHz | native |" in text
    assert (
        "| x86-sde | x86 | x86_64 | Fake CPU @ 3.0GHz | sde64 -skx -- |"
        in (text)
    )
    assert "| sde64 -skx -- (QEMU_CPU=max) |" in text
    assert "| SIMD off\\|on |" in text
    assert "| avx512 | 2 | x86/x86-avx512, x86-sde/x86-avx512 |" in lines
    assert "| scalar | 2 | x86/x86, x86-sde/x86 |" in lines


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"commit": "f" * 40}, "the evidence is of several commits"),
        ({"build.version": "1.1.0"}, "the evidence is of several versions"),
    ],
    ids=["commits", "versions"],
)
def test_rejects_evidence_of_different_builds(
    tmp_path: pathlib.Path, change: dict[str, Any], message: str
) -> None:
    repo, paths = evidence_files(tmp_path, {}, change)
    code, stderr, text = render(repo, paths)
    assert (code, text) == (1, None)
    assert message in stderr


def test_reports_failed_tests(tmp_path: pathlib.Path) -> None:
    repo, paths = evidence_files(
        tmp_path, {"runs.0.tests": {"passed": 1, "skipped": 0, "failed": 2}}
    )
    code, stderr, text = render(repo, paths)
    assert code == 1
    assert stderr == "validation_report: 2 tests failed\n"
    assert text is not None
    assert "| 1 passed, 0 skipped, **2 failed** |" in text


def test_requires_every_compiled_kernel_to_run(
    tmp_path: pathlib.Path,
) -> None:
    repo, paths = evidence_files(tmp_path, {"runs.1.exercised": []})
    code, stderr, text = render(repo, paths, "--require-every-kernel")
    assert code == 1
    assert stderr == (
        "validation_report: kernel avx512 was exercised by no run\n"
    )
    assert text is not None
    assert "| avx512 | 0 | **none** |" in text
    # Without the option, the report is the same and the status 0.
    assert render(repo, paths)[:2] == (0, "")
