# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The build regenerates the version header when it must, and only then.

The top-level CMakeLists.txt generates libxxh3/xxh3_version.h from the
version source, cmake/Xxh3Version.cmake, and the template
inc/libxxh3/xxh3_version.h.in: once at configure time, and again in any
build that finds the header missing or older than one of its inputs.
Each test builds a copy of the library sources with CMake, Ninja and the
GCC of the presets (or $CC), changes one input or deletes the output,
then builds again. A build with nothing to do must do nothing.
"""

import dataclasses
import os
import pathlib
import re
import shutil
import subprocess

import pytest

import version_source
from tests.support import SOURCE

HEADER = pathlib.Path("inc") / "libxxh3" / "xxh3_version.h"
TEMPLATE = pathlib.Path("inc") / "libxxh3" / "xxh3_version.h.in"
VERSION_SOURCE = pathlib.Path("cmake") / "Xxh3Version.cmake"
# The object of the library that includes xxh3.h, so the version header.
OBJECT = "src/CMakeFiles/xxh3_objects.dir/xxh3.c.o"
NO_WORK = "ninja: no work to do."


@dataclasses.dataclass(frozen=True)
class Project:
    """A configured copy of the library sources and its build tree."""

    source: pathlib.Path
    build: pathlib.Path

    def build_all(self) -> subprocess.CompletedProcess[str]:
        """Build every target; return the result, whatever the status."""
        return subprocess.run(
            ["cmake", "--build", str(self.build)],
            check=False,
            capture_output=True,
            text=True,
        )

    def header(self) -> str:
        """The generated version header."""
        return (self.build / HEADER).read_text(encoding="utf-8")

    def set_version(self, version: str) -> None:
        """Declare another version in the copy of the version source."""
        path = self.source / VERSION_SOURCE
        text = path.read_text(encoding="utf-8")
        path.write_text(
            version_source.LINE.sub(f'set(XXH3_VERSION "{version}")', text),
            encoding="utf-8",
        )


def built(project: Project) -> str:
    """Build the project, which must succeed; return the output."""
    result = project.build_all()
    assert result.returncode == 0, result.stdout + result.stderr
    return result.stdout


@pytest.fixture
def project(tmp_path: pathlib.Path) -> Project:
    """Copy the library sources, then configure and build them."""
    source = tmp_path / "source"
    source.mkdir()
    shutil.copy2(SOURCE / "CMakeLists.txt", source)
    for directory in ("cmake", "inc", "src"):
        shutil.copytree(SOURCE / directory, source / directory)
    build = tmp_path / "build"
    compiler = os.environ.get("CC", "gcc")
    subprocess.run(
        [
            "cmake",
            "-G",
            "Ninja",
            "-S",
            str(source),
            "-B",
            str(build),
            f"-DCMAKE_C_COMPILER={compiler}",
            "-DCMAKE_BUILD_TYPE=Debug",
            "-DXXH3_BUILD_SHARED=OFF",
            "-DXXH3_BUILD_TESTS=OFF",
            "-DXXH3_BUILD_EXAMPLES=OFF",
            "-DXXH3_INSTALL=OFF",
            "-DXXH3_ENABLE_SIMD=OFF",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    result = Project(source, build)
    built(result)
    return result


def macros(header: str) -> dict[str, str]:
    """The value of each #define XXH3_VERSION_* of a header."""
    pattern = r"^#define (XXH3_VERSION_\w+) (.+)$"
    return dict(re.findall(pattern, header, re.MULTILINE))


def test_configuration_generates_the_header(project: Project) -> None:
    version = version_source.read()
    values = macros(project.header())
    assert values["XXH3_VERSION_MAJOR"] == f"({version.major}U)"
    assert values["XXH3_VERSION_MINOR"] == f"({version.minor}U)"
    assert values["XXH3_VERSION_PATCH"] == f"({version.patch}U)"
    assert values["XXH3_VERSION_STRING"] == f'"{version.text}"'
    assert re.search(r"@[A-Z0-9_]+@", project.header()) is None
    assert NO_WORK in built(project)


def test_new_version_regenerates_the_header(project: Project) -> None:
    project.set_version("7.8.9-rc.10")
    output = built(project)
    assert OBJECT in output
    values = macros(project.header())
    assert values["XXH3_VERSION_MAJOR"] == "(7U)"
    assert values["XXH3_VERSION_MINOR"] == "(8U)"
    assert values["XXH3_VERSION_PATCH"] == "(9U)"
    assert values["XXH3_VERSION_STRING"] == '"7.8.9-rc.10"'
    assert NO_WORK in built(project)


def test_deleted_header_is_regenerated(project: Project) -> None:
    original = project.header()
    (project.build / HEADER).unlink()
    output = built(project)
    assert "Generating libxxh3/xxh3_version.h" in output
    assert OBJECT in output
    assert project.header() == original
    assert NO_WORK in built(project)


def test_changed_template_regenerates_the_header(project: Project) -> None:
    path = project.source / TEMPLATE
    text = path.read_text(encoding="utf-8")
    marker = "/* A comment added to the template. */\n"
    path.write_text(
        text.replace("#endif", marker + "\n#endif", 1), encoding="utf-8"
    )
    output = built(project)
    assert OBJECT in output
    assert marker in project.header()
    assert NO_WORK in built(project)


def test_invalid_version_fails_the_build(project: Project) -> None:
    original = project.header()
    project.set_version("1.1.0-beta.1")
    result = project.build_all()
    assert result.returncode != 0
    assert "invalid version '1.1.0-beta.1'" in result.stdout + result.stderr
    assert project.header() == original
