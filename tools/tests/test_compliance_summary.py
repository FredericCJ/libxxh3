# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/compliance_summary.py."""

import pathlib
import shutil
import subprocess
import sys

import pytest

import compliance_summary

TOOL = pathlib.Path(compliance_summary.__file__)
COMMIT = "0123456789abcdef0123456789abcdef01234567"
VERSION = "1.1.0-rc.1"


@pytest.fixture
def records(tmp_path: pathlib.Path) -> pathlib.Path:
    """A copy of the records of doc/compliance."""
    copy = tmp_path / "compliance"
    shutil.copytree(compliance_summary.RECORDS, copy)
    return copy


def summarize(
    records: pathlib.Path, *arguments: str
) -> subprocess.CompletedProcess[str]:
    """Run the tool on records, writing summary.md next to them."""
    return subprocess.run(
        [
            sys.executable,
            str(TOOL),
            f"--records={records}",
            "--output",
            str(records.parent / "summary.md"),
            *(arguments or ("--commit", COMMIT, VERSION)),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def edit(path: pathlib.Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, old
    path.write_text(text.replace(old, new), encoding="utf-8")


def section(text: str, heading: str) -> list[str]:
    """Return the lines of a section of the summary, without blank ones."""
    lines = text.split(f"## {heading}\n", 1)[1].split("\n## ", 1)[0]
    return [line for line in lines.splitlines() if line]


def test_the_records_agree() -> None:
    """The records of the working tree give a summary without problems."""
    matrices = [
        compliance_summary.load(compliance_summary.RECORDS, standard)
        for standard in compliance_summary.STANDARDS
    ]
    deviations = compliance_summary.register(compliance_summary.RECORDS)
    adapted = compliance_summary.adaptations(compliance_summary.RECORDS)
    assert compliance_summary.problems_of(matrices, deviations, adapted) == []
    assert [len(matrix.rows) for matrix in matrices] == [223, 143, 99]
    assert sorted(deviations) == [f"DEV-0{n}" for n in range(1, 10)]


def test_summary(records: pathlib.Path) -> None:
    done = summarize(records)
    assert (done.returncode, done.stdout, done.stderr) == (
        0,
        "compliance_summary: summary.md: 0 open findings\n",
        "",
    )
    text = (records.parent / "summary.md").read_text(encoding="utf-8")
    assert text.startswith(
        f"# Compliance evidence of libxxh3 {VERSION}\n\nCommit `{COMMIT}`,"
    )
    assert section(text, "Results")[2:] == [
        "| MISRA C:2025 | 223 | 143 | 72 | 7 | 1 | 0 |",
        "| BARR-C:2018 | 143 | 121 | 16 | 6 | 0 | 0 |",
        "| SEI CERT C | 99 | 42 | 57 | 0 | 0 | 0 |",
    ]
    assert section(text, "Open findings") == [
        (
            "None: every guideline is compliant, deviated from with a record, "
            "or disapplied."
        )
    ]
    exceptions = section(text, "Deviations and disapplied guidelines")
    assert len(exceptions) == 2 + 7 + 1 + 6
    assert (
        "| MISRA C:2025 | Rule 1.1 | Deviation | "
        "DEV-01: ISO C23 as the language edition |"
    ) in exceptions
    adapted = section(text, "Applied to C23 by analogy (MISRA C:2025)")
    assert adapted[2].startswith("| Rule 1.1 | The C23 edition |")
    assert summarize(records).returncode == 0
    assert (records.parent / "summary.md").read_text("utf-8") == text


def test_how_guidelines_are_checked(records: pathlib.Path) -> None:
    """Each guideline counts once: automatic, both, review or nothing."""
    assert summarize(records).returncode == 0
    text = (records.parent / "summary.md").read_text(encoding="utf-8")
    checks = section(text, "How each guideline is checked")
    rows = {line.split(" | ")[0]: line for line in checks if "| " in line}
    for standard, total in (
        ("| MISRA C:2025", 223),
        ("| BARR-C:2018", 143),
        ("| SEI CERT C", 99),
    ):
        counts = rows[standard].strip(" |").split(" | ")[1:]
        assert sum(map(int, counts)) == total
    assert "- MISRA C:2025: Dir 1.1, Dir 4.2," in "\n".join(checks)


@pytest.mark.parametrize(
    ("codes", "expected"),
    [
        ("CP", "Automatic only"),
        ("CP (17.7), RT", "Automatic only"),
        ("CC, RV", "Automatic and review"),
        ("RV", "Review only"),
        ("—", ""),
    ],
)
def test_kinds_of_check(codes: str, expected: str) -> None:
    row = compliance_summary.Row(
        "Rule 1.1", compliance_summary.codes_of(codes), "Compliant", ""
    )
    assert row.check() == expected


def test_an_open_finding_is_listed(records: pathlib.Path) -> None:
    edit(
        records / "cert_c2016.md",
        "| INT35-C | Integer precisions are computed correctly | RV | "
        "Compliant |",
        "| INT35-C | Integer precisions are computed correctly | RV | Open |",
    )
    done = summarize(records)
    assert (done.returncode, done.stdout) == (
        0,
        "compliance_summary: summary.md: 1 open findings\n",
    )
    text = (records.parent / "summary.md").read_text(encoding="utf-8")
    assert section(text, "Results")[-1] == (
        "| SEI CERT C | 99 | 41 | 57 | 0 | 0 | 1 |"
    )
    assert section(text, "Open findings") == [
        "| Standard | Guideline | Status | Notes |",
        "| --- | --- | --- | --- |",
        (
            "| SEI CERT C | INT35-C | Open | Exact-width "
            "`unsigned _BitInt(N)` types. |"
        ),
    ]


@pytest.mark.parametrize(
    ("file", "old", "new", "problem"),
    [
        (
            "barr_c2018.md",
            "| 2.1.a | Line comments are acceptable | — |",
            "| 2.1.a | Line comments are acceptable | XX (1) |",
            "barr_c2018.md: 2.1.a: unknown enforcement code XX",
        ),
        (
            "deviations.md",
            "## DEV-08: Specification constants at file scope",
            "## Specification constants at file scope",
            "misra_c2025.md: Rule 8.9: DEV-08 is not in deviations.md",
        ),
        (
            "misra_c2025.md",
            "| Rule 12.2 | `unsigned _BitInt(N)` |",
            "| Rule 12.1, Rule 12.2 | `unsigned _BitInt(N)` |",
            (
                "misra_c2025.md: Rule 12.1 is a C23 adaptation, but its notes "
                "do not point to it"
            ),
        ),
        (
            "misra_c2025.md",
            "| Rule 14.4, Rule 16.7 | `bool`",
            "| Rule 14.4 | `bool`",
            (
                "misra_c2025.md: the notes of Rule 16.7 point to a C23 "
                "adaptation that is not listed"
            ),
        ),
    ],
)
def test_records_that_disagree(
    records: pathlib.Path, file: str, old: str, new: str, problem: str
) -> None:
    edit(records / file, old, new)
    done = summarize(records)
    assert (done.returncode, done.stderr) == (
        1,
        f"compliance_summary: {problem}\n",
    )
    assert not (records.parent / "summary.md").exists()


def test_missing_records(records: pathlib.Path) -> None:
    (records / "cert_c2016.md").unlink()
    done = summarize(records)
    assert done.returncode == 1
    assert done.stderr.startswith(
        f"compliance_summary: {records / 'cert_c2016.md'}: "
    )


def test_a_matrix_without_its_table(records: pathlib.Path) -> None:
    edit(
        records / "cert_c2016.md",
        "| Rule | Subject (paraphrased) | Enforcement | Status | Notes |",
        "| Rule | Subject (paraphrased) | Method | Status | Notes |",
    )
    done = summarize(records)
    assert (done.returncode, done.stderr) == (
        1,
        (
            f"compliance_summary: {records / 'cert_c2016.md'}: no table with "
            "the columns Rule, Enforcement, Status\n"
        ),
    )


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        (("--commit", COMMIT, "1.1"), "1.1 is not X.Y.Z or X.Y.Z-rc.N"),
        (("--commit", "abc123", VERSION), "abc123 is not a full commit hash"),
    ],
)
def test_usage_errors(
    records: pathlib.Path, arguments: tuple[str, ...], message: str
) -> None:
    done = summarize(records, *arguments)
    assert done.returncode == 2
    assert message in done.stderr
