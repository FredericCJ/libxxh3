#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check that every release asset carries the same full version.

Usage: tools/check_dist.py [--release] VERSION ASSET...

VERSION is a full version, such as 1.1.0 or 1.1.0-rc.1. Each ASSET is
checked according to its name:
- libxxh3-VERSION-linux-ARCH.tar.gz, a binary package: one root directory
  named like the archive; include/libxxh3/xxh3_version.h defines the
  numbers of VERSION and XXH3_VERSION_STRING "VERSION"; the pkg-config
  file and the CMake package version file give MAJOR.MINOR.PATCH; the
  shared library is libxxh3.so.MAJOR.MINOR.PATCH, linked from
  libxxh3.so.MAJOR, itself linked from libxxh3.so;
- libxxh3-VERSION-docs-html.tar.gz, the documentation: one root directory
  named like the archive, whose index.html shows VERSION as the project
  number;
- libxxh3-VERSION-src.tar.gz, the sources: one root directory,
  libxxh3-VERSION, whose cmake/Xxh3Version.cmake declares VERSION;
- libxxh3-VERSION.spdx.json, the SPDX 2.3 inventory that
  tools/make_sbom.py writes: its name, namespace and packages give
  VERSION; it lists each archive given with its SHA-256 digest, and only
  those; for the sources and the packages, its files are exactly the
  regular files of the archive, with their SHA-256 digests;
- libxxh3-VERSION-compliance.md (tools/compliance_summary.py) and
  libxxh3-VERSION-validation.md (tools/validation_report.py render): the
  heading names VERSION and the next paragraph the commit; when both are
  given, the commit is the same;
- SHA256SUMS: one line for each other asset given, with its digest.
Any other name is a problem. With --release, the assets must be exactly
those of a release: the packages for x86_64, aarch64 and riscv64, the
documentation, the sources, the inventory, the compliance summary, the
validation report and SHA256SUMS.

