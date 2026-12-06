# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/run_cppcheck.py.

Caller: the CI lint job, python3 tools/run_cppcheck.py build/PRESET. The
compiler and cppcheck are fakes: the compiler prints predefined macros,
and cppcheck records what it is given and reports what FAKE_CPPCHECK
asks for. Neither cppcheck nor a C compiler is needed.
"""

import json
import os
import pathlib
from typing import TypedDict

import pytest

import run_cppcheck
from tests.support import Repo, write_program

FAKE_CC = """\
import pathlib
import sys

log = pathlib.Path(sys.argv[0]).with_suffix(".log")
with log.open("a", encoding="utf-8") as stream:
    stream.write(" ".join(sys.argv[1:]) + "\\n")
print("#define __CHAR_BIT__ 8")
print("#define __STDC_VERSION__ 202311L")
print("#define __BITINT_MAXWIDTH__ 65535")
print("#define __has_include(x) __has_include(x)")
print("#define __EMPTY__")
print("#define __VERSION__ \\"15.1 (fake)\\"")
if "-mavx2" in sys.argv:
    print("#define __AVX2__ 1")
if "--target=aarch64-linux-gnu" in sys.argv:
    print("#define __aarch64__ 1")
    print("#define __CHAR_BIT__ 8")
"""

FAKE_CPPCHECK = """\
import json
import os
import pathlib
import sys

