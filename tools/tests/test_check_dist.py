# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_dist.py.

Callers: the release workflow, on the assets it is about to publish, and
ci/run_job.sh, on the package of each architecture. The archives here
have the layout of CPack, Doxygen and git archive output, with small
contents.
"""

import hashlib
import io
import json
import pathlib
import subprocess
import sys
import tarfile
from collections.abc import Callable
from typing import Any

import pytest

import check_dist
import version_source

VERSION = "1.1.0-rc.1"
TOOL = pathlib.Path(check_dist.__file__)
MAKE_SBOM = TOOL.with_name("make_sbom.py")
SBOM = f"libxxh3-{VERSION}.spdx.json"
COMMIT = "0123456789abcdef0123456789abcdef01234567"
REPORTS = {
    kind: f"libxxh3-{VERSION}-{kind}.md"
    for kind in ("compliance", "validation")
}


def header(version: str = VERSION, string: str | None = None) -> str:
    parsed = version_source.parse(version)
    assert parsed is not None
    return (
        f"#define XXH3_VERSION_MAJOR ({parsed.major}U)\n"
        f"#define XXH3_VERSION_MINOR ({parsed.minor}U)\n"
        f"#define XXH3_VERSION_PATCH ({parsed.patch}U)\n"
        "#define XXH3_VERSION_NUMBER \\\n    (12345U)\n"
        f'#define XXH3_VERSION_STRING "{string or version}"\n'
    )


# A member: a regular file with its text, or a symbolic link ("-> target").
Members = dict[str, str]


def package_members(version: str = VERSION, core: str = "1.1.0") -> Members:
    major = core.partition(".")[0]
    return {
        "include/libxxh3/xxh3.h": "/* API */\n",
        "include/libxxh3/xxh3_version.h": header(version),
        "lib/libxxh3.a": "archive",
        f"lib/libxxh3.so.{core}": "ELF",
        f"lib/libxxh3.so.{major}": f"-> libxxh3.so.{core}",
        "lib/libxxh3.so": f"-> libxxh3.so.{major}",
        "lib/pkgconfig/libxxh3.pc": f"Name: libxxh3\nVersion: {core}\n",
        "lib/cmake/libxxh3/libxxh3ConfigVersion.cmake": (
            f'set(PACKAGE_VERSION "{core}")\n'
        ),
    }


def docs_members(number: str = VERSION) -> Members:
    return {
        "index.html": (
            '<div id="projectname">libxxh3<span id="projectnumber">'
            f"&#160;{number}</span>\n"
        ),
        "search/search.js": "// search\n",
    }


def source_members(version: str = VERSION) -> Members:
    return {
        "CMakeLists.txt": "project(libxxh3)\n",
        "cmake/Xxh3Version.cmake": f'set(XXH3_VERSION "{version}")\n',
    }


def write_archive(path: pathlib.Path, root: str, members: Members) -> None:
    """Write a gzip-compressed tar archive with members under root."""
    with tarfile.open(path, "w:gz") as archive:
        directory = tarfile.TarInfo(root)
        directory.type = tarfile.DIRTYPE
        directory.mode = 0o755
        archive.addfile(directory)
        for name, text in members.items():
            info = tarfile.TarInfo(f"{root}/{name}" if root else name)
            if text.startswith("-> "):
                info.type = tarfile.SYMTYPE
                info.linkname = text.removeprefix("-> ")
                archive.addfile(info)
            else:
                data = text.encode("utf-8")
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))


def write_sums(directory: pathlib.Path, names: list[str]) -> pathlib.Path:
    lines = [
        f"{hashlib.sha256((directory / name).read_bytes()).hexdigest()}"
        f"  {name}"
        for name in names
    ]
    path = directory / "SHA256SUMS"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def package_name(architecture: str, version: str = VERSION) -> str:
    return f"libxxh3-{version}-linux-{architecture}.tar.gz"


def write_evidence(directory: pathlib.Path) -> list[pathlib.Path]:
    """Write the build evidence of a package job per architecture."""
    directory.mkdir(exist_ok=True)
    paths = []
    for architecture in check_dist.ARCHITECTURES:
        path = directory / f"package-{architecture}.json"
        path.write_text(
            json.dumps(
                {
                    "job": f"package-{architecture}",
                    "build": {
                        "compilers": "C GNU 15.2.0, C++ GNU 15.2.0",
                        "cmake": "4.2.3",
                    },
                }
            ),
            encoding="utf-8",
        )
        paths.append(path)
    return paths


def write_report(
    directory: pathlib.Path, kind: str, commit: str = COMMIT
) -> None:
    """Write the compliance or validation report of VERSION at commit."""
    (directory / REPORTS[kind]).write_text(
        f"# {kind.capitalize()} evidence of libxxh3 {VERSION}\n\n"
        f"Commit `{commit}`, and the rest.\n",
        encoding="utf-8",
    )


def write_sbom(directory: pathlib.Path, version: str = VERSION) -> None:
    """Write the inventory of the archives of directory."""
    evidence = write_evidence(directory.parent / "evidence")
    subprocess.run(
        [
            sys.executable,
            str(MAKE_SBOM),
            "--epoch",
            "1765000000",
            "--output",
            str(directory / f"libxxh3-{version}.spdx.json"),
            *(f"--evidence={path}" for path in evidence),
            version,
            *map(str, sorted(directory.glob(f"libxxh3-{version}-*.tar.gz"))),
        ],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def dist(tmp_path: pathlib.Path) -> pathlib.Path:
    """The assets of release 1.1.0-rc.1, as the release workflow makes."""
    directory = tmp_path / "dist"
    directory.mkdir()
    names = []
    for architecture in check_dist.ARCHITECTURES:
        name = package_name(architecture)
        write_archive(
            directory / name, name.removesuffix(".tar.gz"), package_members()
        )
        names.append(name)
    docs = f"libxxh3-{VERSION}-docs-html.tar.gz"
    write_archive(
        directory / docs, docs.removesuffix(".tar.gz"), docs_members()
    )
    source = f"libxxh3-{VERSION}-src.tar.gz"
    write_archive(directory / source, f"libxxh3-{VERSION}", source_members())
    write_sbom(directory)
    for kind in REPORTS:
        write_report(directory, kind)
    names += [docs, source, SBOM, *REPORTS.values()]
    write_sums(directory, names)
    return directory


def assets(directory: pathlib.Path) -> list[pathlib.Path]:
    return sorted(directory.iterdir())


def resum(directory: pathlib.Path) -> None:
    """Rewrite the inventory and SHA256SUMS for the archives of directory."""
    write_sbom(directory)
    write_sums(
        directory,
        [path.name for path in assets(directory) if path.name != "SHA256SUMS"],
    )


def problems(
    directory: pathlib.Path, version: str = VERSION, *, release: bool = True
) -> list[str]:
    parsed = version_source.parse(version)
    assert parsed is not None
    return check_dist.check(parsed, assets(directory), release=release)


def test_release_assets_agree(dist: pathlib.Path) -> None:
    assert problems(dist) == []


def test_command_line(dist: pathlib.Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--release",
            VERSION,
            *map(str, assets(dist)),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "",
        f"check_dist: 9 assets of libxxh3 {VERSION}, 0 problems\n",
    )


def test_command_line_reports_problems(dist: pathlib.Path) -> None:
    result = subprocess.run(
        [sys.executable, str(TOOL), "1.1.0", *map(str, assets(dist))],
        check=False,
        capture_output=True,
        text=True,
    )
    archives = [
        path.name for path in assets(dist) if path.name != "SHA256SUMS"
    ]
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr.splitlines() == [
        *(
            f"check_dist: {name}: not an asset of libxxh3 1.1.0"
            for name in archives
        ),
        *(
            f"check_dist: SHA256SUMS: lists {name}, which is not given"
            for name in archives
        ),
        "check_dist: 9 assets of libxxh3 1.1.0, 16 problems",
    ]


@pytest.mark.parametrize(
    "arguments",
    [["1.1", "x.tar.gz"], ["1.1.0-beta.1", "x.tar.gz"], ["1.1.0"]],
)
def test_usage_errors(arguments: list[str]) -> None:
    result = subprocess.run(
        [sys.executable, str(TOOL), *arguments],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 2
    assert result.stderr.startswith("usage: check_dist.py")


def test_one_package_without_release(dist: pathlib.Path) -> None:
    parsed = version_source.parse(VERSION)
    assert parsed is not None
    path = dist / package_name("x86_64")
    assert check_dist.check(parsed, [path], release=False) == []
    assert check_dist.check(parsed, [path], release=True) == [
        "missing SHA256SUMS",
        f"missing {REPORTS['compliance']}",
        f"missing libxxh3-{VERSION}-docs-html.tar.gz",
        f"missing {package_name('aarch64')}",
        f"missing {package_name('riscv64')}",
        f"missing libxxh3-{VERSION}-src.tar.gz",
        f"missing {REPORTS['validation']}",
        f"missing {SBOM}",
    ]


def test_package_of_the_numeric_version_is_rejected(
    dist: pathlib.Path,
) -> None:
    """The defect of 1.0.0: a release candidate packaged as X.Y.Z."""
    (dist / package_name("riscv64")).unlink()
    old = package_name("riscv64", "1.1.0")
    write_archive(dist / old, old.removesuffix(".tar.gz"), package_members())
    assert problems(dist) == [
        f"{old}: not an asset of libxxh3 {VERSION}",
        f"missing {package_name('riscv64')}",
        f"SHA256SUMS: lists {package_name('riscv64')}, which is not given",
        f"{SBOM}: lists {package_name('riscv64')}, which is not given",
    ]


@pytest.mark.parametrize(
    ("members", "root", "expected"),
    [
        (
            package_members(),
            "libxxh3-1.1.0-linux-x86_64",
            [
                (
                    "{name}: libxxh3-1.1.0-linux-x86_64 is outside "
                    "libxxh3-1.1.0-rc.1-linux-x86_64/"
                )
            ],
        ),
        (
            {
                **package_members(),
                "include/libxxh3/xxh3_version.h": header("1.1.0"),
            },
            None,
            [
                (
                    "{name}: xxh3_version.h defines XXH3_VERSION_STRING "
                    '"1.1.0", expected "1.1.0-rc.1"'
                )
            ],
        ),
        (
            {
                key: value
                for key, value in package_members().items()
                if key != "include/libxxh3/xxh3_version.h"
            },
            None,
            ["{name}: no include/libxxh3/xxh3_version.h"],
        ),
        (
            package_members(core="1.1.1"),
            None,
            [
                "{name}: libxxh3.pc is not Version: 1.1.0",
                "{name}: libxxh3ConfigVersion.cmake is not 1.1.0",
                "{name}: unexpected shared library libxxh3.so.1.1.1",
                "{name}: no libxxh3.so.1.1.0",
                "{name}: libxxh3.so.1 is not a link to libxxh3.so.1.1.0",
            ],
        ),
        (
            {
                key: value
                for key, value in package_members().items()
                if "pkgconfig" not in key and "ConfigVersion" not in key
            },
            None,
            [
                "{name}: 0 pkg-config files instead of 1",
                "{name}: 0 CMake package version files instead of 1",
            ],
        ),
        (
            {**package_members(), "lib/libxxh3.so.1": "ELF"},
            None,
            ["{name}: libxxh3.so.1 is not a link to libxxh3.so.1.1.0"],
        ),
        (
            {**package_members(), "../escape.h": "x"},
            None,
            [
                (
                    "{name}: unsafe member name "
                    "libxxh3-1.1.0-rc.1-linux-x86_64/../escape.h"
                )
            ],
        ),
    ],
)
def test_package_problems(
    dist: pathlib.Path, members: Members, root: str | None, expected: list[str]
) -> None:
    name = package_name("x86_64")
    write_archive(dist / name, root or name.removesuffix(".tar.gz"), members)
    resum(dist)
    assert problems(dist) == [line.format(name=name) for line in expected]


def test_package_in_a_multiarch_libdir(dist: pathlib.Path) -> None:
    name = package_name("aarch64")
    members = {
        key.replace("lib/", "lib/aarch64-linux-gnu/", 1): value
        for key, value in package_members().items()
    }
    write_archive(dist / name, name.removesuffix(".tar.gz"), members)
    resum(dist)
    assert problems(dist) == []


@pytest.mark.parametrize(
    ("archive", "members", "expected"),
    [
        (
            "docs-html",
            docs_members("1.1.0"),
            "{name}: the project number is 1.1.0",
        ),
        ("docs-html", {"other.html": "x"}, "{name}: no index.html"),
        (
            "src",
            source_members("1.1.0"),
            "{name}: cmake/Xxh3Version.cmake declares 1.1.0",
        ),
        ("src", {"README.md": "x"}, "{name}: no cmake/Xxh3Version.cmake"),
        (
            "src",
            {"cmake/Xxh3Version.cmake": "# none\n"},
            (
                "{name}: cmake/Xxh3Version.cmake: "
                "0 set(XXH3_VERSION ...) lines instead of 1"
            ),
        ),
    ],
)
def test_docs_and_sources_problems(
    dist: pathlib.Path, archive: str, members: Members, expected: str
) -> None:
    name = f"libxxh3-{VERSION}-{archive}.tar.gz"
    root = name.removesuffix(".tar.gz").removesuffix("-src")
    write_archive(dist / name, root, members)
    resum(dist)
    assert problems(dist) == [expected.format(name=name)]


def test_sums_problems(dist: pathlib.Path) -> None:
    sums = dist / "SHA256SUMS"
    lines = sums.read_text(encoding="utf-8").splitlines()
    first_digest, first_name = lines[0].split("  ")
    second_name = lines[1].split("  ")[1]
    lines[0] = f"{'0' * 64}  {first_name}"
    lines[1] = "not a sum line"
    lines.append(f"{first_digest}  libxxh3-extra.tar.gz")
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert problems(dist) == [
        "SHA256SUMS:2: malformed or repeated line",
        "SHA256SUMS: lists libxxh3-extra.tar.gz, which is not given",
        f"SHA256SUMS: does not list {second_name}",
        f"SHA256SUMS: wrong digest for {first_name}",
    ]


def test_unreadable_and_missing_assets(
    dist: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    name = package_name("x86_64")
    (dist / name).write_bytes(b"not an archive")
    parsed = version_source.parse(VERSION)
    assert parsed is not None
    missing = tmp_path / package_name("aarch64")
    assert check_dist.check(parsed, [dist / name, missing], release=False) == [
        f"{package_name('aarch64')}: not found",
        f"{name}: not a readable gzip-compressed tar archive",
    ]


Edit = Callable[[dict[str, Any]], None]


def drop_package(document: dict[str, Any], label: str) -> None:
    document["packages"] = [
        package
        for package in document["packages"]
        if package["SPDXID"] != f"SPDXRef-Archive-{label}"
    ]


def set_field(label: str, field: str, value: object) -> Edit:
    def change(document: dict[str, Any]) -> None:
        for package in document["packages"]:
            if package["SPDXID"] == f"SPDXRef-Archive-{label}":
                package[field] = value

    return change


def drop_one_file(document: dict[str, Any]) -> None:
    for relationship in document["relationships"]:
        if relationship["spdxElementId"] == "SPDXRef-Archive-sources" and (
            relationship["relationshipType"] == "CONTAINS"
        ):
            document["relationships"].remove(relationship)
            return


def add_package(document: dict[str, Any]) -> None:
    document["packages"].append(
        {"SPDXID": "SPDXRef-Extra", "packageFileName": "extra.tar.gz"}
    )


X86 = package_name("x86_64")
SOURCES = f"libxxh3-{VERSION}-src.tar.gz"
NOT_OURS = f"{SBOM}: not the SPDX 2.3 inventory of libxxh3-{VERSION}"


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda d: d.update(spdxVersion="SPDX-2.2"), NOT_OURS),
        (lambda d: d.update(name="libxxh3-1.1.0"), NOT_OURS),
        (lambda d: d.update(documentNamespace="https://x.example/"), NOT_OURS),
        (lambda d: drop_package(d, "x86-64"), f"{SBOM}: does not list {X86}"),
        (
            set_field("x86-64", "checksums", []),
            f"{SBOM}: wrong version or digest of {X86}",
        ),
        (
            set_field("x86-64", "versionInfo", "1.1.0"),
            f"{SBOM}: wrong version or digest of {X86}",
        ),
        (
            drop_one_file,
            f"{SBOM}: the files of {SOURCES} differ from the archive",
        ),
        (add_package, f"{SBOM}: lists extra.tar.gz, which is not given"),
        (
            lambda d: d.pop("relationships"),
            f"{SBOM}: malformed inventory: KeyError('relationships')",
        ),
    ],
)
def test_inventory_problems(
    dist: pathlib.Path, change: Edit, expected: str
) -> None:
    path = dist / SBOM
    document = json.loads(path.read_text(encoding="utf-8"))
    change(document)
    path.write_text(json.dumps(document), encoding="utf-8")
    write_sums(
        dist,
        [p.name for p in assets(dist) if p.name != "SHA256SUMS"],
    )
    assert problems(dist) == [expected]


def test_an_unreadable_inventory(dist: pathlib.Path) -> None:
    (dist / SBOM).write_text("{not JSON", encoding="utf-8")
    write_sums(
        dist,
        [p.name for p in assets(dist) if p.name != "SHA256SUMS"],
    )
    assert problems(dist) == [f"{SBOM}: not a readable inventory"]


@pytest.mark.parametrize(
    ("kind", "text"),
    [
        ("compliance", ""),
        ("compliance", "# Compliance evidence of libxxh3 1.1.0\n\n"),
        (
            "validation",
            f"# Compliance evidence of libxxh3 {VERSION}\n\nCommit `{COMMIT}`",
        ),
        ("validation", f"# Validation evidence of libxxh3 {VERSION}\n\n"),
        (
            "validation",
            f"# Validation evidence of libxxh3 {VERSION}\nCommit `{COMMIT}`",
        ),
        (
            "compliance",
            f"# Compliance evidence of libxxh3 {VERSION}\n\nCommit `abc`",
        ),
    ],
)
def test_report_problems(dist: pathlib.Path, kind: str, text: str) -> None:
    (dist / REPORTS[kind]).write_text(text, encoding="utf-8")
    resum(dist)
    assert problems(dist) == [
        (
            f"{REPORTS[kind]}: not the {kind} report of libxxh3 {VERSION}, "
            "with its commit"
        )
    ]


def test_reports_of_different_commits(dist: pathlib.Path) -> None:
    other = "f" * 40
    write_report(dist, "validation", other)
    resum(dist)
    names = f"{REPORTS['compliance']} {COMMIT}, {REPORTS['validation']}"
    assert problems(dist) == [
        f"the reports name different commits: {names} {other}"
    ]


def test_the_reports_written_by_the_tools(dist: pathlib.Path) -> None:
    """The reports that the tools write pass the checks."""
    subprocess.run(
        [
            sys.executable,
            str(TOOL.with_name("compliance_summary.py")),
            "--commit",
            COMMIT,
            "--output",
            str(dist / REPORTS["compliance"]),
            VERSION,
        ],
        check=True,
        capture_output=True,
    )
    resum(dist)
    assert problems(dist) == []
