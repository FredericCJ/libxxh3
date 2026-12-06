# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/make_sbom.py."""

import hashlib
import json
import pathlib
import subprocess
import sys
from typing import Any

import pytest

import check_dist
import version_source
from tests.test_check_dist import (
    VERSION,
    package_members,
    package_name,
    source_members,
    write_archive,
    write_evidence,
)

TOOL = pathlib.Path(check_dist.__file__).with_name("make_sbom.py")
# The validator of the SPDX project, pinned in tools/uv.lock.
VALIDATOR = pathlib.Path(sys.executable).with_name("pyspdxtools")
EPOCH = "1765000000"
SBOM = f"libxxh3-{VERSION}.spdx.json"
DOCS = f"libxxh3-{VERSION}-docs-html.tar.gz"
SOURCES = f"libxxh3-{VERSION}-src.tar.gz"
NOTICE = "/* Copyright (c) 2026 FredericCJF */\n"
CLANG = "SPDXRef-Tool-Clang-21.1.8"
RISCV = "SPDXRef-Archive-riscv64"


def docs_members() -> dict[str, str]:
    return {
        "index.html": (
            '<meta name="generator" content="Doxygen 1.15.0"/>\n'
            '<div id="projectname">libxxh3<span id="projectnumber">'
            f"&#160;{VERSION}</span>\n"
        ),
        "jquery.js": "/*! jQuery v3.6.0 | (c) OpenJS Foundation */\n",
    }


@pytest.fixture
def dist(tmp_path: pathlib.Path) -> pathlib.Path:
    """The archives of release 1.1.0-rc.1 and the CI build evidence."""
    directory = tmp_path / "dist"
    directory.mkdir()
    for architecture in check_dist.ARCHITECTURES:
        name = package_name(architecture)
        members = package_members()
        members["include/libxxh3/xxh3.h"] = NOTICE
        write_archive(directory / name, name.removesuffix(".tar.gz"), members)
    write_archive(
        directory / DOCS, DOCS.removesuffix(".tar.gz"), docs_members()
    )
    write_archive(directory / SOURCES, f"libxxh3-{VERSION}", source_members())
    write_evidence(tmp_path / "evidence")
    riscv = tmp_path / "evidence" / "package-riscv64.json"
    facts = json.loads(riscv.read_text(encoding="utf-8"))
    facts["build"]["compilers"] = "C Clang 21.1.8, C++ Clang 21.1.8"
    riscv.write_text(json.dumps(facts), encoding="utf-8")
    return directory


