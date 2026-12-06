# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of tools/publish_release.py, against a simulated GitHub."""

import hashlib
import pathlib
import subprocess
import sys

import pytest

from tests.support import TOOLS, FakeGitHub, lines

TAG = "v1.1.0"
COMMIT = "c" * 40
OTHER = "d" * 40
URL = "https://github.example/FredericCJ/libxxh3/releases/tag/"
NOTES = "### Added\n\n- The features of 1.1.0.\n"
CONTENTS = {
    "SHA256SUMS": b"sums\n",
    "libxxh3-1.1.0-linux-x86_64.tar.gz": b"package",
    "libxxh3-1.1.0-src.tar.gz": b"sources",
}
NOT_IMMUTABLE = (
    "Warning: {} is not immutable; enable immutable releases in the "
    "settings of the repository."
)


def digest(data: bytes) -> str:
    """The digest of data, as GitHub writes it."""
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


EXPECTED = {name: digest(data) for name, data in CONTENTS.items()}
WRONG = "sha256:" + "1" * 64


def publish(
    tmp_path: pathlib.Path,
    *options: str,
    tag: str = TAG,
    contents: dict[str, bytes] = CONTENTS,
) -> subprocess.CompletedProcess[str]:
    """Run publish_release.py on assets with the given contents."""
    dist = tmp_path / "dist"
    dist.mkdir(exist_ok=True)
    for name, data in contents.items():
        (dist / name).write_bytes(data)
    notes = tmp_path / "notes.md"
    notes.write_text(NOTES, encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(TOOLS / "publish_release.py"),
            "--commit",
            COMMIT,
            "--notes",
            str(notes),
            *options,
            tag,
            *(str(dist / name) for name in sorted(contents)),
        ],
        check=False,
        capture_output=True,
        text=True,
    )


def releases_of(github: FakeGitHub, tag: str = TAG) -> list[dict[str, object]]:
    """The releases of a tag."""
    return [
        release for release in github.releases() if release["tag_name"] == tag
    ]


def assets(release: dict[str, object]) -> dict[str, object]:
    """The digests of the complete assets of a release."""
    found = release["assets"]
    assert isinstance(found, list)
    return {
        asset["name"]: asset["digest"]
        for asset in found
        if asset["state"] == "uploaded"
    }


def writes(github: FakeGitHub) -> list[list[str]]:
    """The gh calls that changed something."""
    return [call for call in github.calls() if "--method" in call]


@pytest.fixture
def tagged(github: FakeGitHub) -> FakeGitHub:
    """GitHub with the tag of the release and an earlier release."""
    github.configure(immutable_releases=True)
    github.tag(TAG, COMMIT)
    github.add_release("v1.0.0", {"SHA256SUMS": WRONG}, draft=False)
    return github