The archives are read, never extracted. Each problem is printed on
standard error; the exit status is 1 when there is any, and 2 for a
usage error.
"""

import argparse
import dataclasses
import hashlib
import json
import pathlib
import re
import sys
import tarfile
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import version_source

ARCHITECTURES = ("x86_64", "aarch64", "riscv64")
SUMS = "SHA256SUMS"
SBOM_SUFFIX = ".spdx.json"
# The reports of a release: their kind, and the subject of their heading.
REPORTS = {"compliance": "Compliance", "validation": "Validation"}
REPORT_COMMIT = re.compile(r"Commit `([0-9a-f]{40})`")
ARCHIVE_SUFFIX = ".tar.gz"
# The installed library directory: lib, lib64 or lib/<multiarch>.
LIBDIR = r"lib[^/]*(?:/[^/]+)?"
PROJECT_NUMBER = re.compile(r'<span id="projectnumber">([^<]*)</span>')
SUM_LINE = re.compile(r"([0-9a-f]{64}) [ *](.+)")
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Options(argparse.Namespace):
    """The parsed command line."""

    release: bool
    version: str
    assets: list[pathlib.Path]


@dataclasses.dataclass(frozen=True)
class Asset:
    """An asset of a release: its kind and, for a package, its architecture."""

    path: pathlib.Path
    kind: str
    architecture: str = ""


def asset_names(version: version_source.Version) -> dict[str, Asset]:
    """Return the assets of a release of version, by name.

    The paths of the assets are their names.
    """
    stem = f"libxxh3-{version.text}"
    assets = [
        Asset(
            pathlib.Path(f"{stem}-linux-{architecture}{ARCHIVE_SUFFIX}"),
            "package",
            architecture,
        )
        for architecture in ARCHITECTURES
    ]
    assets.append(
        Asset(pathlib.Path(f"{stem}-docs-html{ARCHIVE_SUFFIX}"), "docs")
    )
    assets.append(
        Asset(pathlib.Path(f"{stem}-src{ARCHIVE_SUFFIX}"), "sources")
    )
    assets.append(Asset(pathlib.Path(f"{stem}{SBOM_SUFFIX}"), "sbom"))
    assets.extend(
        Asset(pathlib.Path(f"{stem}-{kind}.md"), kind) for kind in REPORTS
    )
    assets.append(Asset(pathlib.Path(SUMS), "sums"))
    return {asset.path.name: asset for asset in assets}


def classify(
    path: pathlib.Path, version: version_source.Version
) -> Asset | None:
    """Return the asset that path is, by its name, or None."""
    known = asset_names(version).get(path.name)
    if known is not None:
        return dataclasses.replace(known, path=path)
    package = re.fullmatch(
        rf"libxxh3-{re.escape(version.text)}-linux-([a-z0-9_]+)"
        + re.escape(ARCHIVE_SUFFIX),
        path.name,
    )
    if package is not None:
        return Asset(path, "package", package.group(1))
    return None


def root_problems(name: str, members: list[str], root: str) -> list[str]:
    """Return a problem unless every member is under the root directory."""
    stray = sorted(
        member
        for member in members
        if member != root and not member.startswith(f"{root}/")
    )
    unsafe = sorted(
        member
        for member in members
        if member.startswith("/") or ".." in member.split("/")
    )
    problems = []
    if stray:
        problems.append(f"{name}: {stray[0]} is outside {root}/")
    if unsafe:
        problems.append(f"{name}: unsafe member name {unsafe[0]}")
    return problems


def text_of(archive: tarfile.TarFile, member: str) -> str | None:
    """Return the text of a regular file of an archive, or None."""
    try:
        info = archive.getmember(member)
    except KeyError:
        return None
    stream = archive.extractfile(info) if info.isfile() else None
    if stream is None:
        return None
    with stream:
        return stream.read().decode("utf-8", errors="replace")


def matching(archive: tarfile.TarFile, pattern: str) -> list[tarfile.TarInfo]:
    """Return the members whose whole name matches pattern."""
    return [
        info
        for info in archive.getmembers()
        if re.fullmatch(pattern, info.name) is not None
    ]


def one_text(
    archive: tarfile.TarFile, name: str, pattern: str, what: str
) -> tuple[str | None, list[str]]:
    """Return the text of the single file that matches, or a problem."""
    found = [info for info in matching(archive, pattern) if info.isfile()]
    if len(found) != 1:
        return None, [f"{name}: {len(found)} {what} instead of 1"]
    return text_of(archive, found[0].name), []


def header_problems(
    name: str, text: str | None, version: version_source.Version
) -> list[str]:
    """Return the problems of the version macros of a packaged header."""
    if text is None:
        return [f"{name}: no include/libxxh3/xxh3_version.h"]
    found = dict(
        re.findall(r"^#define (XXH3_VERSION_\w+) (.+)$", text, re.MULTILINE)
    )
    expected = {
        "XXH3_VERSION_MAJOR": f"({version.major}U)",
        "XXH3_VERSION_MINOR": f"({version.minor}U)",
        "XXH3_VERSION_PATCH": f"({version.patch}U)",
        "XXH3_VERSION_STRING": f'"{version.text}"',
    }
    return [
        f"{name}: xxh3_version.h defines {macro} {found.get(macro, 'nothing')}"
        f", expected {value}"
        for macro, value in expected.items()
        if found.get(macro) != value
    ]


def library_problems(
    archive: tarfile.TarFile, name: str, root: str, core: str, major: int
) -> list[str]:
    """Return the problems of the shared library and its links."""
    links = {
        pathlib.PurePosixPath(info.name).name: info
        for info in matching(
            archive, rf"{re.escape(root)}/{LIBDIR}/libxxh3\.so.*"
        )
    }
    expected = [
        (f"libxxh3.so.{core}", None),
        (f"libxxh3.so.{major}", f"libxxh3.so.{core}"),
        ("libxxh3.so", f"libxxh3.so.{major}"),
    ]
    problems = [
        f"{name}: unexpected shared library {library}"
        for library in sorted(set(links) - {item for item, _ in expected})
    ]
    for library, target in expected:
        info = links.get(library)
        if info is None:
            problems.append(f"{name}: no {library}")
        elif target is None and not info.isfile():
            problems.append(f"{name}: {library} is not a regular file")
        elif target is not None and (
            not info.issym() or info.linkname != target
        ):
            problems.append(f"{name}: {library} is not a link to {target}")
    return problems


def check_package(
    asset: Asset, archive: tarfile.TarFile, version: version_source.Version
) -> list[str]:
    """Return the problems of a binary package."""
    name = asset.path.name
    root = name.removesuffix(ARCHIVE_SUFFIX)
    prefix = re.escape(root)
    header = text_of(archive, f"{root}/include/libxxh3/xxh3_version.h")
    problems = header_problems(name, header, version)
    pkgconfig, found = one_text(
        archive,
        name,
        rf"{prefix}/{LIBDIR}/pkgconfig/libxxh3\.pc",
        "pkg-config files",
    )
    problems.extend(found)
    if pkgconfig is not None and not re.search(
        rf"^Version: {re.escape(version.core)}$", pkgconfig, re.MULTILINE
    ):
        problems.append(f"{name}: libxxh3.pc is not Version: {version.core}")
    config, found = one_text(
        archive,
        name,
        rf"{prefix}/{LIBDIR}/cmake/libxxh3/libxxh3ConfigVersion\.cmake",
        "CMake package version files",
    )
    problems.extend(found)
    if config is not None and (
        f'set(PACKAGE_VERSION "{version.core}")' not in config
    ):
        problems.append(
            f"{name}: libxxh3ConfigVersion.cmake is not {version.core}"
        )
    problems.extend(
        library_problems(archive, name, root, version.core, version.major)
    )
    return problems


def check_docs(
    asset: Asset, archive: tarfile.TarFile, version: version_source.Version
) -> list[str]:
    """Return the problems of the documentation archive."""
    name = asset.path.name
    root = name.removesuffix(ARCHIVE_SUFFIX)
    index = text_of(archive, f"{root}/index.html")
    if index is None:
        return [f"{name}: no index.html"]
    match = PROJECT_NUMBER.search(index)
    number = (
        match.group(1).replace("&#160;", " ").strip() if match else "nothing"
    )
    if number != version.text:
        return [f"{name}: the project number is {number}"]
    return []


def check_sources(
    asset: Asset, archive: tarfile.TarFile, version: version_source.Version
) -> list[str]:
    """Return the problems of the source archive."""
    name = asset.path.name
    root = name.removesuffix(f"-src{ARCHIVE_SUFFIX}")
    text = text_of(archive, f"{root}/{version_source.NAME}")
    if text is None:
        return [f"{name}: no {version_source.NAME}"]
    try:
        declared = version_source.declared(text)
    except version_source.SourceError as error:
        return [f"{name}: {error}"]
    if declared != version.text:
        return [f"{name}: {version_source.NAME} declares {declared}"]
    return []


def archive_root(asset: Asset) -> str:
    """Return the root directory that every member must be under."""
    name = asset.path.name
    if asset.kind == "sources":
        return name.removesuffix(f"-src{ARCHIVE_SUFFIX}")
    return name.removesuffix(ARCHIVE_SUFFIX)


CHECKS = {
    "package": check_package,
    "docs": check_docs,
    "sources": check_sources,
}


def check_archive(asset: Asset, version: version_source.Version) -> list[str]:
    """Return the problems of an archive asset."""
    name = asset.path.name
    try:
        with tarfile.open(asset.path, "r:gz") as archive:
            members = [info.name.rstrip("/") for info in archive.getmembers()]
            # Under another root, every file would be reported missing.
            problems = root_problems(name, members, archive_root(asset))
            if not problems:
                problems = CHECKS[asset.kind](asset, archive, version)
    except (OSError, tarfile.TarError):
        return [f"{name}: not a readable gzip-compressed tar archive"]
    return problems


def digest(path: pathlib.Path) -> str:
    """Return the SHA-256 digest of a file in hexadecimal."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_sums(sums: Asset, archives: list[Asset]) -> list[str]:
    """Return the problems of SHA256SUMS against the other assets given."""
    listed: dict[str, str] = {}
    problems = []
    lines = sums.path.read_text(encoding="utf-8").splitlines()
    for number, line in enumerate(lines, start=1):
        match = SUM_LINE.fullmatch(line)
        if match is None or match.group(2) in listed:
            problems.append(f"{SUMS}:{number}: malformed or repeated line")
            continue
        listed[match.group(2)] = match.group(1)
    names = {asset.path.name: asset for asset in archives}
    problems.extend(
        f"{SUMS}: lists {name}, which is not given"
        for name in sorted(set(listed) - set(names))
    )
    problems.extend(
        f"{SUMS}: does not list {name}"
        for name in sorted(set(names) - set(listed))
    )
    problems.extend(
        f"{SUMS}: wrong digest for {name}"
        for name in sorted(set(listed) & set(names))
        if listed[name] != digest(names[name].path)
    )
    return problems


