#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Assemble the documentation site from verified builds of each version.

Usage:
  tools/docs_site.py build-info --commit SHA [--run URL] VERSION FILE
  tools/docs_site.py tags < RELEASES
  tools/docs_site.py assemble --commit SHA --dev DIR
                              [--release ARCHIVE]... OUTPUT

build-info writes FILE, a JSON record of the build that the documentation
comes from: the commit, the full version and, in CI, the URL of the run.
The CI docs job writes it into the HTML that it keeps as an artifact,
after the release archive of the documentation is made, so the archive
stays reproducible.

tags reads the releases of the repository, as "gh api --paginate --slurp"
gives them, and prints the tag of each published release whose name is a
version, newest first. Drafts are left out.

assemble builds the site in OUTPUT, which must not exist:
- dev/: the HTML in DIR, which CI built from the commit SHA of main; its
  build-info.json must name SHA. DIR may hold only regular files and
  directories;
- vX.Y.Z/ or vX.Y.Z-rc.N/: the documentation archive of each release,
  libxxh3-X.Y.Z-docs-html.tar.gz, whose members must all be regular files
  or directories under its root directory;
- stable/: a copy of the latest release that is not a release candidate;
- versions.json: every version, newest first, and which one is stable;
- versions.html: the same list, for readers;
- index.html: a redirection to stable/, or to dev/ while no release is
  stable.
