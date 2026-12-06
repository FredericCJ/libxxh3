#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Collect and render the execution evidence of the test jobs.

Usage: tools/validation_report.py collect --workflow PRESET --job NAME
                                          --commit SHA --output FILE
       tools/validation_report.py render [--require-every-kernel]
                                         --output FILE EVIDENCE...

collect gathers the evidence of a CMake workflow preset of
CMakePresets.json, after it ran:
- validation-build.json in the build tree of its configure preset, which
  configure writes (cmake/Xxh3Evidence.cmake): the compilers, the target,
  the emulator or launcher, the kernels compiled in and the oracle;
- junit-<test preset>.xml for each of its test presets, which CTest
  writes: the result of every test, and the line of the evidence test
  (test/evidence_main.c), which gives the library version and the
  active, available and required kernels on the processor of the run.
It writes them as one JSON document. A run exercises a kernel when a test
pinned to it (regression.<kernel>, reference.<kernel>) passed, or when the
kernel is the active one and a test of the automatic selection
(regression.auto, reference.auto) passed.

collect fails when the build has no facts, a test preset has no report, a
run of the whole suite has no evidence line, or a run did not exercise a
kernel that it required. It does not judge the tests: a job fails on its
own when a test fails.

render merges the evidence of several jobs into a Markdown report: one
row per run, then the runs that exercised each kernel. It fails unless
every job tested the same version of the same commit, when a test failed,
and, with --require-every-kernel, when a kernel compiled in some job was
exercised by no run. The report is written in every case but the first.

The exit status is 0 on success, 1 when the evidence is incomplete or
inconsistent, and 2 for a usage error.
"""

import argparse
import dataclasses
import json
import pathlib
import platform
import re
import sys
from typing import Any
from xml.etree import ElementTree

ROOT = pathlib.Path(__file__).resolve().parent.parent
PRESETS = ROOT / "CMakePresets.json"
FACTS = "validation-build.json"
EVIDENCE_TEST = "evidence"
EVIDENCE_PREFIX = "evidence: "
AUTOMATIC = "auto"
SCHEMA = 1
STATUSES = ("passed", "skipped", "failed")
# Every kernel of the library, in the order of xxh3_backend_t.
KERNELS = ("scalar", "sse2", "avx2", "avx512", "neon", "sve2", "rvv")
FACT_TYPES: dict[str, type] = {
    "schema": int,
    "version": str,
    "system": str,
    "processor": str,
    "compilers": str,
    "cmake": str,
    "build_type": str,
    "c_flags": str,
    "oracle": str,
    "options": list,
    "kernels": list,
    "emulator": list,
    "launcher": list,
}
EVIDENCE_TYPES: dict[str, type] = {
    "library": str,
    "active": str,
    "available": list,
    "required": list,
}
MACRO = re.compile(r"\$(?:env|penv)?\{([^}]*)\}")


class EvidenceError(Exception):
    """The evidence is missing, malformed or inconsistent."""


@dataclasses.dataclass
class Case:
    """The result of one test in a JUnit report."""

    name: str
    status: str
    output: str


class Options(argparse.Namespace):
    """The parsed command line."""

    command: str
    workflow: str
    job: str
    commit: str
    cpuinfo: pathlib.Path
    output: pathlib.Path
    require_every_kernel: bool
    evidence: list[pathlib.Path]


def read_json(path: pathlib.Path) -> Any:
    """Return the parsed JSON document of a file."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise EvidenceError(f"{path}: {error.strerror}") from error
    except json.JSONDecodeError as error:
        raise EvidenceError(f"{path}: invalid JSON: {error}") from error


def check_types(
    where: str, document: object, types: dict[str, type]
) -> dict[str, Any]:
    """Return document if it is an object with members of these types."""
    if not isinstance(document, dict):
        raise EvidenceError(f"{where}: not a JSON object")
    for name, kind in types.items():
        if not isinstance(document.get(name), kind):
            raise EvidenceError(f"{where}: no {kind.__name__} {name!r}")
    return document


