# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_symbols.py.

Caller: ci/check_package.sh, with the installed libxxh3.so.X.Y.Z and
libxxh3.a. The nm and readelf used here are fakes that print the files
written next to each library, so no toolchain is needed.
"""

import os
import pathlib

import pytest

from tests.support import (
    VERSION_SCRIPT,
    Repo,
    create_repo,
    header_text,
    lines,
    version_source,
    write_program,
)

SOURCE = "cmake/Xxh3Version.cmake"

FAKE_NM = """\
import pathlib
import sys

log = pathlib.Path(sys.argv[0]).with_suffix(".log")
with log.open("a", encoding="utf-8") as stream:
    stream.write(" ".join(sys.argv[1:]) + "\\n")
library = pathlib.Path(sys.argv[-1])
table = ".dynsym" if "--dynamic" in sys.argv else ".symtab"
path = library.with_name(library.name + table)
if not path.exists():
    sys.exit("fake nm: no " + path.name)
sys.stdout.write(path.read_text(encoding="utf-8"))
"""

FAKE_READELF = """\
import pathlib
import sys

log = pathlib.Path(sys.argv[0]).with_suffix(".log")
with log.open("a", encoding="utf-8") as stream:
    stream.write(" ".join(sys.argv[1:]) + "\\n")
library = pathlib.Path(sys.argv[-1])
sys.stdout.write(
    library.with_name(library.name + ".dynamic").read_text(encoding="utf-8")
)
"""

SONAME = " 0x000000000000000e (SONAME)             Library soname: [{}]\n"
GOOD_DYNAMIC = (
    "Dynamic section at offset 0x2de0 contains 26 entries:\n"
    "  Tag        Type                         Name/Value\n"
    " 0x0000000000000001 (NEEDED)             Shared library: [libc.so.6]\n"
    + SONAME.format("libxxh3.so.1")
)
GOOD_DYNSYM = """\
LIBXXH3_1.0 A 0000000000000000 0000000000000000
_init T 0000000000001000 0000000000000000
xxh3_hash64@@LIBXXH3_1.0 T 0000000000001100 0000000000000040
xxh3_version_number@@LIBXXH3_1.0 T 0000000000001140 0000000000000008
"""
GOOD_SYMTAB = """\

libxxh3.a[xxh3.c.o]:
xxh3_hash64 T 0000000000000000 0000000000000040
xxh3_version_number T 0000000000000040 0000000000000008

