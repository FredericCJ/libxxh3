#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Publish a GitHub release through a checked draft; safe to run again.

Usage: tools/publish_release.py [--prerelease] [--repository OWNER/NAME]
                                --commit SHA --notes FILE TAG ASSET...

The release workflow runs it once the assets are built, checked and
attested. It brings what GitHub holds for the existing tag TAG, which
must name the commit SHA, to the expected release: the title
"libxxh3 VERSION", the notes of FILE, the pre-release flag, and exactly
the given assets, each named as its file and with its SHA-256 digest.

- No release yet: it creates a draft, then completes it as below.
- One draft: it deletes the assets that are not expected or whose
  digest differs, uploads the missing ones and sets the title, notes and
  flag. It reads the draft back, and publishes it only if it holds
  exactly the expected assets.
- A published release: success if it holds exactly the expected assets.
  Otherwise a failure: a published release never changes, and immutable
  releases enforce it. Publish a new version instead.
- Several drafts: a failure, since it cannot tell which one to complete.

A run that stops half-way leaves a draft, which nobody can download, and
running it again completes that draft. After publishing, it reads the
release back and fails if the assets differ, which could only mean that
somebody changed the draft meanwhile.

The release becomes the latest release when it is not a pre-release and
its version is above that of every other published release that is not
a pre-release either, so a patch of an older line does not.

gh must be installed and authenticated; in a workflow, the token needs
the contents: write permission. The exit status is 0 on success, 1 on a
problem, and 2 for a usage error.
"""

import argparse
import dataclasses
import hashlib
import json
import pathlib
import subprocess
import sys
import urllib.parse
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog
import github_ci
import version_source

PAGE = 100
UPLOADED = "uploaded"
DESCRIPTION = (__doc__ or "").partition("\n")[0]

Release = dict[str, Any]


class Options(argparse.Namespace):
    """The parsed command line."""

    prerelease: bool
    repository: str
    commit: str
    notes: pathlib.Path
    tag: str
    assets: list[pathlib.Path]


class PublishError(Exception):
    """The release cannot be published as expected."""


@dataclasses.dataclass(frozen=True)
class Expected:
    """The release that the run must leave published."""

    repository: str
    tag: str
    version: version_source.Version
    notes: str
    files: dict[str, pathlib.Path]
    digests: dict[str, str]

    @property
    def title(self) -> str:
        """The title of the release."""
        return f"libxxh3 {self.version.text}"

    @property
    def path(self) -> str:
        """The REST path of the releases of the repository."""
        return f"repos/{self.repository}/releases"


def sha256(path: pathlib.Path) -> str:
    """Return the digest of a file, as GitHub writes it."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return f"sha256:{digest.hexdigest()}"


def tagged_commit(repository: str, tag: str) -> str:
    """Return the commit that the tag names on GitHub."""
    target = github_ci.api(f"repos/{repository}/git/ref/tags/{tag}")["object"]
    while target["type"] == "tag":
        tag_object = f"repos/{repository}/git/tags/{target['sha']}"
        target = github_ci.api(tag_object)["object"]
    if target["type"] != "commit":
        raise PublishError(f"{tag} names a {target['type']}, not a commit")
    return str(target["sha"])


def releases(expected: Expected) -> list[Release]:
    """Return every release of the repository, drafts included."""
    found: list[Release] = []
    page = 1
    while True:
        batch = github_ci.api(f"{expected.path}?per_page={PAGE}&page={page}")
        found += batch
        if len(batch) < PAGE:
            return found
        page += 1


def assets_of(release: Release) -> dict[str, str | None]:
    """Return the digest of each asset; None when it is not complete."""
    return {
        asset["name"]: asset.get("digest")
        if asset["state"] == UPLOADED
        else None
        for asset in release["assets"]
    }


def differences(release: Release, expected: Expected) -> list[str]:
    """Return how the assets of the release differ from the expected."""
    held = assets_of(release)
    found = [
        f"{name} is missing"
        for name in sorted(expected.digests)
        if name not in held
    ]
    for name, digest in sorted(held.items()):
        if name not in expected.digests:
            found.append(f"{name} is not expected")
        elif digest != expected.digests[name]:
            found.append(f"{name} has the digest {digest}")
    return found


def is_latest(expected: Expected, others: list[Release]) -> bool:
    """Tell whether the release becomes the latest release."""
    if expected.version.prerelease:
        return False
    key = check_changelog.version_key(expected.version.text)
    for release in others:
        version = version_source.parse(release["tag_name"].removeprefix("v"))
        if (
            not release["draft"]
            and not release["prerelease"]
            and version is not None
            and check_changelog.version_key(version.text) >= key
        ):
            return False
    return True


