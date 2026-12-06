# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of docs_site.py: build records, release tags, site assembly."""

import io
import json
import pathlib
import subprocess
import sys
import tarfile

import pytest

import docs_site
from tests.test_check_dist import COMMIT, docs_members, write_archive

TOOL = pathlib.Path(docs_site.__file__)
OTHER = "fedcba9876543210fedcba9876543210fedcba98"
RUN = "https://github.com/FredericCJ/libxxh3/actions/runs/7/attempts/1"


def tool(*arguments: str, stdin: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOL), *arguments],
        input=stdin,
        capture_output=True,
        text=True,
        check=False,
    )


def docs_archive(directory: pathlib.Path, version: str) -> pathlib.Path:
    """Write the documentation archive of a release."""
    path = directory / f"libxxh3-{version}-docs-html.tar.gz"
    write_archive(path, f"libxxh3-{version}-docs-html", docs_members(version))
    return path


def dev_html(directory: pathlib.Path, commit: str = COMMIT) -> pathlib.Path:
    """Write the HTML of main, with its build record."""
    (directory / "search").mkdir(parents=True)
    (directory / "index.html").write_text("dev\n", encoding="utf-8")
    (directory / "search" / "search.js").write_text("//\n", encoding="utf-8")
    done = tool(
        "build-info",
        "--commit",
        commit,
        "--run",
        RUN,
        "1.1.0",
        str(directory / "build-info.json"),
    )
    assert done.returncode == 0, done.stderr
    return directory


def assemble(
    tmp_path: pathlib.Path, *releases: pathlib.Path, commit: str = COMMIT
) -> subprocess.CompletedProcess[str]:
    arguments = [f"--release={path}" for path in releases]
    return tool(
        "assemble",
        "--commit",
        commit,
        "--dev",
        str(tmp_path / "dev"),
        *arguments,
        str(tmp_path / "site"),
    )


def test_the_build_record(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    record = json.loads((tmp_path / "dev" / "build-info.json").read_text())
    assert record == {"commit": COMMIT, "run": RUN, "version": "1.1.0"}
    done = tool("build-info", "--commit", COMMIT, "1.1.0", str(tmp_path / "b"))
    assert json.loads((tmp_path / "b").read_text()) == {
        "commit": COMMIT,
        "version": "1.1.0",
    }
    assert done.stdout == f"docs_site: {tmp_path / 'b'}: 1.1.0 at {COMMIT}\n"


@pytest.mark.parametrize(
    "arguments",
    [
        ("build-info", "--commit", "main", "1.1.0", "file"),
        ("assemble", "--commit", COMMIT[:12], "--dev", "d", "site"),
    ],
)
def test_a_commit_is_a_full_sha(arguments: tuple[str, ...]) -> None:
    done = tool(*arguments)
    assert done.returncode == 2
    assert "not a commit" in done.stderr


def test_a_build_record_needs_a_version(tmp_path: pathlib.Path) -> None:
    done = tool("build-info", "--commit", COMMIT, "1.1", str(tmp_path / "b"))
    assert (done.returncode, done.stderr) == (
        1,
        "docs_site: not a version: 1.1\n",
    )


def test_the_published_tags() -> None:
    pages = [
        [
            {"tag_name": "v1.0.0", "draft": False},
            {"tag_name": "v1.1.0", "draft": True},
            {"tag_name": "nightly", "draft": False},
            {"tag_name": "1.2.0", "draft": False},
            {"tag_name": "v1.1.0-rc.01", "draft": False},
        ],
        [
            {"tag_name": "v1.1.0-rc.1", "draft": False},
            {"tag_name": "v1.1.0-rc.10", "draft": False},
            {"tag_name": "v1.1.0-rc.2"},
        ],
    ]
    done = tool("tags", stdin=json.dumps(pages))
    assert done.returncode == 0, done.stderr
    assert done.stdout.split() == ["v1.1.0-rc.10", "v1.1.0-rc.1", "v1.0.0"]


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ('{"tag_name": "v1.0.0"}', "not a list of pages of releases"),
        ('[[{"name": "v1.0.0"}]]', "not a release: {'name': 'v1.0.0'}"),
        ("[[", "Expecting value"),
    ],
)
def test_a_listing_that_is_not_releases(text: str, problem: str) -> None:
    done = tool("tags", stdin=text)
    assert done.returncode == 1
    assert problem in done.stderr


