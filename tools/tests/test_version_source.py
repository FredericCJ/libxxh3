# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/version_source.py and of the version source itself.

Callers: tools/release.py, tools/check_release.py and
tools/check_symbols.py import the module; the release workflow and the
maintainer run it to print the version. CMake reads the same source, so
the grammar of the module is checked against cmake -P on a copy of the
real cmake/Xxh3Version.cmake.
"""

import pathlib
import re
import shutil
import subprocess

import pytest

import version_source
from tests.support import SOURCE, Repo, create_repo
from tests.support import version_source as source_text

NAME = "cmake/Xxh3Version.cmake"

# (version, valid): the boundaries of every field of the grammar.
VERSIONS = [
    ("0.0.0", True),
    ("1.0.0", True),
    ("999.99.99", True),
    ("1.1.0-rc.1", True),
    ("1.1.0-rc.10", True),
    ("10.20.30-rc.999", True),
    ("1000.0.0", False),
    ("1.100.0", False),
    ("1.0.100", False),
    ("01.0.0", False),
    ("1.00.0", False),
    ("1.0.01", False),
    ("1.0", False),
    ("1.0.0.0", False),
    ("v1.0.0", False),
    ("1.0.0-rc", False),
    ("1.0.0-rc.0", False),
    ("1.0.0-rc.01", False),
    ("1.0.0-rc.1.1", False),
    ("1.0.0-RC.1", False),
    ("1.0.0-beta.1", False),
    ("1.0.0+build.1", False),
    ("1.0.0-rc.1+build.1", False),
    ("", False),
    (" 1.0.0", False),
]


@pytest.mark.parametrize(("version", "valid"), VERSIONS)
def test_parse(version: str, *, valid: bool) -> None:
    assert (version_source.parse(version) is not None) is valid


def test_parse_fields() -> None:
    assert version_source.parse("12.3.45-rc.6") == (
        "12.3.45-rc.6",
        12,
        3,
        45,
        6,
    )
    release = version_source.parse("2.0.1")
    candidate = version_source.parse("2.0.1-rc.2")
    assert release is not None
    assert candidate is not None
    assert (release.core, release.prerelease) == ("2.0.1", False)
    assert (candidate.core, candidate.prerelease) == ("2.0.1", True)


@pytest.mark.parametrize(("version", "valid"), VERSIONS)
def test_cmake_applies_the_same_grammar(
    tmp_path: pathlib.Path, version: str, *, valid: bool
) -> None:
    """The real source, run by cmake -P, accepts exactly the same versions."""
    text = (SOURCE / NAME).read_text(encoding="utf-8")
    assert version_source.declared(text) == version_source.read().text
    copy = tmp_path / "Xxh3Version.cmake"
    copy.write_text(
        version_source.LINE.sub(f'set(XXH3_VERSION "{version}")', text),
        encoding="utf-8",
    )
    trailer = tmp_path / "print.cmake"
    trailer.write_text(
        f'include("{copy}")\n'
        'message(STATUS "${XXH3_VERSION_MAJOR} ${XXH3_VERSION_MINOR} '
        '${XXH3_VERSION_PATCH} ${XXH3_VERSION_CORE}")\n',
        encoding="utf-8",
    )
    cmake = shutil.which("cmake")
    assert cmake is not None, "the tooling tests need CMake"
    result = subprocess.run(
        [cmake, "-P", str(trailer)],
        check=False,
        capture_output=True,
        text=True,
    )
    assert (result.returncode == 0) is valid, result.stderr
    parsed = version_source.parse(version)
    if parsed is None:
        assert "invalid version" in result.stderr
    else:
        fields = f"{parsed.major} {parsed.minor} {parsed.patch} {parsed.core}"
        assert result.stdout == f"-- {fields}\n"


def test_declared_needs_exactly_one_line() -> None:
    assert version_source.declared(source_text("1.2.3")) == "1.2.3"
    for text, count in (
        ("# nothing\n", 0),
        (source_text() + 'set(XXH3_VERSION "1.0.0")\n', 2),
        # The line must be exactly the declaration, without indentation.
        ('  set(XXH3_VERSION "1.0.0")\n', 0),
    ):
        with pytest.raises(version_source.SourceError) as error:
            version_source.declared(text)
        assert str(error.value) == (
            f"{NAME}: {count} set(XXH3_VERSION ...) lines instead of 1"
        )


def test_read(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "Xxh3Version.cmake"
    path.write_text(source_text("3.2.1-rc.4"), encoding="utf-8")
    assert version_source.read(path) == ("3.2.1-rc.4", 3, 2, 1, 4)
    path.write_text(source_text("3.2"), encoding="utf-8")
    with pytest.raises(version_source.SourceError) as error:
        version_source.read(path)
    assert str(error.value) == f"{NAME}: invalid version '3.2'"
    path.unlink()
    with pytest.raises(version_source.SourceError) as error:
        version_source.read(path)
    assert str(error.value) == f"{NAME} is missing"


def test_replace_changes_the_declaration_only() -> None:
    version = version_source.parse("1.1.0-rc.1")
    assert version is not None
    assert version_source.replace(source_text(), version) == source_text(
        "1.1.0-rc.1"
    )
    with pytest.raises(version_source.SourceError):
        version_source.replace("# nothing\n", version)


def test_the_repository_declares_a_valid_version() -> None:
    version = version_source.read()
    assert re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(-rc\.[0-9]+)?", version.text)


# Command line.


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> Repo:
    return create_repo(tmp_path / "repo", {NAME: source_text("1.2.3-rc.4")})


def test_cli_prints_the_version(repo: Repo) -> None:
    result = repo.tool("version_source.py")
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "1.2.3-rc.4\n",
        "",
    )


def test_cli_reports_an_invalid_source(repo: Repo) -> None:
    repo.write(NAME, source_text("1.2"))
    result = repo.tool("version_source.py")
    assert (result.returncode, result.stdout, result.stderr) == (
        1,
        "",
        f"version_source: {NAME}: invalid version '1.2'\n",
    )


@pytest.mark.parametrize(
    ("version", "status", "stderr"),
    [
        ("2.0.0", 0, ""),
        ("2.0", 1, "version_source: invalid version '2.0'\n"),
    ],
)
def test_cli_validates_a_version(
    repo: Repo, version: str, status: int, stderr: str
) -> None:
    result = repo.tool("version_source.py", version)
    assert (result.returncode, result.stdout, result.stderr) == (
        status,
        "",
        stderr,
    )


def test_cli_usage(repo: Repo) -> None:
    result = repo.tool("version_source.py", "1.0.0", "2.0.0")
    assert result.returncode == 2
    assert "unrecognized arguments: 2.0.0" in result.stderr
