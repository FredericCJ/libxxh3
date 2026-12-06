#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Summarize the compliance records of a release of libxxh3.

Usage: tools/compliance_summary.py [--records DIR] --commit SHA
                                   --output FILE VERSION

DIR (default: doc/compliance) holds the MISRA C:2025 enforcement plan,
the BARR-C:2018 and SEI CERT C matrices, and the deviation register. The
summary, a Markdown document, gives for each standard:

- the status of its guidelines, and every open finding: a status other
  than Compliant, Compliant (not used), Deviation DEV-NN or Disapplied;
- how each guideline is checked: automatically (a tool of CI), by review,
  or both. The guidelines checked by review only are listed;
- for MISRA C:2025, the guidelines applied to C23 by analogy, and which
  automatic checks see the C23 construct;
- the deviations, with their records, and the disapplied guidelines.

The records must agree with each other: every enforcement code is a
method of its matrix, every deviation cited is in the register, and the
C23 adaptations of the MISRA plan name exactly the guidelines whose notes
point to them. The exit status is 0 on success, 1 when the records are
missing or disagree (each problem on stderr), and 2 for a usage error.
"""

import argparse
import dataclasses
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import version_source

RECORDS = pathlib.Path(__file__).resolve().parent.parent / "doc" / "compliance"
REVIEW = "RV"
# The enforcement of a guideline that permits and requires nothing.
NOTHING = "—"
C23_NOTE = "C23: see *C23 adaptations*."
DEVIATION = re.compile(r"Deviation (DEV-\d{2})")
RECORD = re.compile(r"^## (DEV-\d{2}): (.+)$", re.MULTILINE)
COMMIT = re.compile(r"[0-9a-f]{40}")
PARENTHESIS = re.compile(r"\([^)]*\)")
CLOSED = ("Compliant", "Compliant (not used)", "Disapplied")
STATUSES = (*CLOSED[:2], "Deviation", "Disapplied", "Open")
CHECKS = ("Automatic only", "Automatic and review", "Review only")


class RecordError(Exception):
    """The compliance records are missing or disagree."""


@dataclasses.dataclass(frozen=True)
class Standard:
    """A matrix of doc/compliance: its title, file and first column."""

    title: str
    file: str
    key: str


STANDARDS = (
    Standard("MISRA C:2025", "misra_c2025.md", "Guideline"),
    Standard("BARR-C:2018", "barr_c2018.md", "Rule"),
    Standard("SEI CERT C", "cert_c2016.md", "Rule"),
)


@dataclasses.dataclass(frozen=True)
class Row:
    """A guideline of a matrix."""

    identifier: str
    codes: frozenset[str]
    status: str
    notes: str

    def state(self) -> str:
        """Return the status of the summary: one of STATUSES."""
        if self.status in CLOSED:
            return self.status
        if DEVIATION.fullmatch(self.status):
            return "Deviation"
        return "Open"

    def check(self) -> str:
        """Return how the guideline is checked: one of CHECKS, or ""."""
        automatic = bool(self.codes - {REVIEW})
        if automatic:
            return CHECKS[1] if REVIEW in self.codes else CHECKS[0]
        return CHECKS[2] if REVIEW in self.codes else ""


@dataclasses.dataclass(frozen=True)
class Matrix:
    """The methods and guidelines of a standard."""

    standard: Standard
    methods: dict[str, str]
    rows: list[Row]


def table(text: str, columns: tuple[str, ...]) -> list[dict[str, str]]:
    """Return the rows of the first table that has these columns."""
    lines = text.splitlines()
    for number, line in enumerate(lines):
        header = cells(line)
        if line.startswith("|") and set(columns) <= set(header):
            rows = []
            for row in lines[number + 2 :]:
                if not row.startswith("|"):
                    break
                rows.append(dict(zip(header, cells(row), strict=True)))
            return rows
    raise RecordError(f"no table with the columns {', '.join(columns)}")


def cells(line: str) -> list[str]:
    """Return the cells of a Markdown table row."""
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def codes_of(cell: str) -> frozenset[str]:
    """Return the enforcement codes of a cell such as "CP (17.7), RV"."""
    if cell == NOTHING:
        return frozenset()
    return frozenset(
        code.strip() for code in PARENTHESIS.sub("", cell).split(",")
    )


def load(records: pathlib.Path, standard: Standard) -> Matrix:
    """Read the matrix of a standard."""
    path = records / standard.file
    try:
        text = path.read_text(encoding="utf-8")
        methods = {
            row["Code"]: row["Method"]
            for row in table(text, ("Code", "Method"))
        }
        rows = [
            Row(
                row[standard.key],
                codes_of(row["Enforcement"]),
                row["Status"],
                row["Notes"],
            )
            for row in table(text, (standard.key, "Enforcement", "Status"))
        ]
    except (OSError, ValueError, KeyError, RecordError) as error:
        raise RecordError(f"{path}: {error}") from None
    return Matrix(standard, methods, rows)


def adaptations(records: pathlib.Path) -> list[dict[str, str]]:
    """Return the C23 adaptations of the MISRA plan."""
    path = records / STANDARDS[0].file
    try:
        return table(
            path.read_text(encoding="utf-8"),
            (
                "Guideline",
                "C23 construct",
                "Automatic checks of the construct",
            ),
        )
    except (OSError, ValueError, RecordError) as error:
        raise RecordError(f"{path}: {error}") from None


def register(records: pathlib.Path) -> dict[str, str]:
    """Return the title of each record of the deviation register."""
    path = records / "deviations.md"
    try:
        return dict(RECORD.findall(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as error:
        raise RecordError(f"{path}: {error}") from None


def problems_of(
    matrices: list[Matrix],
    deviations: dict[str, str],
    adapted: list[dict[str, str]],
) -> list[str]:
    """Return how the records disagree with each other."""
    problems = []
    for matrix in matrices:
        for row in matrix.rows:
            where = f"{matrix.standard.file}: {row.identifier}"
            problems += [
                f"{where}: unknown enforcement code {code}"
                for code in sorted(row.codes - set(matrix.methods))
            ]
            problems += [
                f"{where}: {cited} is not in deviations.md"
                for cited in DEVIATION.findall(row.status)
                if cited not in deviations
            ]
    listed = {
        guideline
        for row in adapted
        for guideline in row["Guideline"].split(", ")
    }
    pointed = {
        row.identifier for row in matrices[0].rows if C23_NOTE in row.notes
    }
    problems += [
        f"{STANDARDS[0].file}: {guideline} is a C23 adaptation, but its "
        "notes do not point to it"
        for guideline in sorted(listed - pointed)
    ]
    problems += [
        f"{STANDARDS[0].file}: the notes of {guideline} point to a C23 "
        "adaptation that is not listed"
        for guideline in sorted(pointed - listed)
    ]
    return problems


def results(matrices: list[Matrix]) -> list[str]:
    """Return the table of the statuses, by standard."""
    lines = [
        "| Standard | Guidelines | " + " | ".join(STATUSES) + " |",
        "| --- |" + " ---: |" * (len(STATUSES) + 1),
    ]
    for matrix in matrices:
        states = [row.state() for row in matrix.rows]
        counts = [str(states.count(state)) for state in STATUSES]
        lines.append(
            f"| {matrix.standard.title} | {len(states)} | "
            + " | ".join(counts)
            + " |"
        )
    return lines


def open_findings(matrices: list[Matrix]) -> list[str]:
    """Return the open findings, or a sentence that there is none."""
    found = [
        f"| {matrix.standard.title} | {row.identifier} | {row.status} | "
        f"{row.notes} |"
        for matrix in matrices
        for row in matrix.rows
        if row.state() == "Open"
    ]
    if not found:
        return [
            (
                "None: every guideline is compliant, deviated from with a "
                "record, or disapplied."
            )
        ]
    return [
        "| Standard | Guideline | Status | Notes |",
        "| --- | --- | --- | --- |",
        *found,
    ]


def checks(matrices: list[Matrix]) -> list[str]:
    """Return how the guidelines are checked, with the review-only ones."""
    lines = [
        "| Standard | " + " | ".join(CHECKS) + " | Nothing to check |",
        "| --- |" + " ---: |" * (len(CHECKS) + 1),
    ]
    for matrix in matrices:
        kinds = [row.check() for row in matrix.rows]
        counts = [str(kinds.count(kind)) for kind in (*CHECKS, "")]
        lines.append(
            f"| {matrix.standard.title} | " + " | ".join(counts) + " |"
        )
    lines += ["", "Checked by review only:", ""]
    for matrix in matrices:
        reviewed = [
            row.identifier for row in matrix.rows if row.check() == CHECKS[2]
        ]
        lines.append(
            f"- {matrix.standard.title}: {', '.join(reviewed) or 'none'}."
        )
    return lines


def adapted_lines(adapted: list[dict[str, str]]) -> list[str]:
    """Return the table of the guidelines applied to C23 by analogy."""
    lines = [
        "| Guideline | C23 construct | Applied as | Automatic checks |",
        "| --- | --- | --- | --- |",
    ]
    lines += [
        f"| {row['Guideline']} | {row['C23 construct']} | "
        f"{row['Applied as']} | {row['Automatic checks of the construct']} |"
        for row in adapted
    ]
    return lines


def exceptions(
    matrices: list[Matrix], deviations: dict[str, str]
) -> list[str]:
    """Return the deviations and the disapplied guidelines."""
    lines = [
        "| Standard | Guideline | Status | Record |",
        "| --- | --- | --- | --- |",
    ]
    for matrix in matrices:
        for row in matrix.rows:
            cited = DEVIATION.findall(row.status)
            if cited:
                record = "; ".join(f"{d}: {deviations[d]}" for d in cited)
            elif row.state() == "Disapplied":
                record = row.notes
            else:
                continue
            lines.append(
                f"| {matrix.standard.title} | {row.identifier} | "
                f"{row.state()} | {record} |"
            )
    return lines


def methods(matrices: list[Matrix]) -> list[str]:
    """Return the enforcement methods of each standard."""
    lines = []
    for matrix in matrices:
        lines += [
            "",
            f"{matrix.standard.title}:",
            "",
            "| Code | Method |",
            "| --- | --- |",
        ]
        lines += [
            f"| {code} | {method} |"
            for code, method in sorted(matrix.methods.items())
        ]
    return lines


def render(
    heading: tuple[version_source.Version, str],
    matrices: list[Matrix],
    deviations: dict[str, str],
    adapted: list[dict[str, str]],
) -> str:
    """Return the summary of the records at the commit of a version."""
    version, commit = heading
    lines = [
        f"# Compliance evidence of libxxh3 {version.text}",
        "",
        (
            f"Commit `{commit}`, from the records of `doc/compliance/`: the "
            "MISRA C:2025 enforcement plan, the BARR-C:2018 and SEI CERT C "
            "matrices, and the deviation register. Written by "
            "`tools/compliance_summary.py`."
        ),
        "",
        (
            "**No formal compliance claim.** The automatic checks use "
            "open-source tools, none of them certified for MISRA C:2025, "
            "and MISRA C:2025 addresses C90 to C18 while libxxh3 is written "
            "in C23 (DEV-01). This summary states what is checked, and how."
        ),
        "",
        "## Results",
        "",
        *results(matrices),
        "",
        "## Open findings",
        "",
        *open_findings(matrices),
        "",
        "## How each guideline is checked",
        "",
        (
            "Automatic: a tool that CI runs on every change (see *Enforcement "
            "methods*). Review: the review of every change against the "
            "records. Nothing to check: the guideline only permits."
        ),
        "",
        *checks(matrices),
        "",
        "## Applied to C23 by analogy (MISRA C:2025)",
        "",
        *adapted_lines(adapted),
        "",
        "## Deviations and disapplied guidelines",
        "",
        *exceptions(matrices, deviations),
        "",
        "## Enforcement methods",
        *methods(matrices),
    ]
    return "\n".join(lines) + "\n"


@dataclasses.dataclass(frozen=True)
class Records:
    """The matrices, deviation register and C23 adaptations."""

    matrices: list[Matrix]
    deviations: dict[str, str]
    adapted: list[dict[str, str]]


def read_records(directory: pathlib.Path) -> Records:
    """Read the records; raise RecordError if they disagree."""
    records = Records(
        [load(directory, standard) for standard in STANDARDS],
        register(directory),
        adaptations(directory),
    )
    problems = problems_of(
        records.matrices, records.deviations, records.adapted
    )
    if problems:
        raise RecordError("\n".join(problems))
    return records


def parse_arguments() -> tuple[argparse.Namespace, version_source.Version]:
    """Parse the command line; exit with status 2 on a usage error."""
    parser = argparse.ArgumentParser(
        description="Summarize the compliance records of a release."
    )
    parser.add_argument("--records", type=pathlib.Path, default=RECORDS)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--output", type=pathlib.Path, required=True)
    parser.add_argument("version")
    options = parser.parse_args()
    version = version_source.parse(options.version)
    if version is None:
        parser.error(f"{options.version} is not X.Y.Z or X.Y.Z-rc.N")
    if not COMMIT.fullmatch(options.commit):
        parser.error(f"{options.commit} is not a full commit hash")
    return options, version


def main() -> int:
    """Write the summary; return the exit status."""
    options, version = parse_arguments()
    try:
        records = read_records(options.records)
    except RecordError as error:
        for line in str(error).splitlines():
            print(f"compliance_summary: {line}", file=sys.stderr)
        return 1
    options.output.write_text(
        render(
            (version, options.commit),
            records.matrices,
            records.deviations,
            records.adapted,
        ),
        encoding="utf-8",
    )
    found = sum(
        row.state() == "Open" for m in records.matrices for row in m.rows
    )
    print(f"compliance_summary: {options.output.name}: {found} open findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