def regular_files(path: pathlib.Path) -> set[tuple[str, str]]:
    """Return the (./name, SHA-256) of the regular files of an archive."""
    found = set()
    with tarfile.open(path, "r:gz") as archive:
        for info in archive:
            stream = archive.extractfile(info) if info.isfile() else None
            if stream is not None:
                data = hashlib.sha256(stream.read()).hexdigest()
                found.add((f"./{info.name}", data))
    return found


def sha256_of(element: dict[str, Any]) -> str | None:
    """Return the SHA-256 checksum of an SPDX package or file, or None."""
    for checksum in element.get("checksums", []):
        if checksum["algorithm"] == "SHA256":
            return str(checksum["checksumValue"])
    return None


def inventoried_files(
    document: dict[str, Any], package: str
) -> set[tuple[str, str | None]]:
    """Return the (name, SHA-256) of the files that a package contains."""
    contained = {
        relationship["relatedSpdxElement"]
        for relationship in document["relationships"]
        if relationship["spdxElementId"] == package
        and relationship["relationshipType"] == "CONTAINS"
    }
    return {
        (element["fileName"], sha256_of(element))
        for element in document.get("files", [])
        if element["SPDXID"] in contained
    }


def sbom_archive_problems(
    name: str,
    document: dict[str, Any],
    version: version_source.Version,
    archives: list[Asset],
) -> list[str]:
    """Return how the packages of the inventory differ from the archives."""
    packages = {
        package["packageFileName"]: package
        for package in document["packages"]
        if "packageFileName" in package
    }
    problems = [
        f"{name}: lists {listed}, which is not given"
        for listed in sorted(set(packages) - {a.path.name for a in archives})
    ]
    for asset in archives:
        package = packages.get(asset.path.name)
        if package is None:
            problems.append(f"{name}: does not list {asset.path.name}")
        elif (package["versionInfo"], sha256_of(package)) != (
            version.text,
            digest(asset.path),
        ):
            problems.append(
                f"{name}: wrong version or digest of {asset.path.name}"
            )
        elif package["filesAnalyzed"] and inventoried_files(
            document, package["SPDXID"]
        ) != regular_files(asset.path):
            problems.append(
                f"{name}: the files of {asset.path.name} differ from the "
                "archive"
            )
    return problems