def resolve(table: dict[str, dict[str, Any]], name: str) -> dict[str, Any]:
    """Return a preset with what it inherits.

    The preset's own fields come first, then those of its parents in the
    order of "inherits". Environments are merged variable by variable.
    """
    preset = table.get(name)
    if preset is None:
        raise EvidenceError(f"{PRESETS.name}: no preset {name!r}")
    parents = preset.get("inherits", [])
    if isinstance(parents, str):
        parents = [parents]
    resolved: dict[str, Any] = {}
    environment: dict[str, Any] = {}
    for parent in reversed([resolve(table, item) for item in parents]):
        resolved.update(parent)
        environment.update(parent["environment"])
    resolved.update(preset)
    environment.update(preset.get("environment", {}))
    resolved["environment"] = environment
    return resolved


def expand(text: str, preset: str) -> str:
    """Expand the preset macros of a binaryDir."""
    values = {"sourceDir": str(ROOT), "presetName": preset}

    def value(match: re.Match[str]) -> str:
        if not match.group(0).startswith("${") or match[1] not in values:
            raise EvidenceError(f"unsupported preset macro {match.group(0)}")
        return values[match[1]]

    return MACRO.sub(value, text)


def workflow_runs(workflow: str) -> tuple[pathlib.Path, list[dict[str, Any]]]:
    """Return the build tree and the test presets of a workflow preset."""
    document = read_json(PRESETS)
    tables = {
        kind: {preset["name"]: preset for preset in document.get(kind, [])}
        for kind in ("configurePresets", "testPresets", "workflowPresets")
    }
    steps = resolve(tables["workflowPresets"], workflow).get("steps", [])
    configure = [step["name"] for step in steps if step["type"] == "configure"]
    if len(configure) != 1:
        raise EvidenceError(f"workflow {workflow}: not one configure step")
    binary = resolve(tables["configurePresets"], configure[0])["binaryDir"]
    build = pathlib.Path(expand(binary, configure[0]))
    tests = [
        resolve(tables["testPresets"], step["name"])
        for step in steps
        if step["type"] == "test"
    ]
    if not tests:
        raise EvidenceError(f"workflow {workflow}: no test step")
    return build, tests


def read_junit(path: pathlib.Path) -> list[Case]:
    """Return the test results of a JUnit report written by CTest."""
    try:
        # The report comes from this build's own CTest run.
        root = ElementTree.parse(path).getroot()  # noqa: S314
    except OSError as error:
        raise EvidenceError(f"{path}: {error.strerror}") from error
    except ElementTree.ParseError as error:
        raise EvidenceError(f"{path}: invalid XML: {error}") from error
    cases = []
    for testcase in root.iter("testcase"):
        failed = testcase.find("failure") is not None
        if testcase.find("skipped") is not None:
            status = "skipped"
        elif testcase.get("status") == "run" and not failed:
            status = "passed"
        else:
            status = "failed"
        output = testcase.findtext("system-out") or ""
        cases.append(Case(testcase.get("name", ""), status, output))
    return cases


def evidence_of(where: str, cases: list[Case]) -> dict[str, Any] | None:
    """Return the evidence line of a run, or None if it has none."""
    for case in cases:
        if case.name != EVIDENCE_TEST or case.status != "passed":
            continue
        for line in case.output.splitlines():
            if line.startswith(EVIDENCE_PREFIX):
                try:
                    document = json.loads(line[len(EVIDENCE_PREFIX) :])
                except json.JSONDecodeError as error:
                    raise EvidenceError(f"{where}: {error}") from error
                return check_types(where, document, EVIDENCE_TYPES)
    return None


def exercised(
    cases: list[Case], evidence: dict[str, Any] | None, kernels: list[str]
) -> list[str]:
    """Return the compiled kernels that passed tests ran."""
    found = set()
    for case in cases:
        group, _, kernel = case.name.rpartition(".")
        if case.status != "passed" or not group:
            continue
        if kernel == AUTOMATIC and evidence is not None:
            kernel = evidence["active"]
        found.add(kernel)
    return [kernel for kernel in kernels if kernel in found]


