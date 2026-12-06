#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Write the SPDX 2.3 inventory of the archives of a release.

Usage: tools/make_sbom.py --epoch SECONDS --output FILE
                          [--evidence FILE]... VERSION ARCHIVE...

ARCHIVE are the archives of the release: the sources, the documentation
and a binary package per architecture, named as tools/check_dist.py
expects. The inventory, an SPDX 2.3 JSON document, describes:

- each archive, with its SHA-256 digest and its download location;
- for the sources and the packages, every regular file inside, with its
  SHA-1 and SHA-256 digests, and the package verification code that
  SPDX computes from them. Links and directories are not files;
- the license of what is shipped: MPL-2.0 for the sources and the
  packages, and MPL-2.0 AND MIT for the documentation, whose scripts come
  from Doxygen and jQuery under the MIT license. jQuery is listed as a
  component of the documentation;
- what only built or tested the release, without a license claim: the
  compilers and CMake that built each package (from the CI evidence of
  its package job, given with --evidence), Doxygen (from the
  documentation), the container image of ci/docker/Dockerfile, and the
  xxHash release that the reference tests compare with
  (cmake/Xxh3Oracle.cmake).

SECONDS, such as the commit time, dates the document, so that the same
inputs give the same file. The exit status is 0 on success, 1 when an
input is missing or unreadable, and 2 for a usage error.

