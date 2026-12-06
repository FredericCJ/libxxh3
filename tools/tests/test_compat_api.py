# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of test/compat/run_api.cmake, with simulated API tests.

The driver runs the API test of a baseline release against a library.
Against a library of another version, the checks of the version must
fail, and only they may. The programs here print what the API test of
test/test_support.c prints: one "FAIL: <check> (case N)" line on the
error output per failed check, then a summary on the standard output.
"""

import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from tests.support import write_program

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
DRIVER = ROOT / "test" / "compat" / "run_api.cmake"
BASELINE = "1.0.0"
CANDIDATE = "1.1.0-rc.1"

PASSING = 'print("PASS: api: 92 checks")\n'
# The start of a test that fails the version check.
VERSION_FAILS = (
    'import sys\nprint("FAIL: version (case 0)", file=sys.stderr)\n'
)


def failing(*checks: str, total: int = 92, status: int = 1) -> str:
    """The source of an API test that fails the given checks."""
    return (
        "import sys\n"
        + "".join(
            f'print("FAIL: {check} (case 0)", file=sys.stderr)\n'
            for check in checks
        )
        + f'print("FAIL: api: {len(checks)} of {total} checks failed")\n'
        + f"sys.exit({status})\n"
    )


def messages(text: str) -> str:
    """Return text with its whitespace collapsed: CMake wraps messages."""
    return " ".join(text.split())


def run(
    tmp_path: pathlib.Path,
    source: str,
    candidate: str | None,
    *,
    emulator: list[str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run the driver on a program; candidate sets the environment."""
    if emulator is None:
        program = write_program(tmp_path / "api", source)
        command = ""
    else:
        # Not executable: only the emulator can run it.
        program = tmp_path / "api.py"
        program.write_text(source, encoding="utf-8")
        command = ";".join(emulator)
    settings = tmp_path / "compat_settings.cmake"
    settings.write_text(
        f"set(XXH3_COMPAT_VERSION [==[{BASELINE}]==])\n"
        f"set(XXH3_COMPAT_EMULATOR [==[{command}]==])\n",
        encoding="utf-8",
    )
    cmake = shutil.which("cmake")
    assert cmake is not None, "the tooling tests need CMake"
    environment = {
        key: value
        for key, value in os.environ.items()
        if key != "XXH3_COMPAT_CANDIDATE_VERSION"
    }
    if candidate is not None:
        environment["XXH3_COMPAT_CANDIDATE_VERSION"] = candidate
    return subprocess.run(
        [
            cmake,
            f"-DXXH3_COMPAT_PROGRAM={program}",
            f"-DXXH3_COMPAT_SETTINGS={settings}",
            "-P",
            str(DRIVER),
        ],
        env=environment,
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("candidate", [None, BASELINE, CANDIDATE])
def test_a_passing_test_passes(
    tmp_path: pathlib.Path, candidate: str | None
) -> None:
    done = run(tmp_path, PASSING, candidate)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "PASS: api: 92 checks\n"


@pytest.mark.parametrize(
    "checks", [("version",), ("version", "version string")]
)
def test_version_checks_fail_against_another_version(
    tmp_path: pathlib.Path, checks: tuple[str, ...]
) -> None:
    done = run(tmp_path, failing(*checks), CANDIDATE)
    assert done.returncode == 0, done.stderr
    assert done.stdout.endswith(
        f"-- run_api.cmake: the library {CANDIDATE} is not the baseline "
        f"{BASELINE}; only the version checks failed ({', '.join(checks)})\n"
    )
    # The output of the test stays in the log.
    assert done.stdout.startswith(f"FAIL: api: {len(checks)} of 92 checks")
    assert "FAIL: version (case 0)\n" in done.stderr


@pytest.mark.parametrize("candidate", [None, "", BASELINE])
def test_version_checks_must_pass_against_the_same_version(
    tmp_path: pathlib.Path, candidate: str | None
) -> None:
    done = run(tmp_path, failing("version"), candidate)
    assert done.returncode != 0
    assert "run_api.cmake: the API test failed: 1" in messages(done.stderr)


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        (
            failing("version", "hash64 seed"),
            "not a failure of a version check: 'FAIL: hash64 seed (case 0)'",
        ),
        (
            failing("versions"),
            "not a failure of a version check: 'FAIL: versions (case 0)'",
        ),
        (failing(), "0 version checks reported, 0 failures counted"),
        (
            failing("version", status=2),
            "the API test ended with '2', not 1",
        ),
        (
            # The summary counts a failure that printed no line.
            (
                VERSION_FAILS
                + 'print("FAIL: api: 2 of 92 checks failed")\nsys.exit(1)\n'
            ),
            "1 version checks reported, 2 failures counted",
        ),
        (
            (VERSION_FAILS + 'print("PASS: api: 92 checks")\nsys.exit(1)\n'),
            "unexpected summary: PASS: api: 92 checks",
        ),
        (
            # A loader that cannot find the library.
            (
                "import sys\nprint('api: error while loading shared libraries:"
                " libxxh3.so.1', file=sys.stderr)\nsys.exit(127)\n"
            ),
            "the API test ended with '127', not 1",
        ),
        (
            "import os, signal\nos.kill(os.getpid(), signal.SIGSEGV)\n",
            "the API test ended with",
        ),
    ],
)
def test_any_other_result_fails(
    tmp_path: pathlib.Path, source: str, problem: str
) -> None:
    done = run(tmp_path, source, CANDIDATE)
    assert done.returncode != 0
    assert f"run_api.cmake: {problem}" in messages(done.stderr)


def test_the_emulator_runs_the_program(tmp_path: pathlib.Path) -> None:
    # The emulator is a list, as in cmake/toolchains: command, options.
    emulator = [sys.executable, "-I"]
    assert run(tmp_path, PASSING, None, emulator=emulator).returncode == 0
    done = run(tmp_path, failing("version"), CANDIDATE, emulator=emulator)
    assert done.returncode == 0, done.stderr
    assert run(tmp_path, PASSING, None, emulator=[]).returncode != 0


@pytest.mark.parametrize(
    "missing", ["XXH3_COMPAT_PROGRAM", "XXH3_COMPAT_SETTINGS"]
)
def test_usage(tmp_path: pathlib.Path, missing: str) -> None:
    cmake = shutil.which("cmake")
    assert cmake is not None, "the tooling tests need CMake"
    definitions = {
        "XXH3_COMPAT_PROGRAM": str(tmp_path / "api"),
        "XXH3_COMPAT_SETTINGS": str(tmp_path / "settings.cmake"),
    }
    del definitions[missing]
    done = subprocess.run(
        [
            cmake,
            *(f"-D{key}={value}" for key, value in definitions.items()),
            "-P",
            str(DRIVER),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode != 0
    assert f"run_api.cmake: {missing} is not set" in messages(done.stderr)
