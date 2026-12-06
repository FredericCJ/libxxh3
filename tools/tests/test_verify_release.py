# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of ci/verify_release.sh, with a simulated GitHub CLI."""

import json
import os
import pathlib
import subprocess

import pytest

import check_dist
from tests.support import write_program
from tests.test_check_dist import (
    COMMIT,
    REPORTS,
    VERSION,
    docs_members,
    package_members,
    package_name,
    source_members,
    write_archive,
    write_report,
    write_sbom,
    write_sums,
)

ROOT = pathlib.Path(check_dist.__file__).resolve().parent.parent
SCRIPT = ROOT / "ci" / "verify_release.sh"
TAG = f"v{VERSION}"
REPOSITORY = "FredericCJ/libxxh3"
SPDX = "https://spdx.dev/Document/v2.3"
DOWNLOAD = ["release", "download", TAG, "--repo", REPOSITORY, "--dir"]
VERIFY_ASSET = ["release", "verify-asset", TAG]
IMMUTABLE = ["--jq", ".immutable"]

# The check_package.sh of the source archive: it records its arguments.
STUB_CHECK = """\
#!/bin/sh
echo "$@" > "${FAKE_LOG%.jsonl}.check_package"
"""

# gh as the script calls it. Every call goes to FAKE_LOG; the release is
# FAKE_RELEASE; FAKE_GH sets the version, the files whose attestations
# fail and whether the release is immutable.
FAKE_GH = """\
import json
import os
import pathlib
import shutil
import sys

arguments = sys.argv[1:]
settings = json.loads(os.environ.get("FAKE_GH", "{}"))
with open(os.environ["FAKE_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(arguments) + "\\n")
if arguments == ["--version"]:
    version = settings.get("version", "2.106.1")
    print(f"gh version {version} (2026-12-04)")
    print(f"https://github.com/cli/cli/releases/tag/v{version}")
elif arguments[:2] == ["release", "download"]:
    target = pathlib.Path(arguments[arguments.index("--dir") + 1])
    for path in pathlib.Path(os.environ["FAKE_RELEASE"]).iterdir():
        shutil.copy(path, target / path.name)
elif arguments[:2] == ["attestation", "verify"]:
    name = pathlib.Path(arguments[2]).name
    if name in settings.get("unattested", []):
        print(f"no attestation of {name}", file=sys.stderr)
        sys.exit(1)
elif arguments[:2] == ["api", f"repos/{os.environ['FAKE_REPOSITORY']}/"
                       f"releases/tags/{os.environ['FAKE_TAG']}"]:
    print("true" if settings.get("immutable", True) else "false")
elif arguments[:2] not in (["release", "verify"], ["release", "verify-asset"]):
    sys.exit(f"fake gh: unexpected {arguments}")
"""


@pytest.fixture
def release(tmp_path: pathlib.Path) -> pathlib.Path:
    """The assets of release 1.1.0-rc.1, as GitHub serves them."""
    directory = tmp_path / "release"
    directory.mkdir()
    for architecture in check_dist.ARCHITECTURES:
        name = package_name(architecture)
        write_archive(
            directory / name, name.removesuffix(".tar.gz"), package_members()
        )
    docs = f"libxxh3-{VERSION}-docs-html.tar.gz"
    write_archive(
        directory / docs, docs.removesuffix(".tar.gz"), docs_members()
    )
    sources = source_members() | {"ci/check_package.sh": STUB_CHECK}
    write_archive(
        directory / f"libxxh3-{VERSION}-src.tar.gz",
        f"libxxh3-{VERSION}",
        sources,
    )
    write_sbom(directory)
    for kind in REPORTS:
        write_report(directory, kind)
    write_sums(directory, sorted(path.name for path in directory.iterdir()))
    return directory