options = dict(
    argument.split("=", 1) for argument in sys.argv[1:] if "=" in argument
)
record = {
    "argv": sys.argv[1:],
    "project": json.loads(
        pathlib.Path(options["--project"]).read_text(encoding="utf-8")
    ),
    "include": pathlib.Path(options["--include"]).read_text(encoding="utf-8"),
    "cache": pathlib.Path(options["--cppcheck-build-dir"]).is_dir(),
}
with open(os.environ["FAKE_CPPCHECK_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(record) + "\\n")
mode = os.environ.get("FAKE_CPPCHECK", "clean")
name = pathlib.Path(options["--project"]).stem
if mode == "fail":
    print("cppcheck: error: something went wrong")
    sys.exit(1)
if mode == "fail-loudly":
    print("cppcheck: failed", file=sys.stderr)
    sys.exit(1)
if mode == "fail-both":
    print("cppcheck: checking a.c")
    print("cppcheck: failed", file=sys.stderr)
    sys.exit(1)
if mode == "no-report":
    sys.exit(0)
if "--output-file" in options:
    results = [{"ruleId": "x"}] * (2 if mode == "findings" else 0)
    pathlib.Path(options["--output-file"]).write_text(
        json.dumps({"runs": [{"results": results}, {}]}), encoding="utf-8"
    )
elif mode == "findings":
    print(f"src/a.c:1:1: style: {name}A: first", file=sys.stderr)
    print("", file=sys.stderr)
    print(f"src/a.c:2:1: style: {name}B: second", file=sys.stderr)
"""


class Record(TypedDict):
    """One call of the fake cppcheck."""

    argv: list[str]
    project: list[dict[str, object]]
    include: str
    cache: bool


@pytest.fixture
def bench(
    repo: Repo, tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> pathlib.Path:
    """Put the fake cppcheck on the PATH; return the fake compiler."""
    binaries = tmp_path / "toolchain"
    write_program(binaries / "cppcheck", FAKE_CPPCHECK)
    monkeypatch.setenv("FAKE_CPPCHECK_LOG", str(tmp_path / "cppcheck.log"))
    monkeypatch.setenv("PATH", f"{binaries}{os.pathsep}{os.environ['PATH']}")
    del repo
    return write_program(binaries / "cc", FAKE_CC)


def database(repo: Repo, compiler: pathlib.Path) -> list[dict[str, object]]:
    """A compilation database like the one CMake writes."""
    build = repo.path / "build"
    cc = str(compiler)
    return [
        {
            "directory": str(build),
            "file": "../src/xxh3.c",
            "arguments": [cc, "-DXXH3_TEST_FORCE_BACKEND=2", "-c", "x.c"],
        },
        {
            "directory": str(build),
            "file": str(repo.path / "src" / "xxh3.c"),
            "arguments": [cc, "-O2", "-c", "../src/xxh3.c"],
        },
        {
            "directory": str(build),
            "file": str(repo.path / "src" / "x86" / "avx2_xxh3.c"),
            "command": f"{cc} -mavx2 -DNAME='\"a b\"' -c avx2_xxh3.c",
        },
        {
            "directory": str(build),
            "file": str(repo.path / "test" / "api_main.c"),
            "command": f"{cc} -c api_main.c",
        },
        {
            "directory": str(build),
            "file": str(repo.path / "tools" / "helper.c"),
            "arguments": [cc, "-c", "helper.c"],
        },
        {
            "directory": "/",
            "file": "/usr/src/elsewhere.c",
            "arguments": [cc, "-c", "elsewhere.c"],
        },
    ]


def configure(repo: Repo, entries: list[dict[str, object]]) -> pathlib.Path:
    build = repo.path / "build"
    build.mkdir(exist_ok=True)
    (build / "compile_commands.json").write_text(
        json.dumps(entries), encoding="utf-8"
    )
    return build


def calls(tmp_path: pathlib.Path) -> list[Record]:
    log = tmp_path / "cppcheck.log"
    if not log.exists():
        return []
    return [
        json.loads(line)
        for line in log.read_text(encoding="utf-8").splitlines()
    ]


def test_library_and_programs(
    repo: Repo, bench: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    build = configure(repo, database(repo, bench))
    result = repo.tool("run_cppcheck.py", str(build), "--jobs", "3")
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == (
        "library: 2 files, 0 findings\nprograms: 1 files, 0 findings\n"
    )
    library, programs = calls(tmp_path)
    work = pathlib.Path(library["argv"][0].split("=", 1)[1]).parent
    suppressions = (
        repo.path / "tools" / "analysis" / "cppcheck_suppressions.txt"
    )
    assert library["argv"] == [
        f"--project={work / 'library.json'}",
        f"--include={work / 'predefined.h'}",
        "--std=c23",
        "--std=c++17",
        "--enable=warning,style,performance,portability",
        "--inconclusive",
        "--check-level=exhaustive",
        "--inline-suppr",
        f"--suppressions-list={suppressions}",
        f"--suppress=*:{work / 'predefined.h'}",
        f"--cppcheck-build-dir={work / 'library-cache'}",
        "-j3",
        "--quiet",
        "--addon=misra",
        f"--template={run_cppcheck.TEMPLATE}",
    ]
    assert library["cache"]
    assert library["include"] == (
        "#define __CHAR_BIT__ 8\n"
        "#define __STDC_VERSION__ 202311L\n"
        "#define __BITINT_MAXWIDTH__ 65535\n"
        "#define __EMPTY__ \n"
        '#define __VERSION__ "15.1 (fake)"\n'
        "#define CHAR_BIT __CHAR_BIT__\n"
        "#define BITINT_MAXWIDTH __BITINT_MAXWIDTH__\n"
    )
    cc = str(bench)
    assert library["project"] == [
        {
            "directory": str(repo.path / "build"),
            "file": str(repo.path / "src" / "xxh3.c"),
            "arguments": [cc, "-O2", "-c", "../src/xxh3.c"],
        },
        {
            "directory": str(repo.path / "build"),
            "file": str(repo.path / "src" / "x86" / "avx2_xxh3.c"),
            "arguments": [
                cc,
                "-mavx2",
                '-DNAME="a b"',
                "-c",
                "avx2_xxh3.c",
                "-D__AVX2__=1",
            ],
        },
    ]
    assert programs["argv"][0] == f"--project={work / 'programs.json'}"
    assert "--addon=misra" not in programs["argv"]
    assert (
        f"--cppcheck-build-dir={work / 'programs-cache'}" in (programs["argv"])
    )
    assert programs["project"] == [
        {
            "directory": str(repo.path / "build"),
            "file": str(repo.path / "test" / "api_main.c"),
            "command": f"{cc} -c api_main.c",
        }
    ]
    assert not work.exists()
    assert bench.with_suffix(".log").read_text(encoding="utf-8") == (
        "-std=c23 -dM -E -x c /dev/null\n"
        "-mavx2 -std=c23 -dM -E -x c /dev/null\n"
    )


def test_text_findings(
    repo: Repo,
    bench: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "findings")
    build = configure(repo, database(repo, bench))
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.returncode == 1
    assert result.stdout == (
        "library: 2 files, 2 findings\nprograms: 1 files, 2 findings\n"
    )
    assert result.stderr == (
        "src/a.c:1:1: style: libraryA: first\n\n"
        "src/a.c:2:1: style: libraryB: second\n"
        "src/a.c:1:1: style: programsA: first\n\n"
        "src/a.c:2:1: style: programsB: second\n"
    )


def test_cppcheck_failure_without_findings(
    repo: Repo,
    bench: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "fail")
    build = configure(repo, database(repo, bench))
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.returncode == 1
    assert result.stdout == (
        "library: 2 files, 1 findings\nprograms: 1 files, 1 findings\n"
    )
    assert result.stderr == "cppcheck: error: something went wrong\n" * 2


def test_cppcheck_failure_with_messages(
    repo: Repo,
    bench: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "fail-loudly")
    build = configure(repo, database(repo, bench))
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.returncode == 1
    assert result.stdout == (
        "library: 2 files, 1 findings\nprograms: 1 files, 1 findings\n"
    )
    assert result.stderr == "cppcheck: failed\n" * 2


def test_cppcheck_failure_without_sarif_report(
    repo: Repo,
    bench: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "fail")
    build = configure(repo, database(repo, bench))
    result = repo.tool(
        "run_cppcheck.py", str(build), "--sarif", str(tmp_path / "r.sarif")
    )
    assert result.returncode == 1
    assert result.stdout == (
        "library: 2 files, 1 findings\nprograms: 1 files, 1 findings\n"
    )
    assert result.stderr == "cppcheck: error: something went wrong\n" * 2


def test_cppcheck_success_without_sarif_report(
    repo: Repo,
    bench: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "no-report")
    build = configure(repo, database(repo, bench))
    result = repo.tool(
        "run_cppcheck.py", str(build), "--sarif", str(tmp_path / "r.sarif")
    )
    assert result.returncode == 1
    assert result.stdout == (
        "library: 2 files, 1 findings\nprograms: 1 files, 1 findings\n"
    )


def test_cppcheck_failure_keeps_both_outputs(
    repo: Repo,
    bench: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FAKE_CPPCHECK", "fail-both")
    build = configure(repo, database(repo, bench))
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.returncode == 1
    assert result.stderr == ("cppcheck: failed\ncppcheck: checking a.c\n" * 2)


def test_sarif_reports(
    repo: Repo,
    bench: pathlib.Path,
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    build = configure(repo, database(repo, bench))
    reports = tmp_path / "reports"
    reports.mkdir()
    result = repo.tool(
        "run_cppcheck.py",
        str(build),
        "--sarif",
        "reports/cppcheck.sarif",
        cwd=tmp_path,
    )
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == (
        "library: 2 files, 0 findings\nprograms: 1 files, 0 findings\n"
    )
    library, programs = calls(tmp_path)
    assert library["argv"][-2:] == [
        "--output-format=sarif",
        f"--output-file={reports / 'cppcheck-library.sarif'}",
    ]
    assert programs["argv"][-1] == (
        f"--output-file={reports / 'cppcheck-programs.sarif'}"
    )
    assert not any(
        argument.startswith("--template") for argument in library["argv"]
    )
    monkeypatch.setenv("FAKE_CPPCHECK", "findings")
    result = repo.tool(
        "run_cppcheck.py", str(build), "--sarif", str(reports / "x.json")
    )
    assert (result.returncode, result.stderr) == (1, "")
    assert result.stdout == (
        "library: 2 files, 2 findings\nprograms: 1 files, 2 findings\n"
    )
    assert (reports / "x-library.sarif").is_file()


def test_library_only(
    repo: Repo, bench: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    entries = database(repo, bench)[:3]
    build = configure(repo, entries)
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.returncode == 0
    assert result.stdout == "library: 2 files, 0 findings\n"
    assert len(calls(tmp_path)) == 1


def test_forced_entry_kept_when_alone(
    repo: Repo, bench: pathlib.Path, tmp_path: pathlib.Path
) -> None:
    build = configure(repo, database(repo, bench)[:1])
    result = repo.tool("run_cppcheck.py", str(build))
    assert result.stdout == "library: 1 files, 0 findings\n"
    (library,) = calls(tmp_path)
    assert library["project"] == [
        {
            "directory": str(repo.path / "build"),
            "file": str(repo.path / "src" / "xxh3.c"),
            "arguments": [
                str(bench),
                "-DXXH3_TEST_FORCE_BACKEND=2",
                "-c",
                "x.c",
            ],
        }
    ]


def test_missing_database(repo: Repo, tmp_path: pathlib.Path) -> None:
    result = repo.tool("run_cppcheck.py", str(tmp_path))
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.startswith("usage: run_cppcheck.py")
    assert result.stderr.endswith(
        f"error: {tmp_path / 'compile_commands.json'} not found: "
        "configure with CMAKE_EXPORT_COMPILE_COMMANDS=ON\n"
    )


def test_database_without_library_sources(
    repo: Repo, bench: pathlib.Path
) -> None:
    build = configure(repo, database(repo, bench)[3:])
    result = repo.tool("run_cppcheck.py", str(build))
    assert (result.returncode, result.stdout) == (2, "")
    assert result.stderr.endswith(
        "error: no library source in the compilation database\n"
    )


def test_build_dir_is_required(repo: Repo) -> None:
    result = repo.tool("run_cppcheck.py")
    assert result.returncode == 2
    assert "the following arguments are required: build_dir" in result.stderr


def test_jobs_must_be_a_number(repo: Repo, tmp_path: pathlib.Path) -> None:
    result = repo.tool("run_cppcheck.py", str(tmp_path), "--jobs", "many")
    assert result.returncode == 2
    assert "argument --jobs: invalid int value: 'many'" in result.stderr


# Parsing helpers.


def test_arguments_of() -> None:
    arguments = ["cc", "-c", "a.c"]
    entry: run_cppcheck.Command = {"arguments": arguments, "command": "x"}
    assert run_cppcheck.arguments_of(entry) == arguments
    assert run_cppcheck.arguments_of(entry) is not arguments
    assert run_cppcheck.arguments_of(
        {"command": "cc -DX='\"a b\"' -c 'my file.c'"}
    ) == ["cc", '-DX="a b"', "-c", "my file.c"]


def test_machine_options() -> None:
    assert run_cppcheck.machine_options(
        [
            "-mavx2",
            "--target=aarch64-linux-gnu",
            "-march=armv8-a+sve2",
            "-MD",
            "-O2",
            "-mno-red-zone",
        ]
    ) == ("--target=aarch64-linux-gnu", "-march=armv8-a+sve2", "-mno-red-zone")


def test_area_of() -> None:
    root = run_cppcheck.ROOT
    assert run_cppcheck.area_of(str(root / "src" / "x86" / "a.c")) == "src"
    assert run_cppcheck.area_of(str(root / "test" / "a.c")) == "test"
    assert run_cppcheck.area_of(str(root)) is None
    assert run_cppcheck.area_of("/nowhere/a.c") is None


def test_select_entries_prefers_unforced() -> None:
    forced = ["cc", "-DXXH3_TEST_FORCE_BACKEND=1", "-c", "a.c"]
    plain = ["cc", "-c", "a.c"]
    other = ["cc", "-DXXH3_TEST_FORCE_BACKEND=3", "-c", "b.c"]
    entries = run_cppcheck.select_entries(
        [
            {"directory": "/w/build", "file": "../a.c", "arguments": forced},
            {"directory": "/w/build", "file": "/w/b.c", "arguments": other},
            {"directory": "/w", "file": "a.c", "arguments": plain},
            {"directory": "/w", "file": "a.c", "arguments": forced},
        ]
    )
    assert entries == [
        {"directory": "/w", "file": "/w/a.c", "arguments": plain},
        {"directory": "/w/build", "file": "/w/b.c", "arguments": other},
    ]


def test_compiler_macros_are_cached(tmp_path: pathlib.Path) -> None:
    compiler = write_program(tmp_path / "cc", FAKE_CC)
    cache: dict[tuple[str, ...], dict[str, str]] = {}
    first = run_cppcheck.compiler_macros(
        [str(compiler), "-O2", "--target=aarch64-linux-gnu"], cache
    )
    again = run_cppcheck.compiler_macros(
        [str(compiler), "-O3", "--target=aarch64-linux-gnu", "-c"], cache
    )
    assert again is first
    assert first == {
        "__CHAR_BIT__": "8",
        "__STDC_VERSION__": "202311L",
        "__BITINT_MAXWIDTH__": "65535",
        "__EMPTY__": "",
        "__VERSION__": '"15.1 (fake)"',
        "__aarch64__": "1",
    }
    assert list(cache) == [(str(compiler), "--target=aarch64-linux-gnu")]
    assert compiler.with_suffix(".log").read_text(encoding="utf-8") == (
        "--target=aarch64-linux-gnu -std=c23 -dM -E -x c /dev/null\n"
    )