def check_sbom(
    asset: Asset, version: version_source.Version, archives: list[Asset]
) -> list[str]:
    """Return the problems of the SPDX inventory of the archives."""
    name = asset.path.name
    stem = name.removesuffix(SBOM_SUFFIX)
    try:
        document = json.loads(asset.path.read_text(encoding="utf-8"))
        if (
            document["spdxVersion"],
            document["name"],
            document["documentNamespace"].endswith(f"/v{version.text}/{name}"),
        ) != ("SPDX-2.3", stem, True):
            return [f"{name}: not the SPDX 2.3 inventory of {stem}"]
        return sbom_archive_problems(name, document, version, archives)
    except (OSError, ValueError, tarfile.TarError):
        return [f"{name}: not a readable inventory"]
    except (KeyError, TypeError, AttributeError) as error:
        return [f"{name}: malformed inventory: {error!r}"]


def report_commit(asset: Asset, version: version_source.Version) -> str:
    """Return the commit of a report; raise ValueError if it is not one."""
    lines = asset.path.read_text(encoding="utf-8").splitlines()
    heading, blank, paragraph, *_ = [*lines, "", "", ""]
    expected = f"# {REPORTS[asset.kind]} evidence of libxxh3 {version.text}"
    commit = REPORT_COMMIT.match(paragraph)
    if (heading, blank) != (expected, "") or commit is None:
        raise ValueError(asset.path.name)
    return commit.group(1)