libxxh3.a[scalar_xxh3.c.o]:
scalar_xxh3_accumulate T 0000000000000000 0000000000000100
__x86.get_pc_thunk.bx T 0000000000000100 0000000000000004
lonely
"""


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> Repo:
    return create_repo(
        tmp_path / "repo",
        {
            "inc/libxxh3/xxh3.h": header_text(),
            "src/libxxh3.map": VERSION_SCRIPT,
            SOURCE: version_source(),
        },
    )


@pytest.fixture
def fakes(tmp_path: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    binaries = tmp_path / "binaries"
    return (
        write_program(binaries / "fake-nm", FAKE_NM),
        write_program(binaries / "fake-readelf", FAKE_READELF),
    )


def shared(
    directory: pathlib.Path,
    dynsym: str = GOOD_DYNSYM,
    dynamic: str = GOOD_DYNAMIC,
    name: str = "libxxh3.so.1.0.0",
) -> pathlib.Path:
    library = directory / "lib" / name
    library.parent.mkdir(parents=True, exist_ok=True)
    library.write_bytes(b"")
    (library.parent / f"{name}.dynsym").write_text(dynsym, encoding="utf-8")
    (library.parent / f"{name}.dynamic").write_text(dynamic, encoding="utf-8")
    return library


def static(
    directory: pathlib.Path,
    symtab: str = GOOD_SYMTAB,
    name: str = "libxxh3.a",
) -> pathlib.Path:
    library = directory / "lib" / name
    library.parent.mkdir(parents=True, exist_ok=True)
    library.write_bytes(b"")
    (library.parent / f"{name}.symtab").write_text(symtab, encoding="utf-8")
    return library


def run(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    *libraries: pathlib.Path,
) -> tuple[int, list[str]]:
    nm, readelf = fakes
    result = repo.tool(
        "check_symbols.py",
        "--nm",
        str(nm),
        "--readelf",
        str(readelf),
        *(str(library) for library in libraries),
    )
    assert result.stdout == ""
    return result.returncode, lines(result.stderr)


def test_good_libraries(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    so = shared(tmp_path)
    a = static(tmp_path)
    assert run(repo, fakes, so, a) == (
        0,
        ["check_symbols: 2 API functions, 2 libraries, 0 problems"],
    )
    nm, readelf = fakes
    assert nm.with_suffix(".log").read_text(encoding="utf-8") == (
        f"--defined-only --extern-only --format=posix --dynamic {so}\n"
        f"--defined-only --extern-only --format=posix {a}\n"
    )
    assert readelf.with_suffix(".log").read_text(encoding="utf-8") == (
        f"--dynamic {so}\n"
    )


def test_libraries_are_required(repo: Repo) -> None:
    result = repo.tool("check_symbols.py")
    assert result.returncode == 2
    assert "the following arguments are required: libraries" in result.stderr


def test_header_and_version_script_must_agree(
    tmp_path: pathlib.Path, fakes: tuple[pathlib.Path, pathlib.Path]
) -> None:
    header = header_text().replace(
        "#endif", "void xxh3_extra(void);\n\n#endif"
    )
    script = VERSION_SCRIPT.replace(
        "xxh3_hash64;", "xxh3_hash64;\n        xxh3_gone;"
    )
    repo = create_repo(
        tmp_path / "repo",
        {
            "inc/libxxh3/xxh3.h": header,
            SOURCE: version_source(),
            "inc/libxxh3/xxh3_more.h": "int xxh3_more (int x);\n",
            "src/libxxh3.map": script,
        },
    )
    status, output = run(repo, fakes, static(tmp_path))
    assert status == 1
    assert output == [
        "check_symbols: libxxh3.map: xxh3_extra is declared but not exported",
        "check_symbols: libxxh3.map: xxh3_more is declared but not exported",
        "check_symbols: libxxh3.map: xxh3_gone is exported but not declared",
        "check_symbols: libxxh3.a: does not define xxh3_extra",
        "check_symbols: libxxh3.a: does not define xxh3_more",
        "check_symbols: 4 API functions, 1 libraries, 5 problems",
    ]


def test_shared_library_problems(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    dynsym = (
        "LIBXXH3_1.0 A 0 0\n"
        "xxh3_hash64@LIBXXH3_0.9 T 1100 40\n"
        "xxh3_private@@LIBXXH3_1.0 T 1200 10\n"
        "memcpy@GLIBC_2.14 U\n"
    )
    so = shared(tmp_path, dynsym, SONAME.format("libxxh3.so.2"))
    assert run(repo, fakes, so) == (
        1,
        [
            "check_symbols: libxxh3.so.1.0.0: exports memcpy, not in the API",
            (
                "check_symbols: libxxh3.so.1.0.0: exports xxh3_private, "
                "not in the API"
            ),
            (
                "check_symbols: libxxh3.so.1.0.0: does not export "
                "xxh3_version_number"
            ),
            (
                "check_symbols: libxxh3.so.1.0.0: xxh3_hash64 has version "
                "LIBXXH3_0.9, expected LIBXXH3_1.0"
            ),
            (
                "check_symbols: libxxh3.so.1.0.0: SONAME is libxxh3.so.2, "
                "expected libxxh3.so.1"
            ),
            "check_symbols: 2 API functions, 1 libraries, 5 problems",
        ],
    )


def test_unversioned_export_and_missing_soname(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    dynsym = "xxh3_hash64 T 1100 40\nxxh3_version_number@@LIBXXH3_1.0 T 1 1\n"
    so = shared(tmp_path, dynsym, "There is no dynamic section.\n")
    assert run(repo, fakes, so) == (
        1,
        [
            (
                "check_symbols: libxxh3.so.1.0.0: xxh3_hash64 has version "
                "none, expected LIBXXH3_1.0"
            ),
            (
                "check_symbols: libxxh3.so.1.0.0: SONAME is missing, "
                "expected libxxh3.so.1"
            ),
            "check_symbols: 2 API functions, 1 libraries, 2 problems",
        ],
    )


# A second node adds a function in version 1.1.
SCRIPT_1_1 = (
    VERSION_SCRIPT
    + """