def make_sbom(
    dist: pathlib.Path, *extra: str, evidence: list[pathlib.Path] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run make_sbom.py on the archives of dist."""
    if evidence is None:
        evidence = sorted((dist.parent / "evidence").glob("*.json"))
    return subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--epoch",
            EPOCH,
            "--output",
            str(dist / SBOM),
            *(f"--evidence={path}" for path in evidence),
            *extra,
            VERSION,
            *map(str, sorted(dist.glob("*.tar.gz"))),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def inventory(dist: pathlib.Path) -> dict[str, Any]:
    done = make_sbom(dist)
    assert (done.returncode, done.stderr) == (0, "")
    document: dict[str, Any] = json.loads((dist / SBOM).read_text("utf-8"))
    return document


def packages(document: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {package["SPDXID"]: package for package in document["packages"]}


def relations(document: dict[str, Any]) -> set[tuple[str, str, str]]:
    return {
        (
            relation["spdxElementId"],
            relation["relationshipType"],
            relation["relatedSpdxElement"],
        )
        for relation in document["relationships"]
        if relation["relationshipType"] != "CONTAINS"
        or not relation["relatedSpdxElement"].startswith("SPDXRef-File-")
    }


def test_the_inventory_is_valid_spdx(dist: pathlib.Path) -> None:
    done = make_sbom(dist)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == f"make_sbom: {SBOM}: 12 packages, 20 files\n"
    validated = subprocess.run(
        [str(VALIDATOR), "-i", str(dist / SBOM)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert (validated.returncode, validated.stdout, validated.stderr) == (
        0,
        "",
        "",
    )
    parsed = version_source.parse(VERSION)
    assert parsed is not None
    assert (
        check_dist.check(parsed, sorted(dist.iterdir()), release=False) == []
    )


def test_licenses_are_asserted_for_what_ships(dist: pathlib.Path) -> None:
    found = packages(inventory(dist))
    licenses = {
        identifier: (package["licenseDeclared"], package["copyrightText"])
        for identifier, package in found.items()
    }
    ours = ("MPL-2.0", "Copyright (c) 2026 FredericCJF")
    assert licenses["SPDXRef-Archive-x86-64"] == ours
    assert licenses["SPDXRef-Archive-sources"] == ("MPL-2.0", "NOASSERTION")
    assert licenses["SPDXRef-Archive-docs"] == (
        "MPL-2.0 AND MIT",
        "NOASSERTION",
    )
    assert licenses["SPDXRef-Component-jQuery"][0] == "MIT"
    assert found["SPDXRef-Component-jQuery"]["versionInfo"] == "3.6.0"
    for identifier, (declared, _) in licenses.items():
        if identifier.startswith(("SPDXRef-Tool-", "SPDXRef-Oracle-")):
            assert declared == "NOASSERTION", identifier


def test_what_built_and_tested_the_release_is_identified(
    dist: pathlib.Path,
) -> None:
    found = relations(inventory(dist))
    archives = [
        "SPDXRef-Archive-aarch64",
        "SPDXRef-Archive-docs",
        "SPDXRef-Archive-riscv64",
        "SPDXRef-Archive-sources",
        "SPDXRef-Archive-x86-64",
    ]
    expected = {
        ("SPDXRef-DOCUMENT", "DESCRIBES", archive) for archive in archives
    }
    expected |= {
        (archive, "GENERATED_FROM", "SPDXRef-Archive-sources")
        for archive in archives
        if archive != "SPDXRef-Archive-sources"
    }
    expected |= {
        ("SPDXRef-Tool-ubuntu-26.04", "BUILD_TOOL_OF", archive)
        for archive in archives
    }
    expected |= {
        (tool, "BUILD_TOOL_OF", f"SPDXRef-Archive-{label}")
        for label in ("x86-64", "aarch64")
        for tool in ("SPDXRef-Tool-GCC-15.2.0", "SPDXRef-Tool-CMake-4.2.3")
    }
    expected |= {
        (
            "SPDXRef-Tool-Clang-21.1.8",
            "BUILD_TOOL_OF",
            "SPDXRef-Archive-riscv64",
        ),
        (
            "SPDXRef-Tool-CMake-4.2.3",
            "BUILD_TOOL_OF",
            "SPDXRef-Archive-riscv64",
        ),
        (
            "SPDXRef-Tool-Doxygen-1.15.0",
            "BUILD_TOOL_OF",
            "SPDXRef-Archive-docs",
        ),
        ("SPDXRef-Archive-docs", "CONTAINS", "SPDXRef-Component-jQuery"),
        (
            "SPDXRef-Oracle-xxHash-0.8.3",
            "TEST_DEPENDENCY_OF",
            "SPDXRef-Archive-sources",
        ),
    }
    assert found == expected


def test_files_and_verification_code_match_the_archive(
    dist: pathlib.Path,
) -> None:
    document = inventory(dist)
    package = packages(document)["SPDXRef-Archive-x86-64"]
    root = package_name("x86_64").removesuffix(".tar.gz")
    contained = {
        relation["relatedSpdxElement"]
        for relation in document["relationships"]
        if relation["spdxElementId"] == "SPDXRef-Archive-x86-64"
    }
    files = [f for f in document["files"] if f["SPDXID"] in contained]
    regular = {
        name: text
        for name, text in package_members().items()
        if not text.startswith("-> ")
    }
    regular["include/libxxh3/xxh3.h"] = NOTICE
    assert {f["fileName"] for f in files} == {
        f"./{root}/{name}" for name in regular
    }
    sha1 = sorted(
        hashlib.sha1(text.encode(), usedforsecurity=False).hexdigest()
        for text in regular.values()
    )
    code = hashlib.sha1("".join(sha1).encode(), usedforsecurity=False)
    assert package["packageVerificationCode"] == {
        "packageVerificationCodeValue": code.hexdigest()
    }
    # The documentation is listed as one archive, without its files.
    docs = packages(document)["SPDXRef-Archive-docs"]
    assert docs["filesAnalyzed"] is False
    assert "packageVerificationCode" not in docs


def test_the_inventory_is_reproducible(dist: pathlib.Path) -> None:
    """The same archives, evidence and epoch give the same bytes."""
    document = inventory(dist)
    assert document["creationInfo"]["created"] == "2025-12-06T05:46:40Z"
    first = (dist / SBOM).read_bytes()
    (dist / SBOM).unlink()
    assert make_sbom(dist).returncode == 0
    assert (dist / SBOM).read_bytes() == first


def test_every_package_needs_build_evidence(dist: pathlib.Path) -> None:
    evidence = sorted((dist.parent / "evidence").glob("package-[ax]*.json"))
    done = make_sbom(dist, evidence=evidence)
    assert (done.returncode, done.stderr) == (
        1,
        "make_sbom: no build evidence of the job package-riscv64\n",
    )
    assert not (dist / SBOM).exists()


def test_malformed_evidence_is_refused(dist: pathlib.Path) -> None:
    broken = dist.parent / "evidence" / "package-x86_64.json"
    broken.write_text("{}", encoding="utf-8")
    done = make_sbom(dist)
    assert (done.returncode, done.stderr) == (
        1,
        f"make_sbom: {broken}: no build evidence: 'job'\n",
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("SHA256SUMS", "SHA256SUMS is not an archive of 1.1.0-rc.1"),
        (
            "libxxh3-1.1.0-src.tar.gz",
            "libxxh3-1.1.0-src.tar.gz is not an archive of 1.1.0-rc.1",
        ),
    ],
)
def test_only_archives_of_the_version(
    dist: pathlib.Path, name: str, expected: str
) -> None:
    (dist / name).write_bytes(b"")
    done = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--epoch",
            EPOCH,
            "--output",
            str(dist / SBOM),
            VERSION,
            str(dist / SOURCES),
            str(dist / name),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (1, f"make_sbom: {expected}\n")


def test_the_sources_are_needed(dist: pathlib.Path) -> None:
    (dist / SOURCES).unlink()
    done = make_sbom(dist)
    assert (done.returncode, done.stderr) == (
        1,
        "make_sbom: the archive of the sources is missing\n",
    )


def test_usage_error() -> None:
    done = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--epoch",
            EPOCH,
            "--output",
            "x",
            "1.1",
            "a.tar.gz",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 2
    assert "1.1 is not X.Y.Z or X.Y.Z-rc.N" in done.stderr