def upload(release: Release, name: str, path: pathlib.Path) -> Release:
    """Upload a file as an asset of a draft release."""
    url = (
        release["upload_url"].partition("{")[0]
        + "?name="
        + urllib.parse.quote(name)
    )
    result = subprocess.run(
        [
            "gh",
            "api",
            "--method",
            "POST",
            url,
            "--input",
            str(path),
            "--header",
            "Content-Type: application/octet-stream",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise github_ci.GitHubError(
            f"the upload of {name} failed: {result.stderr.strip()}"
        )
    asset: Release = json.loads(result.stdout)
    return asset


def create_draft(expected: Expected) -> Release:
    """Create a draft release, without assets, for the existing tag."""
    draft: Release = github_ci.api(
        expected.path,
        "POST",
        {
            "tag_name": expected.tag,
            "name": expected.title,
            "body": expected.notes,
            "draft": True,
            "prerelease": expected.version.prerelease,
        },
    )
    print(f"Created a draft release of {expected.tag}.")
    return draft


def complete_draft(draft: Release, expected: Expected) -> Release:
    """Give the draft exactly the expected assets, title and notes."""
    held = assets_of(draft)
    for asset in draft["assets"]:
        name = asset["name"]
        if held[name] != expected.digests.get(name):
            github_ci.api(f"{expected.path}/assets/{asset['id']}", "DELETE")
            del held[name]
            print(f"Deleted the asset {name}, which was not as expected.")
    for name in sorted(set(expected.digests) - set(held)):
        asset = upload(draft, name, expected.files[name])
        print(f"Uploaded {name}.")
        if asset.get("digest") != expected.digests[name]:
            raise PublishError(
                f"GitHub received {name} with the digest "
                f"{asset.get('digest')}, not {expected.digests[name]}"
            )
    github_ci.api(
        f"{expected.path}/{draft['id']}",
        "PATCH",
        {
            "name": expected.title,
            "body": expected.notes,
            "prerelease": expected.version.prerelease,
        },
    )
    completed: Release = github_ci.api(f"{expected.path}/{draft['id']}")
    return completed


def publish(draft: Release, expected: Expected, *, latest: bool) -> Release:
    """Publish a complete draft, then check what was published."""
    github_ci.api(
        f"{expected.path}/{draft['id']}",
        "PATCH",
        {"draft": False, "make_latest": "true" if latest else "false"},
    )
    published: Release = github_ci.api(f"{expected.path}/tags/{expected.tag}")
    found = differences(published, expected)
    if published["draft"] or published["id"] != draft["id"] or found:
        raise PublishError(
            f"{expected.tag} was published with other assets than those "
            "checked; somebody changed the draft meanwhile. A published "
            "release never changes: withdraw it, then publish a new "
            "version:\n" + "\n".join(found)
        )
    return published


def report(release: Release, expected: Expected, *, latest: bool) -> None:
    """Print what was published."""
    role = "the latest release" if latest else "not the latest release"
    print(
        f"Published {expected.tag}, {role}, with {len(expected.digests)} "
        f"assets: {release['html_url']}"
    )
    if not release.get("immutable"):
        print(
            f"Warning: {expected.tag} is not immutable; enable immutable "
            "releases in the settings of the repository."
        )


def reconcile(expected: Expected, commit: str) -> None:
    """Leave the expected release published, or raise PublishError."""
    tagged = tagged_commit(expected.repository, expected.tag)
    if tagged != commit:
        raise PublishError(
            f"{expected.tag} names {tagged} on GitHub, not {commit}"
        )
    every = [
        release
        for release in releases(expected)
        if release["tag_name"] == expected.tag
    ]
    published = [release for release in every if not release["draft"]]
    if published:
        found = differences(published[0], expected)
        if found:
            raise PublishError(
                f"{expected.tag} is published with other assets. A "
                "published release never changes: publish a new "
                "version:\n" + "\n".join(found)
            )
        print(
            f"{expected.tag} is already published with exactly these "
            f"assets: {published[0]['html_url']}"
        )
        return
    if len(every) > 1:
        names = ", ".join(str(release["id"]) for release in every)
        raise PublishError(
            f"{len(every)} draft releases of {expected.tag} exist ({names}); "
            "delete all but one, then run again"
        )
    draft = every[0] if every else create_draft(expected)
    draft = complete_draft(draft, expected)
    found = differences(draft, expected)
    if found:
        raise PublishError(
            f"the draft of {expected.tag} does not hold the expected "
            "assets; run again:\n" + "\n".join(found)
        )
    others = [
        release
        for release in releases(expected)
        if release["id"] != draft["id"]
    ]
    latest = is_latest(expected, others)
    report(publish(draft, expected, latest=latest), expected, latest=latest)


def expected_release(options: Options) -> Expected:
    """Return the release that the command line describes."""
    version = version_source.parse(options.tag.removeprefix("v"))
    if not options.tag.startswith("v") or version is None:
        raise PublishError(f"{options.tag} is not the tag of a version")
    if version.prerelease != options.prerelease:
        raise PublishError(
            f"--prerelease must be given if and only if {options.tag} "
            "is a release candidate"
        )
    files: dict[str, pathlib.Path] = {}
    for path in options.assets:
        if path.name in files:
            raise PublishError(f"two assets are named {path.name}")
        files[path.name] = path
    return Expected(
        options.repository,
        options.tag,
        version,
        options.notes.read_text(encoding="utf-8"),
        files,
        {name: sha256(path) for name, path in files.items()},
    )


def parse_arguments() -> Options:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--prerelease", action="store_true")
    parser.add_argument("--repository", default=github_ci.REPOSITORY)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--notes", required=True, type=pathlib.Path)
    parser.add_argument("tag")
    parser.add_argument("assets", nargs="+", type=pathlib.Path)
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Publish the release; return the exit status."""
    options = parse_arguments()
    try:
        reconcile(expected_release(options), options.commit)
    except (OSError, PublishError, github_ci.GitHubError) as error:
        print(f"publish_release: {error}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError) as error:
        print(
            f"publish_release: unexpected answer from GitHub: {error!r}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