SPDX 2.3 rather than 3.0: consumers and scanners widely read 2.3, and
GitHub attests it (https://spdx.dev/Document/v2.3).
"""

import argparse
import dataclasses
import datetime
import hashlib
import json
import pathlib
import re
import sys
import tarfile
from collections.abc import Iterator
from typing import Any

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import check_changelog
import check_dist
import version_source

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCKERFILE = ROOT / "ci" / "docker" / "Dockerfile"
SNAPSHOT = ROOT / "ci" / "apt-snapshot.txt"
ORACLE = ROOT / "cmake" / "Xxh3Oracle.cmake"
SUPPLIER = "Person: FredericCJF"
LICENSE = "MPL-2.0"
DOCS_LICENSE = "MPL-2.0 AND MIT"
NONE = "NOASSERTION"
COPYRIGHT = re.compile(rb"Copyright \(c\) [0-9]{4}(?:-[0-9]{4})? FredericCJF")
JQUERY = re.compile(rb"/\*! jQuery v([0-9][0-9.]*) ")
DOXYGEN = re.compile(rb'<meta name="generator" content="Doxygen ([0-9.]+)"')
COMPILER = re.compile(r"(C|C\+\+) (GNU|Clang) ([0-9][0-9.]*)")
COMPILER_NAMES = {"GNU": "GCC", "Clang": "Clang"}
IMAGE = re.compile(r"^FROM (\S+?):(\S+?)@(sha256:[0-9a-f]{64})$", re.MULTILINE)
ORACLE_FIELD = re.compile(
    r"set\(XXH3_ORACLE_(RELEASE|SHA256|URL)\s+\"?([^\s\")]+)\"?\s*\)"
)
DESCRIPTION = (__doc__ or "").partition("\n")[0]

Element = dict[str, Any]


class Options(argparse.Namespace):
    """The parsed command line."""

    epoch: int
    output: pathlib.Path
    evidence: list[pathlib.Path]
    version: str
    archives: list[pathlib.Path]


class InventoryError(Exception):
    """An input of the inventory is missing or unreadable."""


@dataclasses.dataclass(frozen=True)
class Member:
    """A regular file of an archive."""

    name: str
    sha1: str
    sha256: str
    head: bytes


@dataclasses.dataclass
class Inventory:
    """The elements of the document, as they are added."""

    version: version_source.Version
    packages: list[Element] = dataclasses.field(default_factory=list)
    files: list[Element] = dataclasses.field(default_factory=list)
    relationships: list[Element] = dataclasses.field(default_factory=list)

    def relate(self, element: str, kind: str, related: str) -> None:
        """Record that element has the relationship kind with related."""
        self.relationships.append(
            {
                "spdxElementId": element,
                "relationshipType": kind,
                "relatedSpdxElement": related,
            }
        )

    def tool(self, name: str, version: str, comment: str) -> str:
        """Add a build or test tool once; return its SPDX identifier."""
        identifier = f"SPDXRef-Tool-{name}-{version}"
        if all(package["SPDXID"] != identifier for package in self.packages):
            self.packages.append(
                {
                    "SPDXID": identifier,
                    "name": name,
                    "versionInfo": version,
                    "downloadLocation": NONE,
                    "filesAnalyzed": False,
                    "licenseConcluded": NONE,
                    "licenseDeclared": NONE,
                    "copyrightText": NONE,
                    "primaryPackagePurpose": "APPLICATION",
                    "comment": comment,
                }
            )
        return identifier


def members(path: pathlib.Path) -> Iterator[Member]:
    """Yield the regular files of a gzip-compressed tar archive."""
    with tarfile.open(path, "r:gz") as archive:
        for info in archive:
            if not info.isfile():
                continue
            stream = archive.extractfile(info)
            if stream is None:
                continue
            data = stream.read()
            yield Member(
                info.name,
                hashlib.sha1(data, usedforsecurity=False).hexdigest(),
                hashlib.sha256(data).hexdigest(),
                data[:4096],
            )


def sha256(path: pathlib.Path) -> str:
    """Return the SHA-256 digest of a file in hexadecimal."""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verification_code(files: list[Member]) -> str:
    """Return the SPDX package verification code of files."""
    joined = "".join(sorted(member.sha1 for member in files))
    return hashlib.sha1(joined.encode(), usedforsecurity=False).hexdigest()


def copyright_text(files: list[Member]) -> str:
    """Return the distinct copyright lines of the files, or NOASSERTION."""
    found = sorted(
        {
            line.decode()
            for member in files
            for line in COPYRIGHT.findall(member.head)
        }
    )
    return "\n".join(found) if found else NONE


def download(version: version_source.Version, name: str) -> str:
    """Return the URL of a release asset."""
    return (
        f"{check_changelog.REPOSITORY}/releases/download/v{version.text}/"
        + name
    )


def spdx_label(asset: check_dist.Asset) -> str:
    """Return the label of an archive in SPDX identifiers: no "_"."""
    return (asset.architecture or asset.kind).replace("_", "-")


def archive_package(
    inventory: Inventory, asset: check_dist.Asset, files: list[Member]
) -> Element:
    """Return the package of an archive; list its files if it has them."""
    name = asset.path.name
    label = spdx_label(asset)
    identifier = f"SPDXRef-Archive-{label}"
    package: Element = {
        "SPDXID": identifier,
        "name": "libxxh3",
        "versionInfo": inventory.version.text,
        "packageFileName": name,
        "supplier": SUPPLIER,
        "downloadLocation": download(inventory.version, name),
        "checksums": [
            {"algorithm": "SHA256", "checksumValue": sha256(asset.path)}
        ],
        "filesAnalyzed": asset.kind != "docs",
        "licenseConcluded": LICENSE,
        "licenseDeclared": LICENSE,
        "copyrightText": copyright_text(files),
        "primaryPackagePurpose": {
            "package": "LIBRARY",
            "sources": "SOURCE",
        }.get(asset.kind, "ARCHIVE"),
    }
    if asset.kind == "docs":
        return package
    package["packageVerificationCode"] = {
        "packageVerificationCodeValue": verification_code(files)
    }
    for index, member in enumerate(sorted(files, key=lambda m: m.name)):
        file_id = f"SPDXRef-File-{label}-{index + 1}"
        inventory.files.append(
            {
                "SPDXID": file_id,
                "fileName": f"./{member.name}",
                "checksums": [
                    {"algorithm": "SHA1", "checksumValue": member.sha1},
                    {"algorithm": "SHA256", "checksumValue": member.sha256},
                ],
            }
        )
        inventory.relate(identifier, "CONTAINS", file_id)
    return package


def document_the_docs(
    inventory: Inventory, package: Element, files: list[Member]
) -> None:
    """Add the license, jQuery and Doxygen of the documentation."""
    package["licenseConcluded"] = DOCS_LICENSE
    package["licenseDeclared"] = DOCS_LICENSE
    package["copyrightText"] = NONE
    package["comment"] = (
        "Pages generated by Doxygen from the MPL-2.0 sources. The scripts "
        "that Doxygen adds, jQuery included, are under the MIT license and "
        "carry the notices of their authors."
    )
    for member in files:
        jquery = JQUERY.match(member.head)
        if member.name.endswith("/jquery.js") and jquery is not None:
            inventory.packages.append(
                {
                    "SPDXID": "SPDXRef-Component-jQuery",
                    "name": "jQuery",
                    "versionInfo": jquery.group(1).decode(),
                    "downloadLocation": NONE,
                    "filesAnalyzed": False,
                    "licenseConcluded": "MIT",
                    "licenseDeclared": "MIT",
                    "copyrightText": "Copyright OpenJS Foundation and other "
                    "contributors",
                    "primaryPackagePurpose": "LIBRARY",
                }
            )
            inventory.relate(
                package["SPDXID"], "CONTAINS", "SPDXRef-Component-jQuery"
            )
        doxygen = DOXYGEN.search(member.head)
        if member.name.endswith("/index.html") and doxygen is not None:
            tool = inventory.tool(
                "Doxygen",
                doxygen.group(1).decode(),
                "Generated the documentation; not shipped.",
            )
            inventory.relate(tool, "BUILD_TOOL_OF", package["SPDXID"])


def package_tools(
    evidence: list[pathlib.Path],
) -> dict[str, set[tuple[str, str]]]:
    """Return the tools of each package job, by architecture."""
    tools: dict[str, set[tuple[str, str]]] = {}
    for path in evidence:
        try:
            facts = json.loads(path.read_text(encoding="utf-8"))
            job = str(facts["job"])
            build = facts["build"]
            compilers = COMPILER.findall(str(build["compilers"]))
            cmake = str(build["cmake"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise InventoryError(
                f"{path}: no build evidence: {error}"
            ) from None
        if not job.startswith("package-"):
            continue
        found = tools.setdefault(job.removeprefix("package-"), set())
        found.update(
            (COMPILER_NAMES[name], version) for _, name, version in compilers
        )
        found.add(("CMake", cmake))
    return tools


def add_package_tools(
    inventory: Inventory,
    archives: list[check_dist.Asset],
    evidence: list[pathlib.Path],
) -> None:
    """Relate each package to the compilers and CMake that built it."""
    tools = package_tools(evidence)
    for asset in archives:
        if asset.kind != "package":
            continue
        if not tools.get(asset.architecture):
            raise InventoryError(
                f"no build evidence of the job package-{asset.architecture}"
            )
        for name, version in sorted(tools[asset.architecture]):
            tool = inventory.tool(
                name,
                version,
                "Built the binary packages in the CI container; not shipped.",
            )
            inventory.relate(
                tool, "BUILD_TOOL_OF", f"SPDXRef-Archive-{spdx_label(asset)}"
            )


def add_environment(inventory: Inventory, archives: list[Element]) -> None:
    """Relate the archives to the container image and the test oracle."""
    image = IMAGE.search(DOCKERFILE.read_text(encoding="utf-8"))
    snapshot = SNAPSHOT.read_text(encoding="utf-8").split()[-1]
    oracle = dict(ORACLE_FIELD.findall(ORACLE.read_text(encoding="utf-8")))
    if image is None or set(oracle) != {"RELEASE", "SHA256", "URL"}:
        raise InventoryError("the image or the test oracle is not pinned")
    environment = inventory.tool(
        image.group(1),
        image.group(2),
        f"The container image {image.group(0).removeprefix('FROM ')}, with "
        f"the packages of the Ubuntu archive snapshot {snapshot}: the "
        "environment of every CI job that built the archives; not shipped.",
    )
    for archive in archives:
        inventory.relate(environment, "BUILD_TOOL_OF", archive["SPDXID"])
    release = oracle["RELEASE"]
    inventory.packages.append(
        {
            "SPDXID": f"SPDXRef-Oracle-xxHash-{release}",
            "name": "xxHash",
            "versionInfo": release,
            "downloadLocation": oracle["URL"].replace(
                "${XXH3_ORACLE_RELEASE}", release
            ),
            "checksums": [
                {"algorithm": "SHA256", "checksumValue": oracle["SHA256"]}
            ],
            "filesAnalyzed": False,
            "licenseConcluded": NONE,
            "licenseDeclared": NONE,
            "copyrightText": NONE,
            "primaryPackagePurpose": "LIBRARY",
            "comment": "The reference implementation that the reference "
            "tests compare every kernel with; not shipped.",
        }
    )
    inventory.relate(
        f"SPDXRef-Oracle-xxHash-{release}",
        "TEST_DEPENDENCY_OF",
        "SPDXRef-Archive-sources",
    )


def classify(
    version: version_source.Version, paths: list[pathlib.Path]
) -> list[check_dist.Asset]:
    """Return the archives, which must include the sources."""
    archives = []
    for path in paths:
        asset = check_dist.classify(path, version)
        if asset is None or asset.kind == "sums":
            raise InventoryError(
                f"{path.name} is not an archive of {version.text}"
            )
        archives.append(asset)
    if not any(asset.kind == "sources" for asset in archives):
        raise InventoryError("the archive of the sources is missing")
    return archives


def inventory_of(options: Options, version: version_source.Version) -> Element:
    """Return the SPDX document of the archives."""
    inventory = Inventory(version)
    archives = classify(version, options.archives)
    described = []
    for asset in sorted(archives, key=lambda asset: asset.path.name):
        files = list(members(asset.path))
        package = archive_package(inventory, asset, files)
        inventory.packages.append(package)
        described.append(package)
        if asset.kind == "docs":
            document_the_docs(inventory, package, files)
    for package in described:
        inventory.relate("SPDXRef-DOCUMENT", "DESCRIBES", package["SPDXID"])
        if package["SPDXID"] != "SPDXRef-Archive-sources":
            inventory.relate(
                package["SPDXID"], "GENERATED_FROM", "SPDXRef-Archive-sources"
            )
    add_package_tools(inventory, archives, options.evidence)
    add_environment(inventory, described)
    created = datetime.datetime.fromtimestamp(options.epoch, datetime.UTC)
    name = f"libxxh3-{version.text}"
    return {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": name,
        "documentNamespace": download(version, f"{name}.spdx.json"),
        "creationInfo": {
            "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "creators": [f"Tool: libxxh3-make_sbom-{version.text}"],
        },
        "packages": inventory.packages,
        "files": inventory.files,
        "relationships": inventory.relationships,
    }


def parse_arguments() -> tuple[Options, version_source.Version]:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--epoch", required=True, type=int)
    parser.add_argument("--output", required=True, type=pathlib.Path)
    parser.add_argument(
        "--evidence", action="append", default=[], type=pathlib.Path
    )
    parser.add_argument("version", metavar="VERSION")
    parser.add_argument(
        "archives", metavar="ARCHIVE", nargs="+", type=pathlib.Path
    )
    options = parser.parse_args(namespace=Options())
    version = version_source.parse(options.version)
    if version is None:
        parser.error(f"{options.version} is not X.Y.Z or X.Y.Z-rc.N")
    return options, version


def main() -> int:
    """Write the inventory; return the exit status."""
    options, version = parse_arguments()
    try:
        document = inventory_of(options, version)
    except (OSError, tarfile.TarError, InventoryError) as error:
        print(f"make_sbom: {error}", file=sys.stderr)
        return 1
    options.output.write_text(
        json.dumps(document, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(
        f"make_sbom: {options.output.name}: {len(document['packages'])} "
        f"packages, {len(document['files'])} files"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
