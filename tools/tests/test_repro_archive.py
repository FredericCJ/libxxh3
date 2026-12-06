# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/repro_archive.py.

The archives that CPack writes differ from one build to the next in their
member times, owners, directory modes and gzip header. These tests build
such differences on purpose, and check that the canonical form removes
them and only them.
"""

import gzip
import io
import os
import pathlib
import subprocess
import sys
import tarfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "tools" / "repro_archive.py"
EPOCH = 1765000000
CONTENT = {
    "pkg/include/a.h": (b"/* a */\n", 0o644),
    "pkg/lib/libx.so.1.0.0": (b"\x7fELF fake library\n", 0o755),
    "pkg/share/doc/README": (b"read me\n", 0o664),
}
LINKS = {"pkg/lib/libx.so.1": "libx.so.1.0.0", "pkg/lib/libx.so": "libx.so.1"}
DIRECTORIES = [
    "pkg/include",
    "pkg/lib",
    "pkg/share",
    "pkg/share/doc",
]


def run(
    *arguments: str, environment: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin")}
    return subprocess.run(
        [sys.executable, str(SCRIPT), *arguments],
        env=env | (environment or {}),
        capture_output=True,
        text=True,
        check=False,
    )


def build_archive(
    path: pathlib.Path,
    *,
    mtime: int,
    owner: int,
    directory_mode: int,
    reverse: bool = False,
) -> pathlib.Path:
    """Write the test content as a build would, with its own metadata."""
    names = sorted([*DIRECTORIES, *CONTENT, *LINKS], reverse=reverse)
    with (
        path.open("wb") as raw,
        gzip.GzipFile(
            filename=path.name, mode="wb", fileobj=raw, mtime=mtime
        ) as compressed,
        tarfile.open(fileobj=compressed, mode="w") as archive,
    ):
        for name in names:
            info = tarfile.TarInfo(name)
            info.mtime = mtime
            info.uid = info.gid = owner
            info.uname = info.gname = f"user{owner}"
            if name in CONTENT:
                data, mode = CONTENT[name]
                info.size = len(data)
                info.mode = mode
                archive.addfile(info, io.BytesIO(data))
            elif name in LINKS:
                info.type = tarfile.SYMTYPE
                info.linkname = LINKS[name]
                archive.addfile(info)
            else:
                info.type = tarfile.DIRTYPE
                info.mode = directory_mode
                archive.addfile(info)
    return path


def build_tree(path: pathlib.Path, directory_mode: int) -> pathlib.Path:
    """Write the test content under PATH, without its "pkg" root."""
    for name, (data, mode) in CONTENT.items():
        target = path / name.removeprefix("pkg/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        target.chmod(mode)
    for name, link in LINKS.items():
        (path / name.removeprefix("pkg/")).symlink_to(link)
    for directory in DIRECTORIES:
        (path / directory.removeprefix("pkg/")).chmod(directory_mode)
    return path


def members(path: pathlib.Path) -> list[tarfile.TarInfo]:
    with tarfile.open(path, "r:gz") as archive:
        return archive.getmembers()


def test_builds_that_differ_in_metadata_give_the_same_bytes(
    tmp_path: pathlib.Path,
) -> None:
    first = build_archive(
        tmp_path / "first.tar.gz", mtime=1, owner=0, directory_mode=0o755
    )
    second = build_archive(
        tmp_path / "second.tar.gz",
        mtime=2_000_000_000,
        owner=1000,
        directory_mode=0o775,
        reverse=True,
    )
    assert first.read_bytes() != second.read_bytes()
    done = run("normalize", "--mtime", str(EPOCH), str(first), str(second))
    assert done.returncode == 0, done.stderr
    assert first.read_bytes() == second.read_bytes()


def test_the_canonical_form(tmp_path: pathlib.Path) -> None:
    path = build_archive(
        tmp_path / "a.tar.gz", mtime=7, owner=1000, directory_mode=0o700
    )
    assert run("normalize", "--mtime", str(EPOCH), str(path)).returncode == 0
    found = members(path)
    names = [info.name for info in found]
    assert names == sorted(names, key=str.encode)
    assert set(names) == {*DIRECTORIES, *CONTENT, *LINKS}
    for info in found:
        assert (info.uid, info.gid, info.uname, info.gname) == (0, 0, "", "")
        assert info.mtime == EPOCH
        if info.isdir():
            assert info.mode == 0o755
        elif info.issym():
            assert (info.mode, info.linkname) == (0o777, LINKS[info.name])
        else:
            _, mode = CONTENT[info.name]
            assert info.mode == (0o755 if mode & 0o111 else 0o644)
    header = path.read_bytes()[:10]
    assert header[3] == 0  # no file name in the gzip header
    assert header[4:8] == b"\0\0\0\0"  # no time either


def test_content_is_kept(tmp_path: pathlib.Path) -> None:
    path = build_archive(
        tmp_path / "a.tar.gz", mtime=7, owner=0, directory_mode=0o755
    )
    assert run("normalize", "--mtime", str(EPOCH), str(path)).returncode == 0
    with tarfile.open(path, "r:gz") as archive:
        for name, (data, _) in CONTENT.items():
            stream = archive.extractfile(name)
            assert stream is not None
            assert stream.read() == data


def test_normalize_is_idempotent(tmp_path: pathlib.Path) -> None:
    path = build_archive(
        tmp_path / "a.tar.gz", mtime=7, owner=0, directory_mode=0o755
    )
    assert run("normalize", "--mtime", str(EPOCH), str(path)).returncode == 0
    once = path.read_bytes()
    assert run("normalize", "--mtime", str(EPOCH), str(path)).returncode == 0
    assert path.read_bytes() == once


def test_pack_gives_the_normalized_archive(tmp_path: pathlib.Path) -> None:
    built = build_archive(
        tmp_path / "built.tar.gz", mtime=7, owner=0, directory_mode=0o755
    )
    assert run("normalize", "--mtime", str(EPOCH), str(built)).returncode == 0
    tree = build_tree(tmp_path / "tree", 0o700)
    packed = tmp_path / "packed.tar.gz"
    done = run(
        "pack",
        "--mtime",
        str(EPOCH),
        "--root",
        "pkg",
        "--output",
        str(packed),
        str(tree),
    )
    assert done.returncode == 0, done.stderr
    names = [info.name for info in members(packed)]
    assert names[0] == "pkg"
    assert packed.read_bytes() != built.read_bytes()  # the root entry
    assert names[1:] == [info.name for info in members(built)]


def test_the_time_comes_from_source_date_epoch(tmp_path: pathlib.Path) -> None:
    path = build_archive(
        tmp_path / "a.tar.gz", mtime=7, owner=0, directory_mode=0o755
    )
    done = run(
        "normalize", str(path), environment={"SOURCE_DATE_EPOCH": "12345"}
    )
    assert done.returncode == 0, done.stderr
    assert {info.mtime for info in members(path)} == {12345}


@pytest.mark.parametrize(
    ("environment", "message"),
    [
        ({}, "no time: give --mtime or set SOURCE_DATE_EPOCH"),
        ({"SOURCE_DATE_EPOCH": "yesterday"}, "is not a number"),
    ],
    ids=["missing", "malformed"],
)
def test_a_time_is_required(
    tmp_path: pathlib.Path, environment: dict[str, str], message: str
) -> None:
    path = build_archive(
        tmp_path / "a.tar.gz", mtime=7, owner=0, directory_mode=0o755
    )
    before = path.read_bytes()
    done = run("normalize", str(path), environment=environment)
    assert done.returncode == 1
    assert message in done.stderr
    assert path.read_bytes() == before


def unusual_archive(path: pathlib.Path, info: tarfile.TarInfo) -> None:
    with tarfile.open(path, "w:gz") as archive:
        archive.addfile(info, io.BytesIO(b"x") if info.size else None)


@pytest.mark.parametrize(
    ("name", "kind", "message"),
    [
        ("/etc/passwd", tarfile.REGTYPE, "unsafe member name"),
        ("pkg/../../escape", tarfile.REGTYPE, "unsafe member name"),
        ("pkg/hard", tarfile.LNKTYPE, "is not a file, a directory"),
        ("pkg/fifo", tarfile.FIFOTYPE, "is not a file, a directory"),
    ],
    ids=["absolute", "parent", "hard-link", "fifo"],
)
def test_rejects_unexpected_members(
    tmp_path: pathlib.Path, name: str, kind: bytes, message: str
) -> None:
    info = tarfile.TarInfo(name)
    info.type = kind
    if kind == tarfile.REGTYPE:
        info.size = 1
    elif kind == tarfile.LNKTYPE:
        info.linkname = "pkg/a"
    path = tmp_path / "odd.tar.gz"
    unusual_archive(path, info)
    before = path.read_bytes()
    done = run("normalize", "--mtime", str(EPOCH), str(path))
    assert done.returncode == 1
    assert message in done.stderr
    assert path.read_bytes() == before


def test_rejects_duplicate_members(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "twice.tar.gz"
    with tarfile.open(path, "w:gz") as archive:
        for data in (b"one", b"two"):
            info = tarfile.TarInfo("pkg/a")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    done = run("normalize", "--mtime", str(EPOCH), str(path))
    assert done.returncode == 1
    assert "duplicate members: pkg/a" in done.stderr


def test_rejects_a_file_that_is_not_an_archive(tmp_path: pathlib.Path) -> None:
    path = tmp_path / "plain.tar.gz"
    path.write_bytes(b"not gzip")
    done = run("normalize", "--mtime", str(EPOCH), str(path))
    assert done.returncode == 1
    assert str(path) in done.stderr


def test_pack_rejects_a_missing_directory(tmp_path: pathlib.Path) -> None:
    done = run(
        "pack",
        "--mtime",
        str(EPOCH),
        "--root",
        "pkg",
        "--output",
        str(tmp_path / "out.tar.gz"),
        str(tmp_path / "missing"),
    )
    assert done.returncode == 1
    assert "not a directory" in done.stderr
    assert not (tmp_path / "out.tar.gz").exists()


@pytest.mark.parametrize("mtime", ["-1", "1.5", "now"])
def test_rejects_a_malformed_time(tmp_path: pathlib.Path, mtime: str) -> None:
    done = run("normalize", "--mtime", mtime, str(tmp_path / "a.tar.gz"))
    assert done.returncode == 2
    assert "not a number of seconds" in done.stderr