def collect_run(
    build: pathlib.Path, preset: dict[str, Any], kernels: list[str]
) -> dict[str, Any]:
    """Return the evidence of the run of one test preset."""
    report = build / f"junit-{preset['name']}.xml"
    cases = read_junit(report)
    evidence = evidence_of(str(report), cases)
    filtered = "filter" in preset
    if evidence is None and not filtered:
        raise EvidenceError(f"{report}: no evidence line")
    ran = exercised(cases, evidence, kernels)
    missing = [
        kernel
        for kernel in (evidence or {}).get("required", [])
        if kernel not in ran
    ]
    if missing:
        raise EvidenceError(
            f"{report}: required kernels not exercised: {', '.join(missing)}"
        )
    counts = dict.fromkeys(STATUSES, 0)
    for case in cases:
        counts[case.status] += 1
    return {
        "test_preset": preset["name"],
        "environment": preset["environment"],
        "filtered": filtered,
        "evidence": evidence,
        "exercised": ran,
        "tests": counts,
    }


def host_cpu(cpuinfo: pathlib.Path) -> str:
    """Return a description of the processor of this host."""
    try:
        text = cpuinfo.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "unknown"
    fields: dict[str, str] = {}
    for line in text.splitlines():
        key, separator, value = line.partition(":")
        if separator:
            fields.setdefault(key.strip(), value.strip())
    if "model name" in fields:
        return fields["model name"]
    if "CPU implementer" in fields:
        return (
            f"CPU implementer {fields['CPU implementer']}, "
            f"part {fields.get('CPU part', 'unknown')}"
        )
    return "unknown"


def collect(options: Options) -> dict[str, Any]:
    """Return the evidence of a workflow preset that ran."""
    build, presets = workflow_runs(options.workflow)
    facts = check_types(
        str(build / FACTS), read_json(build / FACTS), FACT_TYPES
    )
    if facts["schema"] != SCHEMA:
        raise EvidenceError(f"{build / FACTS}: schema {facts['schema']}")
    return {
        "schema": SCHEMA,
        "job": options.job,
        "workflow": options.workflow,
        "commit": options.commit,
        "host": {
            "machine": platform.machine(),
            "cpu": host_cpu(options.cpuinfo),
        },
        "build": facts,
        "runs": [
            collect_run(build, preset, facts["kernels"]) for preset in presets
        ],
    }


def cell(text: str) -> str:
    """Return text as the content of a Markdown table cell."""
    return text.replace("|", "\\|") or "-"


def emulation(build: dict[str, Any], run: dict[str, Any]) -> str:
    """Describe how a run emulated its processor, if it did."""
    words = build["emulator"] + build["launcher"]
    if not words:
        return "native"
    cpu = run["environment"].get("QEMU_CPU")
    if cpu:
        words.append(f"(QEMU_CPU={cpu})")
    return " ".join(words)


def run_row(document: dict[str, Any], run: dict[str, Any]) -> str:
    """Return the table row of one run."""
    build = document["build"]
    evidence = run["evidence"] or {}
    tests = run["tests"]
    counts = f"{tests['passed']} passed, {tests['skipped']} skipped"
    if tests["failed"]:
        counts += f", **{tests['failed']} failed**"
    cells = [
        document["job"],
        run["test_preset"],
        build["processor"],
        document["host"]["cpu"],
        emulation(build, run),
        f"{build['compilers']}; CMake {build['cmake']}",
        ", ".join(build["options"]),
        ", ".join(build["kernels"]),
        evidence.get("active", ""),
        ", ".join(run["exercised"]),
        counts,
    ]
    return "| " + " | ".join(cell(text) for text in cells) + " |"


def coverage(documents: list[dict[str, Any]]) -> dict[str, list[str]]:
    """Return, for every compiled kernel, the runs that exercised it.

    Known kernels come in declaration order, others after them.
    """
    compiled = {
        kernel
        for document in documents
        for kernel in document["build"]["kernels"]
    }
    order = [kernel for kernel in KERNELS if kernel in compiled]
    order += sorted(compiled - set(KERNELS))
    return {
        kernel: [
            f"{document['job']}/{run['test_preset']}"
            for document in documents
            for run in document["runs"]
            if kernel in run["exercised"]
        ]
        for kernel in order
    }