def test_publishes_a_new_release(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert lines(done.stdout) == [
        "Created a draft release of v1.1.0.",
        "Uploaded SHA256SUMS.",
        "Uploaded libxxh3-1.1.0-linux-x86_64.tar.gz.",
        "Uploaded libxxh3-1.1.0-src.tar.gz.",
        f"Published v1.1.0, the latest release, with 3 assets: {URL}v1.1.0",
    ]
    [release] = releases_of(tagged)
    assert {
        key: release[key]
        for key in ("name", "body", "draft", "prerelease", "make_latest")
    } == {
        "name": "libxxh3 1.1.0",
        "body": NOTES,
        "draft": False,
        "prerelease": False,
        "make_latest": "true",
    }
    assert release["immutable"] is True
    assert assets(release) == EXPECTED


def test_a_release_candidate_is_a_prerelease(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.tag("v1.1.0-rc.1", COMMIT)
    done = publish(tmp_path, "--prerelease", tag="v1.1.0-rc.1")
    assert (done.returncode, done.stderr) == (0, "")
    assert lines(done.stdout)[-1] == (
        "Published v1.1.0-rc.1, not the latest release, with 3 assets: "
        f"{URL}v1.1.0-rc.1"
    )
    [release] = releases_of(tagged, "v1.1.0-rc.1")
    assert (
        release["name"],
        release["prerelease"],
        release["make_latest"],
    ) == (
        "libxxh3 1.1.0-rc.1",
        True,
        "false",
    )


@pytest.mark.parametrize(
    ("tag", "options"),
    [("v1.1.0", ["--prerelease"]), ("v1.1.0-rc.1", [])],
)
def test_the_prerelease_flag_must_match_the_version(
    tmp_path: pathlib.Path, tagged: FakeGitHub, tag: str, options: list[str]
) -> None:
    done = publish(tmp_path, *options, tag=tag)
    assert done.returncode == 1
    assert done.stderr == (
        "publish_release: --prerelease must be given if and only if "
        f"{tag} is a release candidate\n"
    )
    assert tagged.calls() == []


@pytest.mark.parametrize("tag", ["1.1.0", "v1.1", "v1.1.0-rc.01"])
def test_the_tag_must_be_that_of_a_version(
    tmp_path: pathlib.Path, tagged: FakeGitHub, tag: str
) -> None:
    done = publish(tmp_path, tag=tag)
    assert (done.returncode, done.stderr) == (
        1,
        f"publish_release: {tag} is not the tag of a version\n",
    )
    assert tagged.calls() == []


def test_a_retry_after_an_interrupted_upload_completes_the_draft(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    """The acceptance test of the practice: interrupt, then retry."""
    tagged.configure(fail_uploads_after=1)
    done = publish(tmp_path)
    assert done.returncode == 1
    assert done.stderr == (
        "publish_release: the upload of libxxh3-1.1.0-linux-x86_64.tar.gz "
        "failed: gh: HTTP 502: the connection was reset during the upload\n"
    )
    [draft] = releases_of(tagged)
    assert draft["draft"] is True
    assert assets(draft) == {"SHA256SUMS": EXPECTED["SHA256SUMS"]}

    tagged.configure(fail_uploads_after=None)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert lines(done.stdout) == [
        (
            "Deleted the asset libxxh3-1.1.0-linux-x86_64.tar.gz, which was "
            "not as expected."
        ),
        "Uploaded libxxh3-1.1.0-linux-x86_64.tar.gz.",
        "Uploaded libxxh3-1.1.0-src.tar.gz.",
        f"Published v1.1.0, the latest release, with 3 assets: {URL}v1.1.0",
    ]
    [release] = releases_of(tagged)
    assert release["draft"] is False
    assert assets(release) == EXPECTED
    assert len(release["assets"]) == len(EXPECTED)  # type: ignore[arg-type]


def test_a_draft_loses_its_wrong_and_unexpected_assets(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.add_release(
        TAG,
        {
            "SHA256SUMS": EXPECTED["SHA256SUMS"],
            "libxxh3-1.1.0-src.tar.gz": WRONG,
            "notes.txt": WRONG,
        },
        draft=True,
    )
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert lines(done.stdout)[:4] == [
        (
            "Deleted the asset libxxh3-1.1.0-src.tar.gz, which was not as "
            "expected."
        ),
        "Deleted the asset notes.txt, which was not as expected.",
        "Uploaded libxxh3-1.1.0-linux-x86_64.tar.gz.",
        "Uploaded libxxh3-1.1.0-src.tar.gz.",
    ]
    [release] = releases_of(tagged)
    assert (release["name"], release["body"], release["draft"]) == (
        "libxxh3 1.1.0",
        NOTES,
        False,
    )
    assert assets(release) == EXPECTED


def test_an_identical_published_release_is_left_alone(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.add_release(TAG, EXPECTED, draft=False)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == (
        f"v1.1.0 is already published with exactly these assets: {URL}v1.1.0\n"
    )
    assert writes(tagged) == []


def test_a_published_release_with_other_assets_is_refused(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.add_release(
        TAG,
        {
            "SHA256SUMS": WRONG,
            "libxxh3-1.1.0-src.tar.gz": EXPECTED["libxxh3-1.1.0-src.tar.gz"],
        },
        draft=False,
    )
    done = publish(tmp_path)
    assert done.returncode == 1
    assert lines(done.stderr) == [
        (
            "publish_release: v1.1.0 is published with other assets. A "
            "published release never changes: publish a new version:"
        ),
        "libxxh3-1.1.0-linux-x86_64.tar.gz is missing",
        f"SHA256SUMS has the digest {WRONG}",
    ]
    assert writes(tagged) == []


def test_several_drafts_are_refused(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.add_release(TAG, {}, draft=True)
    tagged.add_release(TAG, {}, draft=True)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (
        1,
        (
            "publish_release: 2 draft releases of v1.1.0 exist (102, 101); "
            "delete all but one, then run again\n"
        ),
    )
    assert writes(tagged) == []


def test_the_tag_must_name_the_commit(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.tag(TAG, OTHER)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (
        1,
        f"publish_release: v1.1.0 names {OTHER} on GitHub, not {COMMIT}\n",
    )
    assert writes(tagged) == []


def test_the_tag_must_exist(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    done = publish(tmp_path, tag="v1.2.0")
    assert (done.returncode, done.stderr) == (
        1,
        (
            "publish_release: gh api GET repos/FredericCJ/libxxh3/git/ref/"
            "tags/v1.2.0 failed: gh: Not Found (HTTP 404)\n"
        ),
    )
    assert writes(tagged) == []


def test_a_draft_changed_after_the_uploads_is_not_published(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    """The draft is read back before it is published."""
    tagged.configure(tamper_on_update="SHA256SUMS")
    done = publish(tmp_path)
    assert done.returncode == 1
    assert lines(done.stderr) == [
        (
            "publish_release: the draft of v1.1.0 does not hold the expected "
            "assets; run again:"
        ),
        "SHA256SUMS has the digest sha256:" + "0" * 64,
    ]
    [draft] = releases_of(tagged)
    assert draft["draft"] is True
    tagged.configure(tamper_on_update=None)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    [release] = releases_of(tagged)
    assert assets(release) == EXPECTED


def test_a_draft_changed_while_it_is_published_fails(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.configure(tamper_on_publish="SHA256SUMS")
    done = publish(tmp_path)
    assert done.returncode == 1
    assert lines(done.stderr) == [
        (
            "publish_release: v1.1.0 was published with other assets than "
            "those checked; somebody changed the draft meanwhile. A "
            "published release never changes: withdraw it, then publish a "
            "new version:"
        ),
        "SHA256SUMS has the digest sha256:" + "0" * 64,
    ]


def test_a_corrupted_upload_is_refused(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.configure(corrupt_uploads=True)
    done = publish(tmp_path)
    assert done.returncode == 1
    assert done.stderr == (
        "publish_release: GitHub received SHA256SUMS with the digest "
        f"{digest(CONTENTS['SHA256SUMS'] + b'!')}, not "
        f"{EXPECTED['SHA256SUMS']}\n"
    )
    [draft] = releases_of(tagged)
    assert draft["draft"] is True


@pytest.mark.parametrize(
    ("tag", "others", "latest"),
    [
        ("v1.0.1", [("v1.1.0", False)], False),
        ("v1.1.0", [("v1.1.0-rc.1", True), ("v1.0.0", False)], True),
        ("v1.1.1", [("v1.2.0-rc.1", True)], True),
        ("v1.1.0", [("v2.0.0", False)], False),
    ],
)
def test_only_the_highest_stable_version_becomes_the_latest(
    tmp_path: pathlib.Path,
    github: FakeGitHub,
    tag: str,
    others: list[tuple[str, bool]],
    *,
    latest: bool,
) -> None:
    github.tag(tag, COMMIT)
    for other, prerelease in others:
        github.add_release(other, {}, draft=False, prerelease=prerelease)
    done = publish(tmp_path, tag=tag)
    assert (done.returncode, done.stderr) == (0, "")
    [release] = releases_of(github, tag)
    assert release["make_latest"] == ("true" if latest else "false")


def test_finds_a_draft_beyond_the_first_page(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.add_release(TAG, {}, draft=True)
    for patch in range(100):
        tagged.add_release(f"v0.9.{patch}", {}, draft=False)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert "Created a draft release of v1.1.0." not in done.stdout
    assert len(releases_of(tagged)) == 1


def test_warns_when_the_release_is_not_immutable(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.configure(immutable_releases=False)
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert lines(done.stdout)[-1] == NOT_IMMUTABLE.format(TAG)


def test_assets_need_distinct_names(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    other = tmp_path / "other"
    other.mkdir()
    (other / "SHA256SUMS").write_bytes(b"other sums\n")
    notes = tmp_path / "notes.md"
    notes.write_text(NOTES, encoding="utf-8")
    done = subprocess.run(
        [
            sys.executable,
            str(TOOLS / "publish_release.py"),
            "--commit",
            COMMIT,
            "--notes",
            str(notes),
            TAG,
            str(other / "SHA256SUMS"),
            str(other / "SHA256SUMS"),
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    assert (done.returncode, done.stderr) == (
        1,
        "publish_release: two assets are named SHA256SUMS\n",
    )
    assert tagged.calls() == []


def test_reports_a_gh_failure(
    tmp_path: pathlib.Path, tagged: FakeGitHub
) -> None:
    tagged.break_down()
    done = publish(tmp_path)
    assert (done.returncode, done.stderr) == (
        1,
        (
            "publish_release: gh api GET repos/FredericCJ/libxxh3/git/ref/"
            "tags/v1.1.0 failed: gh: HTTP 502: Bad Gateway\n"
        ),
    )