The files are read and copied, never run. Exit status: 0 when the site was
assembled, 1 on a problem, 2 on a usage error.
"""

import argparse
import html
import json
import pathlib
import re
import shutil
import sys
import tarfile

DESCRIPTION = (__doc__ or "").partition("\n")[0]
BUILD_INFO = "build-info.json"
ARCHIVE = re.compile(
    r"libxxh3-((\d+)\.(\d+)\.(\d+)(?:-rc\.([1-9]\d*))?)-docs-html\.tar\.gz"
)
SHA = re.compile(r"[0-9a-f]{40}")
# The page of one attempt of a workflow run.
RUN = re.compile(
    r"https://[a-z0-9.-]+/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
    r"/actions/runs/[0-9]+/attempts/[0-9]+"
)
# The fields of a build record; "run" is optional.
RECORD_FIELDS = frozenset({"commit", "run", "version"})


class SiteError(Exception):
    """A problem that stops the assembly."""


class Options(argparse.Namespace):
    """Command-line options."""

    command: str
    commit: str
    run: str
    version: str
    file: pathlib.Path
    dev: pathlib.Path
    releases: list[pathlib.Path]
    output: pathlib.Path


def build_info(commit: str, version: str, run: str) -> str:
    """Return the JSON record of a documentation build."""
    record = {"commit": commit, "version": version}
    if run:
        record["run"] = run
    return json.dumps(record, indent=2, sort_keys=True) + "\n"


def precedence(version: str) -> tuple[int, int, int, int]:
    """Return a sort key that follows Semantic Versioning precedence."""
    match = ARCHIVE.fullmatch(f"libxxh3-{version}-docs-html.tar.gz")
    if match is None:
        message = f"not a version: {version}"
        raise SiteError(message)
    major, minor, patch, candidate = match.group(2, 3, 4, 5)
    # A release candidate comes before its release.
    rank = int(candidate) if candidate else sys.maxsize
    return int(major), int(minor), int(patch), rank


def copy_tree(source: pathlib.Path, target: pathlib.Path) -> None:
    """Copy a directory of regular files and directories, nothing else."""
    for path in sorted(source.rglob("*")):
        relative = path.relative_to(source)
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            message = f"{source}: {relative} is not a regular file"
            raise SiteError(message)
    shutil.copytree(source, target)


def extract(archive: pathlib.Path, version: str, target: pathlib.Path) -> None:
    """Extract a documentation archive, without its root, into target."""
    root = f"libxxh3-{version}-docs-html"
    with tarfile.open(archive, "r:gz") as tar:
        members = []
        for member in tar.getmembers():
            name = member.name.rstrip("/")
            if name == root and member.isdir():
                continue
            if not name.startswith(f"{root}/") or not (
                member.isfile() or member.isdir()
            ):
                message = f"{archive.name}: unexpected member {member.name}"
                raise SiteError(message)
            member.name = name.removeprefix(f"{root}/")
            members.append(member)
        target.mkdir(parents=True)
        # The data filter also refuses absolute names and "..".
        tar.extractall(target, members=members, filter="data")
    if not (target / "index.html").is_file():
        message = f"{archive.name}: no index.html"
        raise SiteError(message)


def dev_record(dev: pathlib.Path, commit: str) -> dict[str, str]:
    """Return the build record of the HTML of main, checked."""
    try:
        record = json.loads((dev / BUILD_INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        message = f"{dev}: no readable {BUILD_INFO}: {error}"
        raise SiteError(message) from error
    if not isinstance(record, dict) or record.get("commit") != commit:
        found = record.get("commit") if isinstance(record, dict) else None
        message = f"{dev}: built from {found}, not from {commit}"
        raise SiteError(message)
    # The record comes with the download: it may hold only the fields
    # that build-info writes, each in its own form.
    unexpected = sorted(str(key) for key in set(record) - RECORD_FIELDS)
    if unexpected:
        message = f"{dev}: unexpected fields: {', '.join(unexpected)}"
        raise SiteError(message)
    version = record.get("version")
    run = record.get("run", "")
    if not isinstance(version, str):
        message = f"{dev}: no version in {BUILD_INFO}"
        raise SiteError(message)
    precedence(version)
    if not isinstance(run, str) or (run and RUN.fullmatch(run) is None):
        message = f"{dev}: not the page of a CI run: {run}"
        raise SiteError(message)
    return {key: str(value) for key, value in record.items()}


def published_tags(pages: object) -> list[str]:
    """Return the version tags of the published releases, newest first."""
    if not isinstance(pages, list) or not all(
        isinstance(page, list) for page in pages
    ):
        message = "not a list of pages of releases"
        raise SiteError(message)
    tags = []
    for release in (item for page in pages for item in page):
        if not isinstance(release, dict) or "tag_name" not in release:
            message = f"not a release: {release!r}"
            raise SiteError(message)
        tag = str(release["tag_name"])
        version = tag.removeprefix("v")
        named = tag.startswith("v") and ARCHIVE.fullmatch(
            f"libxxh3-{version}-docs-html.tar.gz"
        )
        if release.get("draft") is False and named:
            tags.append(tag)
    return sorted(
        tags, key=lambda tag: precedence(tag.removeprefix("v")), reverse=True
    )


def redirect(target: str) -> str:
    """Return a page that sends its reader to target."""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>libxxh3 documentation</title>
<meta http-equiv="refresh" content="0; url={target}">
<link rel="canonical" href="{target}">
</head>
<body>
<p><a href="{target}">libxxh3 documentation</a> (<a href="versions.html">all
versions</a>)</p>
</body>
</html>
"""


def listing(entries: list[dict[str, object]]) -> str:
    """Return a page that lists the versions of the documentation."""
    rows = []
    for entry in entries:
        name = html.escape(str(entry["name"]))
        path = html.escape(str(entry["path"]))
        notes = []
        if entry.get("stable"):
            notes.append("stable")
        if entry.get("prerelease"):
            notes.append("release candidate")
        if "commit" in entry:
            notes.append(f"main at {html.escape(str(entry['commit'])[:12])}")
        if "run" in entry:
            run = html.escape(str(entry["run"]))
            notes.append(f'<a href="{run}">CI run</a>')
        rows.append(
            f'<li><a href="{path}">{name}</a>'
            + (f": {', '.join(notes)}" if notes else "")
            + "</li>"
        )
    items = "\n".join(rows)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>libxxh3 documentation: versions</title>
