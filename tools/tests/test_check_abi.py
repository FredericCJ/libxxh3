# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_abi.py.

Caller: ci/check_abi.sh, with the installed baseline and candidate
libraries. The abidiff used here is a fake that prints a report and exits
with a status. The reports are those that abidiff 2.9 wrote for v1.0.0
and libxxh3 builds with seeded changes, shortened to their summaries and
first details.
"""

import os
import pathlib

import pytest

from tests.support import Repo, create_repo, version_source, write_program

FAKE_ABIDIFF = """\
import os
import pathlib
import sys

with open(os.environ["FAKE_ABIDIFF_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.stdout.write(pathlib.Path(os.environ["FAKE_ABIDIFF_REPORT"]).read_text())
sys.stderr.write(os.environ.get("FAKE_ABIDIFF_STDERR", ""))
sys.exit(int(os.environ["FAKE_ABIDIFF_STATUS"]))
"""

ADDED = """\
Functions changes summary: 0 Removed, 0 Changed, 1 Added function
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

1 Added function:

  [A] 'function const char* xxh3_version_string(void)'    \
{xxh3_version_string@@LIBXXH3_1.1}

"""
IDENTICAL = """\
Functions changes summary: 0 Removed, 0 Changed, 0 Added function
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

"""
ENUMERATOR = """\
Functions changes summary: 0 Removed, 0 Changed (3 filtered out), \
1 Added functions
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

"""
LAYOUT = """\
Functions changes summary: 0 Removed, 1 Changed (6 filtered out), \
1 Added functions
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

1 function with some indirect sub-type change:

  [C] 'function xxh3_status_t xxh3_stream_digest128(const xxh3_stream_t*, \
xxh3_hash128_t*)' at xxh3_stream.c:186:1 has some indirect sub-type changes:
    parameter 1 of type 'const xxh3_stream_t*' has sub-type changes:
          underlying type 'struct xxh3_stream_t' at xxh3_stream.h:48:1 \
changed:
            type size changed from 5568 to 5632 (in bits)

"""
PARAMETER = """\
Functions changes summary: 0 Removed, 1 Changed, 1 Added functions
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

  [C] 'function xxh3_status_t xxh3_hash64(void*, size_t, xxh3_u64_t*)' \
at xxh3.c:46:1 has some sub-type changes:

"""
REMOVED = """\
Functions changes summary: 1 Removed, 0 Changed, 1 Added functions
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

1 Removed function:

  [D] 'function const char* xxh3_backend_name(xxh3_backend_t)'    \
{xxh3_backend_name@@LIBXXH3_1.0}

"""
SYMBOL_REMOVED = """\
Functions changes summary: 0 Removed, 0 Changed, 0 Added function
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable
Function symbols changes summary: 1 Removed, 0 Added function symbol \
not referenced by debug info
Variable symbols changes summary: 0 Removed, 0 Added variable symbol \
not referenced by debug info

"""
SONAME = """\
ELF SONAME changed
Functions changes summary: 0 Removed, 0 Changed, 1 Added function
Variables changes summary: 0 Removed, 0 Changed, 0 Added variable

SONAME changed from 'libxxh3.so.1' to 'libxxh3.so.2'

"""
UNACCOUNTED = "Something changed that has no summary line.\n"


@pytest.fixture
def libraries(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    baseline = tmp_path / "baseline" / "libxxh3.so.1.0.0"
    candidate = tmp_path / "candidate" / "libxxh3.so.1.1.0"
    for library in (baseline, candidate):
        library.parent.mkdir(parents=True)
        library.write_bytes(b"")
    return baseline, candidate


def check(
    tmp_path: pathlib.Path,
    libraries: tuple[pathlib.Path, pathlib.Path],
    report: str,
    status: int,
    candidate_version: str = "1.0.0",
    *options: str,
) -> tuple[Repo, int, str, str]:
    """Run check_abi.py against a fake abidiff; return its results."""
    repo = create_repo(
        tmp_path / "repo",
        {"cmake/Xxh3Version.cmake": version_source(candidate_version)},
    )
    fake = write_program(tmp_path / "bin" / "fake-abidiff", FAKE_ABIDIFF)
    report_path = tmp_path / "report.txt"
    report_path.write_text(report, encoding="utf-8")
    environment = dict(
        os.environ,
        FAKE_ABIDIFF_LOG=str(tmp_path / "abidiff.log"),
        FAKE_ABIDIFF_REPORT=str(report_path),
        FAKE_ABIDIFF_STATUS=str(status),
        FAKE_ABIDIFF_STDERR="abidiff: cannot read the debug info\n",
    )
    baseline, candidate = libraries
    result = repo.tool(
        "check_abi.py",
        "--abidiff",
        str(fake),
        *options,
        "1.0.0",
        str(baseline),
        str(candidate),
        env=environment,
    )
    return repo, result.returncode, result.stdout, result.stderr


@pytest.mark.parametrize(
    ("report", "status", "summary"),
    [
        (IDENTICAL, 0, "identical (0 removed, 0 changed, 0 added, "),
        (ADDED, 4, "compatible (0 removed, 0 changed, 1 added, "),
        (ENUMERATOR, 4, "compatible (0 removed, 0 changed, 1 added, 3 "),
    ],
    ids=["identical", "added-function", "new-enumerator"],
)
def test_accepts_additions_and_harmless_changes(
    tmp_path: pathlib.Path,
    libraries: tuple[pathlib.Path, pathlib.Path],
    report: str,
    status: int,
    summary: str,
) -> None:
    _, code, stdout, stderr = check(tmp_path, libraries, report, status)
    assert (code, stderr) == (0, "")
    assert stdout.startswith(report)
    assert f"check_abi: 1.0.0 -> 1.0.0: {summary}" in stdout


@pytest.mark.parametrize(
    ("report", "status"),
    [
        (LAYOUT, 4),
        (PARAMETER, 12),
        (REMOVED, 12),
        (SYMBOL_REMOVED, 12),
        (SONAME, 12),
        (UNACCOUNTED, 4),
    ],
    ids=[
        "layout",
        "parameter-type",
        "removed-function",
        "removed-symbol",
        "soname",
        "unaccounted-change",
    ],
)
def test_rejects_an_incompatible_change_in_the_same_major(
    tmp_path: pathlib.Path,
    libraries: tuple[pathlib.Path, pathlib.Path],
    report: str,
    status: int,
) -> None:
    _, code, stdout, stderr = check(
        tmp_path, libraries, report, status, "1.1.0"
    )
    assert code == 1
    assert "check_abi: 1.0.0 -> 1.1.0: incompatible (" in stdout
    assert stderr == (
        "check_abi: an incompatible change needs MAJOR version 2 in "
        "cmake/Xxh3Version.cmake; see doc/compatibility.md\n"
    )


def test_a_layout_change_is_incompatible_despite_its_status(
    tmp_path: pathlib.Path, libraries: tuple[pathlib.Path, pathlib.Path]
) -> None:
    """abidiff gives a changed layout the status of a compatible change."""
    _, code, stdout, _ = check(tmp_path, libraries, LAYOUT, 4)
    assert code == 1
    assert (
        "incompatible (0 removed, 1 changed, 1 added, "
        "6 harmless, filtered out)"
    ) in stdout


def test_accepts_an_incompatible_change_with_a_new_major(
    tmp_path: pathlib.Path, libraries: tuple[pathlib.Path, pathlib.Path]
) -> None:
    _, code, stdout, stderr = check(
        tmp_path, libraries, SONAME, 12, "2.0.0-rc.1"
    )
    assert (code, stderr) == (0, "")
    assert stdout.endswith(
        "check_abi: 1.0.0 -> 2.0.0-rc.1: incompatible (0 removed, "
        "0 changed, 1 added, 0 harmless, filtered out, SONAME changed)\n"
    )


def test_passes_the_libraries_and_writes_the_report(
    tmp_path: pathlib.Path, libraries: tuple[pathlib.Path, pathlib.Path]
) -> None:
    written = tmp_path / "abi-report.txt"
    _, code, _, _ = check(
        tmp_path, libraries, ADDED, 4, "1.0.0", "--report", str(written)
    )
    assert code == 0
    assert written.read_text(encoding="utf-8") == ADDED
    baseline, candidate = libraries
    log = (tmp_path / "abidiff.log").read_text(encoding="utf-8")
    assert log == f"{baseline} {candidate}\n"


@pytest.mark.parametrize("status", [1, 2, 3])
def test_fails_when_abidiff_fails(
    tmp_path: pathlib.Path,
    libraries: tuple[pathlib.Path, pathlib.Path],
    status: int,
) -> None:
    _, code, _, stderr = check(tmp_path, libraries, "", status)
    assert code == 2
    assert stderr == (
        "abidiff: cannot read the debug info\n"
        f"check_abi: abidiff failed with status {status}\n"
    )


@pytest.mark.parametrize("version", ["1.0.0-rc.1", "1.0", "v1.0.0"])
def test_rejects_a_baseline_that_is_not_a_stable_version(
    tmp_path: pathlib.Path,
    libraries: tuple[pathlib.Path, pathlib.Path],
    version: str,
) -> None:
    repo = create_repo(tmp_path / "repo")
    baseline, candidate = libraries
    result = repo.tool("check_abi.py", version, str(baseline), str(candidate))
    assert result.returncode == 2
    assert "is not the version of a stable release" in result.stderr


def test_rejects_a_missing_library(
    tmp_path: pathlib.Path, libraries: tuple[pathlib.Path, pathlib.Path]
) -> None:
    repo = create_repo(
        tmp_path / "repo",
        {"cmake/Xxh3Version.cmake": version_source("1.0.0")},
    )
    baseline, _ = libraries
    missing = tmp_path / "nowhere" / "libxxh3.so.1.1.0"
    result = repo.tool("check_abi.py", "1.0.0", str(baseline), str(missing))
    assert result.returncode == 2
    assert f"{missing}: no such file" in result.stderr


def test_fails_without_a_version_source(
    tmp_path: pathlib.Path, libraries: tuple[pathlib.Path, pathlib.Path]
) -> None:
    repo = create_repo(tmp_path / "repo")
    baseline, candidate = libraries
    result = repo.tool("check_abi.py", "1.0.0", str(baseline), str(candidate))
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr == ("check_abi: cmake/Xxh3Version.cmake is missing\n")