def single(what: str, values: set[str]) -> str:
    """Return the one value of a set, which every document shares."""
    if len(values) != 1:
        found = ", ".join(sorted(values))
        raise EvidenceError(f"the evidence is of several {what}s: {found}")
    return values.pop()


def render(
    documents: list[dict[str, Any]], *, require_every_kernel: bool
) -> tuple[str, list[str]]:
    """Return the Markdown report and the problems that it shows."""
    version = single(
        "version", {document["build"]["version"] for document in documents}
    )
    commit = single("commit", {document["commit"] for document in documents})
    # Jobs in name order; the runs of a job in the order of its workflow.
    runs = [
        (document, run)
        for document in sorted(documents, key=lambda item: item["job"])
        for run in document["runs"]
    ]
    totals = {
        status: sum(run["tests"][status] for _, run in runs)
        for status in STATUSES
    }
    oracles = sorted(
        {d["build"]["oracle"] for d in documents if d["build"]["oracle"]}
    )
    kernels = coverage(documents)
    lines = [
        f"# Validation evidence of libxxh3 {version}",
        "",
        (
            f"Commit `{commit}`: {len(runs)} test runs in {len(documents)} "
            f"jobs; {totals['passed']} tests passed, {totals['skipped']} "
            f"skipped, {totals['failed']} failed."
        ),
        "",
        f"Oracle of the reference tests: {'; '.join(oracles) or 'none'}.",
        "",
        "## Test runs",
        "",
        (
            "| Job | Run | Target | Host CPU | Emulation | Tools "
            "| Options | Kernels compiled | Selected | Exercised | Tests |"
        ),
        "| --- " * 11 + "|",
        *(run_row(document, run) for document, run in runs),
        "",
        "## Kernels",
        "",
        "| Kernel | Runs | Runs that exercised it |",
        "| --- | --- | --- |",
        *(
            f"| {kernel} | {len(names)} | "
            f"{cell(', '.join(names)) if names else '**none**'} |"
            for kernel, names in kernels.items()
        ),
    ]
    problems = []
    if totals["failed"]:
        problems.append(f"{totals['failed']} tests failed")
    if require_every_kernel:
        problems += [
            f"kernel {kernel} was exercised by no run"
            for kernel, names in kernels.items()
            if not names
        ]
    return "\n".join(lines) + "\n", problems


def parse_arguments() -> tuple[argparse.ArgumentParser, Options]:
    """Parse the command line."""
    parser = argparse.ArgumentParser(
        description=(__doc__ or "").partition("\n")[0]
    )
    commands = parser.add_subparsers(dest="command", required=True)
    gather = commands.add_parser("collect")
    gather.add_argument("--workflow", required=True)
    gather.add_argument("--job", required=True)
    gather.add_argument("--commit", required=True)
    gather.add_argument(
        "--cpuinfo", type=pathlib.Path, default=pathlib.Path("/proc/cpuinfo")
    )
    gather.add_argument("--output", type=pathlib.Path, required=True)
    report = commands.add_parser("render")
    report.add_argument("--require-every-kernel", action="store_true")
    report.add_argument("--output", type=pathlib.Path, required=True)
    report.add_argument("evidence", type=pathlib.Path, nargs="+")
    return parser, parser.parse_args(namespace=Options())


def main() -> int:
    """Run the command; return the exit status."""
    _, options = parse_arguments()
    try:
        if options.command == "collect":
            document = collect(options)
            options.output.parent.mkdir(parents=True, exist_ok=True)
            options.output.write_text(
                json.dumps(document, indent=2) + "\n", encoding="utf-8"
            )
            return 0
        documents = [read_json(path) for path in options.evidence]
        text, problems = render(
            documents, require_every_kernel=options.require_every_kernel
        )
        options.output.write_text(text, encoding="utf-8")
    except EvidenceError as error:
        print(f"validation_report: {error}", file=sys.stderr)
        return 1
    for problem in problems:
        print(f"validation_report: {problem}", file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