def verify(
    release: pathlib.Path, *arguments: str, **settings: object
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run the script with the fake gh; return its result and gh calls."""
    tmp = release.parent
    gh = write_program(tmp / "bin" / "gh", FAKE_GH)
    log = tmp / "gh.jsonl"
    log.unlink(missing_ok=True)
    log.touch()
    done = subprocess.run(
        [
            "sh",
            str(SCRIPT),
            *(
                arguments
                or (
                    "--repository",
                    REPOSITORY,
                    "--commit",
                    COMMIT,
                    TAG,
                    str(tmp / "work"),
                )
            ),
        ],
        env={
            "PATH": f"{gh.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_LOG": str(log),
            "FAKE_RELEASE": str(release),
            "FAKE_REPOSITORY": REPOSITORY,
            "FAKE_TAG": TAG,
            "FAKE_GH": json.dumps(settings),
        },
        capture_output=True,
        text=True,
        check=False,
    )
    calls = [json.loads(line) for line in log.read_text("utf-8").splitlines()]
    return done, calls


def test_a_release_that_verifies(release: pathlib.Path) -> None:
    done, calls = verify(release)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines()[-1] == f"verify_release: {TAG} verified"
    work = release.parent / "work"
    assets = sorted(path.name for path in release.iterdir())
    identity = [
        "--repo",
        REPOSITORY,
        "--signer-workflow",
        f"{REPOSITORY}/.github/workflows/release.yml",
        "--source-ref",
        f"refs/tags/{TAG}",
        "--source-digest",
        COMMIT,
        "--deny-self-hosted-runners",
    ]
    attested = []
    for name in assets:
        if name == "SHA256SUMS":
            continue
        call = ["attestation", "verify", f"{work}/assets/{name}", *identity]
        attested.append(call)
        if name.endswith(".tar.gz"):
            attested.append([*call, "--predicate-type", SPDX])
    assert calls == [
        ["--version"],
        [*DOWNLOAD, f"{work}/assets"],
        *attested,
        ["release", "verify", TAG, "--repo", REPOSITORY],
        *(
            [*VERIFY_ASSET, f"{work}/assets/{name}", "--repo", REPOSITORY]
            for name in assets
        ),
        ["api", f"repos/{REPOSITORY}/releases/tags/{TAG}", *IMMUTABLE],
    ]
    assert len(attested) == 8 + 5
    # The consumer check of the verified source archive, on the package.
    check = (release.parent / "gh.check_package").read_text("utf-8")
    assert check.split() == [
        f"{work}/package/libxxh3-{VERSION}-linux-x86_64",
        f"{work}/check",
    ]


@pytest.mark.parametrize(
    ("version", "accepted"),
    [("2.101.9", False), ("2.102.0", True), ("10.0.0", True)],
)
def test_the_cli_must_match_identities_exactly(
    release: pathlib.Path, version: str, *, accepted: bool
) -> None:
    done, calls = verify(release, version=version)
    assert (done.returncode == 0) is accepted, done.stderr
    if not accepted:
        assert done.stderr == (
            f"verify_release: gh {version} is older than 2.102.0\n"
        )
        assert calls == [["--version"]]


def test_a_changed_asset_is_refused(release: pathlib.Path) -> None:
    name = REPORTS["validation"]
    with (release / name).open("a", encoding="utf-8") as stream:
        stream.write("A line added after the release.\n")
    done, calls = verify(release)
    assert done.returncode != 0
    assert f"{name}: FAILED" in done.stdout
    assert not any(call[0] == "attestation" for call in calls)


def test_an_asset_without_attestation_is_refused(
    release: pathlib.Path,
) -> None:
    name = REPORTS["compliance"]
    done, calls = verify(release, unattested=[name])
    assert done.returncode != 0
    assert f"no attestation of {name}" in done.stderr
    assert calls[-1][:3] == [
        "attestation",
        "verify",
        f"{release.parent}/work/assets/{name}",
    ]


def test_a_mutable_release_is_refused(release: pathlib.Path) -> None:
    done, _ = verify(release, immutable=False)
    assert done.returncode == 1
    assert done.stderr.endswith(f"verify_release: {TAG} is not immutable\n")
    assert not (release.parent / "gh.check_package").exists()


def test_an_incomplete_release_is_refused(release: pathlib.Path) -> None:
    (release / REPORTS["validation"]).unlink()
    (release / "SHA256SUMS").unlink()
    write_sums(release, sorted(p.name for p in release.iterdir()))
    done, _ = verify(release)
    assert done.returncode == 1
    assert f"missing {REPORTS['validation']}" in done.stderr


@pytest.mark.parametrize(
    "arguments",
    [
        ("--repository", REPOSITORY, TAG, "work"),
        ("--commit", COMMIT, TAG, "work"),
        ("--repository", REPOSITORY, "--commit", COMMIT, TAG),
        ("--owner", "x", "--commit", COMMIT, TAG, "work"),
    ],
)
def test_usage_errors(release: pathlib.Path, arguments: tuple[str]) -> None:
    done, calls = verify(release, *arguments)
    assert done.returncode == 2
    assert done.stderr.startswith("usage: verify_release.sh")
    assert calls == []


def test_the_work_directory_must_be_new(release: pathlib.Path) -> None:
    (release.parent / "work").mkdir()
    done, calls = verify(release)
    assert (done.returncode, calls) == (2, [])