def check_reports(
    reports: list[Asset], version: version_source.Version
) -> list[str]:
    """Return the problems of the compliance and validation reports."""
    problems = []
    commits = {}
    for asset in reports:
        try:
            commits[asset.path.name] = report_commit(asset, version)
        except (OSError, ValueError):
            problems.append(
                f"{asset.path.name}: not the {asset.kind} report of "
                f"libxxh3 {version.text}, with its commit"
            )
    if len(set(commits.values())) > 1:
        problems.append(
            "the reports name different commits: "
            + ", ".join(
                f"{name} {sha}" for name, sha in sorted(commits.items())
            )
        )
    return problems


def check(
    version: version_source.Version,
    paths: list[pathlib.Path],
    *,
    release: bool,
) -> list[str]:
    """Return the problems of the assets of version."""
    problems = []
    assets = []
    for path in paths:
        asset = classify(path, version)
        if asset is None:
            problems.append(
                f"{path.name}: not an asset of libxxh3 {version.text}"
            )
        elif not path.is_file():
            problems.append(f"{path.name}: not found")
        else:
            assets.append(asset)
    if release:
        given = {asset.path.name for asset in assets}
        problems.extend(
            f"missing {name}"
            for name in sorted(asset_names(version))
            if name not in given
        )
    archives = [asset for asset in assets if asset.kind in CHECKS]
    for asset in archives:
        problems.extend(check_archive(asset, version))
    others = [asset for asset in assets if asset.kind != "sums"]
    for asset in assets:
        if asset.kind == "sums":
            problems.extend(check_sums(asset, others))
        elif asset.kind == "sbom":
            problems.extend(check_sbom(asset, version, archives))
    reports = [asset for asset in assets if asset.kind in REPORTS]
    problems.extend(check_reports(reports, version))
    return problems


def parse_arguments() -> tuple[Options, version_source.Version]:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "--release",
        action="store_true",
        help="require exactly the assets of a release",
    )
    parser.add_argument("version", metavar="VERSION")
    parser.add_argument(
        "assets", metavar="ASSET", nargs="+", type=pathlib.Path
    )
    options = parser.parse_args(namespace=Options())
    version = version_source.parse(options.version)
    if version is None:
        parser.error(f"{options.version} is not X.Y.Z or X.Y.Z-rc.N")
    return options, version


def main() -> int:
    """Check the assets given on the command line; return the status."""
    options, version = parse_arguments()
    problems = check(version, options.assets, release=options.release)
    for problem in problems:
        print(f"check_dist: {problem}", file=sys.stderr)
    print(
        f"check_dist: {len(options.assets)} assets of libxxh3 "
        f"{version.text}, {len(problems)} problems",
        file=sys.stderr,
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