def test_a_site_with_releases(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    archives = [
        docs_archive(tmp_path, version)
        for version in ("1.0.0", "1.1.0-rc.1", "1.1.0", "1.2.0-rc.1")
    ]
    done = assemble(tmp_path, *archives)
    assert done.returncode == 0, done.stderr
    assert done.stdout == (
        f"docs_site: dev at {COMMIT[:12]}, 4 releases, stable 1.1.0\n"
    )
    site = tmp_path / "site"
    assert sorted(p.name for p in site.iterdir()) == [
        ".nojekyll",
        "dev",
        "index.html",
        "stable",
        "v1.0.0",
        "v1.1.0",
        "v1.1.0-rc.1",
        "v1.2.0-rc.1",
        "versions.html",
        "versions.json",
    ]
    # Each version without the root directory of its archive; stable is
    # the latest release that is not a candidate.
    for path, number in (
        ("v1.0.0", "1.0.0"),
        ("v1.2.0-rc.1", "1.2.0-rc.1"),
        ("stable", "1.1.0"),
    ):
        assert (site / path / "index.html").read_text() == (
            docs_members(number)["index.html"]
        )
        assert (site / path / "search" / "search.js").is_file()
    assert (site / "dev" / "index.html").read_text() == "dev\n"
    versions = json.loads((site / "versions.json").read_text())
    assert versions == {
        "stable": "1.1.0",
        "versions": [
            {
                "name": "dev",
                "path": "dev/",
                "commit": COMMIT,
                "run": RUN,
                "version": "1.1.0",
            },
            *(
                {
                    "name": name,
                    "path": f"v{name}/",
                    "prerelease": "-" in name,
                    "stable": name == "1.1.0",
                }
                for name in ("1.2.0-rc.1", "1.1.0", "1.1.0-rc.1", "1.0.0")
            ),
        ],
    }
    index = (site / "index.html").read_text()
    assert '<meta http-equiv="refresh" content="0; url=stable/">' in index
    listing = (site / "versions.html").read_text()
    assert f'main at {COMMIT[:12]}, <a href="{RUN}">CI run</a>' in listing
    assert '<a href="v1.2.0-rc.1/">1.2.0-rc.1</a>: release candidate' in (
        listing
    )
    assert '<a href="v1.1.0/">1.1.0</a>: stable</li>' in listing


def test_a_site_without_a_stable_release(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    done = assemble(tmp_path, docs_archive(tmp_path, "1.1.0-rc.1"))
    assert done.returncode == 0, done.stderr
    site = tmp_path / "site"
    assert not (site / "stable").exists()
    assert json.loads((site / "versions.json").read_text())["stable"] == ""
    assert "url=dev/" in (site / "index.html").read_text()


def test_the_dev_documentation_of_another_commit(
    tmp_path: pathlib.Path,
) -> None:
    dev_html(tmp_path / "dev", commit=OTHER)
    done = assemble(tmp_path)
    assert done.returncode == 1
    assert done.stderr == (
        f"docs_site: {tmp_path / 'dev'}: built from {OTHER}, "
        f"not from {COMMIT}\n"
    )
    assert not (tmp_path / "site").exists()


def test_dev_documentation_without_a_record(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    (tmp_path / "dev" / "build-info.json").write_text("[]")
    done = assemble(tmp_path)
    assert done.returncode == 1
    assert "built from None" in done.stderr


@pytest.mark.parametrize(
    ("fields", "problem"),
    [
        ({"path": "javascript:alert(1)"}, "unexpected fields: path"),
        ({"name": "x", "stable": True}, "unexpected fields: name, stable"),
        ({"run": "javascript:alert(1)"}, "not the page of a CI run"),
        ({"run": f"{RUN}/x"}, "not the page of a CI run"),
        ({"run": 7}, "not the page of a CI run: 7"),
        ({"version": "1.1"}, "not a version: 1.1"),
        ({"version": None}, "no version in build-info.json"),
    ],
)
def test_a_build_record_with_unexpected_contents(
    tmp_path: pathlib.Path, fields: dict[str, object], problem: str
) -> None:
    dev_html(tmp_path / "dev")
    path = tmp_path / "dev" / "build-info.json"
    record = json.loads(path.read_text()) | fields
    path.write_text(json.dumps(record))
    done = assemble(tmp_path)
    assert done.returncode == 1
    assert problem in done.stderr
    assert not (tmp_path / "site").exists()


def test_a_build_record_needs_the_page_of_a_run(
    tmp_path: pathlib.Path,
) -> None:
    done = tool(
        "build-info",
        "--commit",
        COMMIT,
        "--run",
        "javascript:alert(1)",
        "1.1.0",
        str(tmp_path / "b"),
    )
    assert done.returncode == 2
    assert "not the page of a CI run" in done.stderr
    assert not (tmp_path / "b").exists()


def test_links_in_the_dev_documentation(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    (tmp_path / "dev" / "secret").symlink_to("/etc/hostname")
    done = assemble(tmp_path)
    assert done.returncode == 1
    assert "secret is not a regular file" in done.stderr


def bad_archive(
    directory: pathlib.Path, member: tarfile.TarInfo
) -> pathlib.Path:
    """Write a documentation archive of 1.0.0 with one more member."""
    path = docs_archive(directory, "1.0.0")
    with tarfile.open(path, "r:gz") as source:
        members = [(m, source.extractfile(m)) for m in source.getmembers()]
        data = [(m, f.read() if f else None) for m, f in members]
    with tarfile.open(path, "w:gz") as archive:
        for info, content in data:
            archive.addfile(info, io.BytesIO(content) if content else None)
        archive.addfile(member, io.BytesIO(b"x") if member.isfile() else None)
    return path


@pytest.mark.parametrize(
    ("name", "kind", "problem"),
    [
        ("libxxh3-1.0.0-docs-html/link", tarfile.SYMTYPE, "unexpected"),
        ("libxxh3-1.0.0-docs-html/dev", tarfile.CHRTYPE, "unexpected"),
        ("other/index.html", tarfile.REGTYPE, "unexpected member other/"),
        ("libxxh3-1.0.0-docs-html/../x", tarfile.REGTYPE, "outside"),
    ],
)
def test_archives_with_unexpected_members(
    tmp_path: pathlib.Path, name: str, kind: bytes, problem: str
) -> None:
    dev_html(tmp_path / "dev")
    member = tarfile.TarInfo(name)
    member.type = kind
    member.size = 1 if kind == tarfile.REGTYPE else 0
    member.linkname = "/etc/hostname" if kind == tarfile.SYMTYPE else ""
    done = assemble(tmp_path, bad_archive(tmp_path, member))
    assert done.returncode == 1
    assert problem in done.stderr
    assert not (tmp_path / "x").exists()


def test_an_archive_without_index(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    path = tmp_path / "libxxh3-1.0.0-docs-html.tar.gz"
    write_archive(path, "libxxh3-1.0.0-docs-html", {"a.html": "a\n"})
    done = assemble(tmp_path, path)
    assert (done.returncode, done.stderr) == (
        1,
        "docs_site: libxxh3-1.0.0-docs-html.tar.gz: no index.html\n",
    )


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("libxxh3-1.0-docs-html.tar.gz", "not a documentation archive"),
        ("libxxh3-1.0.0-src.tar.gz", "not a documentation archive"),
    ],
)
def test_archive_names(
    tmp_path: pathlib.Path, name: str, problem: str
) -> None:
    dev_html(tmp_path / "dev")
    (tmp_path / name).write_bytes(b"")
    done = assemble(tmp_path, tmp_path / name)
    assert done.returncode == 1
    assert f"{name}: {problem}" in done.stderr


def test_a_version_given_twice(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    archive = docs_archive(tmp_path, "1.0.0")
    done = assemble(tmp_path, archive, archive)
    assert done.returncode == 1
    assert "version given twice" in done.stderr


def test_the_site_must_be_new(tmp_path: pathlib.Path) -> None:
    dev_html(tmp_path / "dev")
    (tmp_path / "site").mkdir()
    done = assemble(tmp_path)
    assert (done.returncode, done.stderr) == (
        1,
        f"docs_site: {tmp_path / 'site'} exists\n",
    )