</head>
<body>
<h1>libxxh3 documentation</h1>
<ul>
{items}
</ul>
</body>
</html>
"""


def assemble(
    commit: str,
    dev: pathlib.Path,
    releases: list[pathlib.Path],
    output: pathlib.Path,
) -> str:
    """Build the site; return a summary of it."""
    if output.exists():
        message = f"{output} exists"
        raise SiteError(message)
    record = dev_record(dev, commit)
    versions: dict[str, pathlib.Path] = {}
    for archive in releases:
        match = ARCHIVE.fullmatch(archive.name)
        if match is None:
            message = f"{archive.name}: not a documentation archive"
            raise SiteError(message)
        if match.group(1) in versions:
            message = f"{archive.name}: version given twice"
            raise SiteError(message)
        versions[match.group(1)] = archive
    newest = sorted(versions, key=precedence, reverse=True)
    stable = next((v for v in newest if "-" not in v), "")
    output.mkdir(parents=True)
    copy_tree(dev, output / "dev")
    for version in newest:
        extract(versions[version], version, output / f"v{version}")
    if stable:
        shutil.copytree(output / f"v{stable}", output / "stable")
    entries: list[dict[str, object]] = [
        {"name": "dev", "path": "dev/", **record}
    ]
    entries += [
        {
            "name": version,
            "path": f"v{version}/",
            "prerelease": "-" in version,
            "stable": version == stable,
        }
        for version in newest
    ]
    (output / "versions.json").write_text(
        json.dumps({"stable": stable, "versions": entries}, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "versions.html").write_text(listing(entries), encoding="utf-8")
    (output / "index.html").write_text(
        redirect("stable/" if stable else "dev/"), encoding="utf-8"
    )
    (output / ".nojekyll").write_text("", encoding="utf-8")
    return (
        f"dev at {commit[:12]}, {len(newest)} releases"
        f", stable {stable or 'none'}"
    )


def parse_arguments() -> Options:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    commands = parser.add_subparsers(dest="command", required=True)
    info = commands.add_parser("build-info", help="record a build")
    info.add_argument("--commit", required=True, help="source commit")
    info.add_argument("--run", default="", help="URL of the CI run")
    info.add_argument("version", help="full version of the build")
    info.add_argument("file", type=pathlib.Path, help="file to write")
    commands.add_parser("tags", help="list the published versions")
    site = commands.add_parser("assemble", help="build the site")
    site.add_argument("--commit", required=True, help="commit of main")
    site.add_argument(
        "--dev", type=pathlib.Path, required=True, help="HTML of main"
    )
    site.add_argument(
        "--release",
        dest="releases",
        type=pathlib.Path,
        action="append",
        default=[],
        help="documentation archive of a release",
    )
    site.add_argument("output", type=pathlib.Path, help="site to create")
    options = parser.parse_args(namespace=Options())
    if options.command != "tags" and not SHA.fullmatch(options.commit):
        parser.error(f"not a commit: {options.commit}")
    run = getattr(options, "run", "")
    if run and RUN.fullmatch(run) is None:
        parser.error(f"not the page of a CI run: {run}")
    return options


def main() -> int:
    """Run a command; return its exit status."""
    options = parse_arguments()
    try:
        if options.command == "tags":
            for tag in published_tags(json.load(sys.stdin)):
                print(tag)
            return 0
        if options.command == "build-info":
            precedence(options.version)
            options.file.write_text(
                build_info(options.commit, options.version, options.run),
                encoding="utf-8",
            )
            summary = f"{options.file}: {options.version} at {options.commit}"
        else:
            summary = assemble(
                options.commit, options.dev, options.releases, options.output
            )
    except (OSError, ValueError, tarfile.TarError, SiteError) as error:
        print(f"docs_site: {error}", file=sys.stderr)
        return 1
    print(f"docs_site: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