LIBXXH3_1.1 {
    global:
        xxh3_version_string;
} LIBXXH3_1.0;
"""
)
HEADER_1_1 = header_text().replace(
    "#endif", "char const *xxh3_version_string(void);\n\n#endif"
)


@pytest.mark.parametrize(
    ("version", "problems"),
    [
        ("LIBXXH3_1.1", []),
        (
            "LIBXXH3_1.0",
            [
                (
                    "check_symbols: libxxh3.so.1.0.0: xxh3_version_string has "
                    "version LIBXXH3_1.0, expected LIBXXH3_1.1"
                )
            ],
        ),
    ],
)
def test_each_function_has_the_version_of_its_node(
    tmp_path: pathlib.Path,
    fakes: tuple[pathlib.Path, pathlib.Path],
    version: str,
    problems: list[str],
) -> None:
    repo = create_repo(
        tmp_path / "repo",
        {
            "inc/libxxh3/xxh3.h": HEADER_1_1,
            "src/libxxh3.map": SCRIPT_1_1,
            SOURCE: version_source("1.1.0"),
        },
    )
    dynsym = (
        GOOD_DYNSYM
        + "LIBXXH3_1.1 A 0000000000000000 0000000000000000\n"
        + f"xxh3_version_string@@{version} T 0000000000001150 08\n"
    )
    so = shared(tmp_path, dynsym)
    assert run(repo, fakes, so) == (
        1 if problems else 0,
        [
            *problems,
            (
                "check_symbols: 3 API functions, 1 libraries, "
                f"{len(problems)} problems"
            ),
        ],
    )


@pytest.mark.parametrize(
    ("script", "problem"),
    [
        (
            SCRIPT_1_1 + "LIBXXH3_1.2 {\n    global:\n        xxh3_hash64;\n"
            "} LIBXXH3_1.1;\n",
            "xxh3_hash64 is in both LIBXXH3_1.0 and LIBXXH3_1.2",
        ),
        (
            SCRIPT_1_1.replace("} LIBXXH3_1.0;", "} LIBXXH3_1.2;"),
            "LIBXXH3_1.1 inherits from LIBXXH3_1.2, not before it",
        ),
        (
            SCRIPT_1_1.replace("} LIBXXH3_1.0;", "};"),
            "LIBXXH3_1.1 inherits from no node",
        ),
    ],
)
def test_version_script_problems(
    tmp_path: pathlib.Path,
    fakes: tuple[pathlib.Path, pathlib.Path],
    script: str,
    problem: str,
) -> None:
    repo = create_repo(
        tmp_path / "repo",
        {
            "inc/libxxh3/xxh3.h": HEADER_1_1,
            "src/libxxh3.map": script,
            SOURCE: version_source("1.1.0"),
        },
    )
    status, output = run(repo, fakes, static(tmp_path))
    assert status == 1
    assert output[0] == f"check_symbols: libxxh3.map: {problem}"


def test_major_version_comes_from_the_version_source(
    tmp_path: pathlib.Path, fakes: tuple[pathlib.Path, pathlib.Path]
) -> None:
    repo = create_repo(
        tmp_path / "repo",
        {
            "inc/libxxh3/xxh3.h": header_text(),
            "src/libxxh3.map": VERSION_SCRIPT,
            SOURCE: version_source("2.0.0-rc.1"),
        },
    )
    so = shared(tmp_path, dynamic=SONAME.format("libxxh3.so.2"))
    assert run(repo, fakes, so)[0] == 0


@pytest.mark.parametrize(
    ("source", "problem"),
    [
        (None, f"{SOURCE} is missing"),
        (version_source("1.0"), f"{SOURCE}: invalid version '1.0'"),
    ],
)
def test_shared_library_needs_a_valid_version_source(
    tmp_path: pathlib.Path,
    fakes: tuple[pathlib.Path, pathlib.Path],
    source: str | None,
    problem: str,
) -> None:
    files = {
        "inc/libxxh3/xxh3.h": header_text(),
        "src/libxxh3.map": VERSION_SCRIPT,
    }
    if source is not None:
        files[SOURCE] = source
    repo = create_repo(tmp_path / "repo", files)
    assert run(repo, fakes, static(tmp_path))[0] == 0
    nm, readelf = fakes
    result = repo.tool(
        "check_symbols.py",
        "--nm",
        str(nm),
        "--readelf",
        str(readelf),
        str(shared(tmp_path)),
    )
    assert (result.returncode, result.stdout) == (1, "")
    assert lines(result.stderr) == [
        f"check_symbols: libxxh3.so.1.0.0: no SONAME to expect: {problem}",
        "check_symbols: 2 API functions, 1 libraries, 1 problems",
    ]


def test_static_library_problems(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    symtab = (
        "libxxh3.a[xxh3.c.o]:\n"
        "xxh3_hash64 T 0 40\n"
        "helper T 40 10\n"
        "_reserved T 50 10\n"
        "avx2_xxh3_accumulate T 60 10\n"
        "XXH3_upper T 70 10\n"
    )
    a = static(tmp_path, symtab, "libxxh3_static.a")
    assert run(repo, fakes, a) == (
        1,
        [
            (
                "check_symbols: libxxh3_static.a: does not define "
                "xxh3_version_number"
            ),
            (
                "check_symbols: libxxh3_static.a: external name XXH3_upper "
                "lacks a libxxh3 prefix"
            ),
            (
                "check_symbols: libxxh3_static.a: external name helper lacks "
                "a libxxh3 prefix"
            ),
            "check_symbols: 2 API functions, 1 libraries, 3 problems",
        ],
    )


def test_neither_static_nor_shared(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    other = tmp_path / "lib" / "libxxh3.dylib"
    assert run(repo, fakes, other, static(tmp_path)) == (
        1,
        [
            f"check_symbols: {other}: neither .a nor .so",
            "check_symbols: 2 API functions, 2 libraries, 1 problems",
        ],
    )


def test_unversioned_shared_name_is_shared(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    so = shared(tmp_path, name="libxxh3.so")
    assert run(repo, fakes, so)[0] == 0


def test_nm_failure(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    missing = tmp_path / "lib" / "libxxh3.a"
    status, output = run(repo, fakes, missing)
    assert status == 1
    assert "subprocess.CalledProcessError" in "\n".join(output)


def path_of(*directories: pathlib.Path) -> dict[str, str]:
    return {
        **os.environ,
        "PATH": os.pathsep.join(str(directory) for directory in directories),
    }


def test_tools_must_be_on_the_path(repo: Repo, tmp_path: pathlib.Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    result = repo.tool(
        "check_symbols.py", str(static(tmp_path)), env=path_of(empty)
    )
    assert result.returncode == 1
    assert result.stderr == "check_symbols: neither llvm-nm nor nm found\n"


def test_readelf_must_be_on_the_path(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    binaries = tmp_path / "path"
    write_program(binaries / "nm", FAKE_NM)
    result = repo.tool(
        "check_symbols.py", str(static(tmp_path)), env=path_of(binaries)
    )
    assert result.returncode == 1
    assert result.stderr == (
        "check_symbols: neither llvm-readelf nor readelf found\n"
    )


@pytest.mark.parametrize(
    ("installed", "used"),
    [
        (
            ("llvm-nm", "nm", "llvm-readelf", "readelf"),
            ("llvm-nm", "llvm-readelf"),
        ),
        (("nm", "readelf"), ("nm", "readelf")),
        (("nm", "llvm-readelf"), ("nm", "llvm-readelf")),
    ],
)
def test_llvm_tools_are_preferred(
    repo: Repo,
    tmp_path: pathlib.Path,
    installed: tuple[str, ...],
    used: tuple[str, str],
) -> None:
    binaries = tmp_path / "path"
    for name in installed:
        source = FAKE_READELF if name.endswith("readelf") else FAKE_NM
        write_program(binaries / name, source)
    result = repo.tool(
        "check_symbols.py",
        str(shared(tmp_path)),
        str(static(tmp_path)),
        env=path_of(binaries),
    )
    assert result.returncode == 0
    logs = sorted(path.stem for path in binaries.glob("*.log"))
    assert logs == sorted(used)


def test_given_tools_override_the_path(
    repo: Repo,
    fakes: tuple[pathlib.Path, pathlib.Path],
    tmp_path: pathlib.Path,
) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    nm, readelf = fakes
    result = repo.tool(
        "check_symbols.py",
        f"--nm={nm}",
        f"--readelf={readelf}",
        str(shared(tmp_path)),
        env=path_of(empty),
    )
    assert result.returncode == 0
