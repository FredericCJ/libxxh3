# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of ci/docs_site.sh, with a simulated GitHub CLI."""

import json
import os
import pathlib
import shutil
import subprocess

import pytest

import docs_site
from tests.support import write_program
from tests.test_check_dist import COMMIT, write_sums
from tests.test_docs_site import dev_html, docs_archive

ROOT = pathlib.Path(docs_site.__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "docs_site.sh"
REPOSITORY = "FredericCJ/libxxh3"
RUN_ID = "4242"

# gh as the script calls it. Every call goes to FAKE_LOG. FAKE_ROOT holds
# dev/ (the artifact) and one directory of assets per release tag;
# FAKE_GH sets the tip of main, whether CI passed on it, the drafts, and
# the files whose attestations fail.
FAKE_GH = """\
import json
import os
import pathlib
import shutil
import sys

arguments = sys.argv[1:]
settings = json.loads(os.environ.get("FAKE_GH", "{}"))
root = pathlib.Path(os.environ["FAKE_ROOT"])
repository = os.environ["FAKE_REPOSITORY"]
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(arguments) + "\\n")


def option(name):
    return arguments[arguments.index(name) + 1]


if arguments == ["--version"]:
    print("gh version 2.106.1 (2026-12-04)")
elif arguments == ["api", f"repos/{repository}/commits/main", "--jq", ".sha"]:
    print(settings["tip"])
elif arguments[:2] == ["run", "list"]:
    if settings.get("passed", True) and option("--commit") == settings["tip"]:
        print(os.environ["FAKE_RUN"])
elif arguments[:2] == ["run", "download"]:
    shutil.copytree(root / "dev", option("--dir"))
elif arguments[:2] == ["api", "--paginate"]:
    drafts = settings.get("drafts", [])
    releases = [
        {"tag_name": path.name, "draft": path.name in drafts}
        for path in sorted(root.iterdir())
        if path.name.startswith("v")
    ]
    print(json.dumps([releases[:1], releases[1:]]))
elif arguments[:2] == ["release", "download"]:
    target = pathlib.Path(option("--dir"))
    for path in (root / arguments[2]).iterdir():
        shutil.copy(path, target / path.name)
elif arguments[:2] == ["attestation", "verify"]:
    name = pathlib.Path(arguments[2]).name
    if name in settings.get("unattested", []):
        sys.exit(f"no attestation of {name}")
else:
    sys.exit(f"fake gh: unexpected {arguments}")
"""


@pytest.fixture
def github(tmp_path: pathlib.Path) -> pathlib.Path:
    """What GitHub holds: main's documentation and two releases."""
    root = tmp_path / "github"
    dev_html(root / "dev")
    for version in ("1.0.0", "1.1.0-rc.1"):
        assets = root / f"v{version}"
        assets.mkdir()
        archive = docs_archive(assets, version)
        (assets / "other.tar.gz").write_bytes(b"other")
        write_sums(assets, [archive.name, "other.tar.gz"])
    return root


def run(
    github: pathlib.Path, *arguments: str, **settings: object
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run the script with the fake gh; return its result and gh calls."""
    tmp = github.parent
    gh = write_program(tmp / "bin" / "gh", FAKE_GH)
    log = tmp / "gh.jsonl"
    log.write_text("", encoding="utf-8")
    done = subprocess.run(
        [
            "sh",
            str(SCRIPT),
            *(arguments or ("--repository", REPOSITORY, str(tmp / "work"))),
        ],
        env={
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOG": str(log),
            "FAKE_ROOT": str(github),
            "FAKE_REPOSITORY": REPOSITORY,
            "FAKE_RUN": RUN_ID,
            "FAKE_GH": json.dumps({"tip": COMMIT} | settings),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    return done, calls


def test_a_site_from_verified_builds(github: pathlib.Path) -> None:
    done, calls = run(github)
    assert done.returncode == 0, done.stderr
    work = github.parent / "work"
    site = work / "site"
    assert json.loads((site / "versions.json").read_text())["stable"] == (
        "1.0.0"
    )
    assert (site / "v1.1.0-rc.1" / "index.html").is_file()
    assert done.stdout.splitlines()[-1] == (
        f"docs_site: dev at {COMMIT[:12]}, 2 releases, stable 1.0.0"
    )
    attestations = [
        [
            "attestation",
            "verify",
            f"{work}/releases/{tag}/libxxh3-{tag[1:]}-docs-html.tar.gz",
            "--repo",
            REPOSITORY,
            "--signer-workflow",
            f"{REPOSITORY}/.github/workflows/release.yml",
            "--source-ref",
            f"refs/tags/{tag}",
            "--deny-self-hosted-runners",
        ]
        for tag in ("v1.1.0-rc.1", "v1.0.0")
    ]
    assert [call for call in calls if call[0] == "attestation"] == (
        attestations
    )
    [listing] = [call for call in calls if call[:2] == ["run", "list"]]
    assert listing[2:] == [
        "--repo",
        REPOSITORY,
        "--workflow",
        "ci.yml",
        "--branch",
        "main",
        "--event",
        "push",
        "--status",
        "success",
        "--commit",
        COMMIT,
        "--limit",
        "1",
        "--json",
        "databaseId",
        "--jq",
        ".[0].databaseId // empty",
    ]
    assert (
        next(call for call in calls if call[:2] == ["run", "download"])[:6]
    ) == ["run", "download", RUN_ID, "--repo", REPOSITORY, "--name"]


def test_no_site_before_ci_passes_on_the_tip(github: pathlib.Path) -> None:
    done, calls = run(github, passed=False)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == (
        f"docs_site: CI has not passed on {COMMIT}, the tip of main, yet: "
        "no site"
    )
    assert not (github.parent / "work" / "site").exists()
    assert not any(call[:2] == ["run", "download"] for call in calls)


def test_drafts_are_left_out(github: pathlib.Path) -> None:
    done, calls = run(github, drafts=["v1.1.0-rc.1"])
    assert done.returncode == 0, done.stderr
    assert not (github.parent / "work" / "site" / "v1.1.0-rc.1").exists()
    downloads = [
        call[2] for call in calls if call[:2] == ["release", "download"]
    ]
    assert downloads == ["v1.0.0"]


def test_a_changed_release_archive(github: pathlib.Path) -> None:
    archive = github / "v1.0.0" / "libxxh3-1.0.0-docs-html.tar.gz"
    archive.write_bytes(archive.read_bytes() + b"\0")
    done, calls = run(github)
    assert done.returncode != 0
    assert "libxxh3-1.0.0-docs-html.tar.gz: FAILED" in done.stdout
    assert [c[2] for c in calls if c[0] == "attestation"] == [
        (
            f"{github.parent}/work/releases/v1.1.0-rc.1/"
            "libxxh3-1.1.0-rc.1-docs-html.tar.gz"
        )
    ]
    assert not (github.parent / "work" / "site").exists()


def test_a_release_archive_missing_from_the_sums(
    github: pathlib.Path,
) -> None:
    write_sums(github / "v1.0.0", ["other.tar.gz"])
    done, _ = run(github)
    assert done.returncode != 0
    assert "no properly formatted checksum lines found" in done.stderr


def test_an_unattested_release_archive(github: pathlib.Path) -> None:
    done, _ = run(github, unattested=["libxxh3-1.0.0-docs-html.tar.gz"])
    assert done.returncode != 0
    assert "no attestation of libxxh3-1.0.0-docs-html.tar.gz" in done.stderr
    assert not (github.parent / "work" / "site").exists()


def test_documentation_of_another_version(github: pathlib.Path) -> None:
    assets = github / "v1.0.0"
    shutil.rmtree(assets)
    assets.mkdir()
    wrong = docs_archive(assets, "1.0.1")
    wrong.rename(assets / "libxxh3-1.0.0-docs-html.tar.gz")
    write_sums(assets, ["libxxh3-1.0.0-docs-html.tar.gz"])
    done, _ = run(github)
    assert done.returncode != 0
    assert "check_dist" in done.stderr
    assert not (github.parent / "work" / "site").exists()


def test_main_moved_after_its_documentation_was_built(
    github: pathlib.Path,
) -> None:
    newer = "fedcba9876543210fedcba9876543210fedcba98"
    dev_html(github / "dev2", commit=newer)
    shutil.rmtree(github / "dev")
    (github / "dev2").rename(github / "dev")
    done, _ = run(github)
    assert done.returncode == 1
    assert f"built from {newer}, not from {COMMIT}" in done.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        ("--repository", REPOSITORY),
        ("--repo", REPOSITORY, "work"),
        ("--repository", "", "work"),
    ],
)
def test_usage_errors(github: pathlib.Path, arguments: tuple[str]) -> None:
    done, calls = run(github, *arguments)
    assert done.returncode == 2
    assert done.stderr.startswith("usage: docs_site.sh")
    assert calls == []


def test_the_work_directory_must_be_new(github: pathlib.Path) -> None:
    (github.parent / "work").mkdir()
    done, calls = run(github)
    assert (done.returncode, calls) == (2, [])
