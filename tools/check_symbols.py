#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check the symbols of the built libraries against the public interface.

Usage: tools/check_symbols.py [--nm NM] [--readelf READELF] LIBRARY...

The functions declared by the public headers (inc/libxxh3/*.h) and the
global names of the version script (src/libxxh3.map) must be the same
set. In the script, each name belongs to one node, and each node after
the first inherits from an earlier one. Then, for each LIBRARY:
- a shared library (.so) must export exactly that set, each name bound
  to the version of its node, and have the SONAME libxxh3.so.<major>,
  where <major> comes from the version source, cmake/Xxh3Version.cmake;
- a static library (.a) must define the whole set, and every other
  external name it defines must carry a libxxh3 prefix, so that it cannot
  clash with a client's names (reserved names, which the compiler
  generates, are ignored).

llvm-nm and llvm-readelf are preferred because they read every target
architecture; GNU nm and readelf are used otherwise.
"""

import argparse
import dataclasses
import pathlib
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import version_source

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADERS = sorted((ROOT / "inc" / "libxxh3").glob("*.h"))
VERSION_SCRIPT = ROOT / "src" / "libxxh3.map"
INTERNAL_PREFIXES = (
    "xxh3_",
    "scalar_xxh3_",
    "sse2_xxh3_",
    "avx2_xxh3_",
    "avx512_xxh3_",
    "neon_xxh3_",
    "sve2_xxh3_",
    "rvv_xxh3_",
)
# A symbol line of nm's POSIX format starts with the name and the type.
SYMBOL_FIELDS = 2
# A node of the version script: its name, its body and the node that it
# inherits from, if any.
NODE = re.compile(
    r"([A-Za-z0-9_.]+)\s*\{(.*?)\}\s*([A-Za-z0-9_.]*)\s*;", re.DOTALL
)
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Options(argparse.Namespace):
    """The parsed command line."""

    nm: str | None
    readelf: str | None
    libraries: list[pathlib.Path]


@dataclasses.dataclass(frozen=True)
class Binutils:
    """The programs that read the libraries."""

    nm: str
    readelf: str


@dataclasses.dataclass(frozen=True)
class Script:
    """The version script: its nodes in order, and the node of each name."""

    nodes: tuple[str, ...]
    node_of: dict[str, str]
    problems: list[str]


@dataclasses.dataclass(frozen=True)
class Interface:
    """The public functions, the version nodes and the node of each name."""

    functions: frozenset[str]
    nodes: frozenset[str]
    node_of: dict[str, str]


def tool(preferred: str, fallback: str, given: str | None) -> str:
    """Return the given tool, else the first one found on the PATH."""
    if given:
        return given
    for name in (preferred, fallback):
        if shutil.which(name):
            return name
    sys.exit(f"check_symbols: neither {preferred} nor {fallback} found")


def header_functions() -> set[str]:
    """Return the names of the functions declared by the public headers."""
    names: set[str] = set()
    for header in HEADERS:
        text = re.sub(
            r"/\*.*?\*/",
            " ",
            header.read_text(encoding="utf-8"),
            flags=re.DOTALL,
        )
        names |= set(re.findall(r"\b(xxh3_[a-z0-9_]+)\s*\(", text))
    return names


def read_script(path: pathlib.Path = VERSION_SCRIPT) -> Script:
    """Read the nodes of a version script and their global names."""
    text = re.sub(r"/\*.*?\*/", " ", path.read_text("utf-8"), flags=re.DOTALL)
    nodes: list[str] = []
    node_of: dict[str, str] = {}
    problems = []
    for node, body, parent in NODE.findall(text):
        if parent and parent not in nodes:
            problems.append(f"{node} inherits from {parent}, not before it")
        elif nodes and not parent:
            problems.append(f"{node} inherits from no node")
        nodes.append(node)
        match = re.search(r"global:(.*?)(?:local:|$)", body, flags=re.DOTALL)
        for name in re.findall(
            r"([a-z0-9_]+)\s*;", match.group(1) if match else ""
        ):
            if name in node_of:
                problems.append(
                    f"{name} is in both {node_of[name]} and {node}"
                )
            else:
                node_of[name] = node
    return Script(tuple(nodes), node_of, problems)


def defined_symbols(
    nm: str, library: pathlib.Path, *, dynamic: bool
) -> dict[str, str]:
    """Map each defined external symbol of a library to its version."""
    command = [nm, "--defined-only", "--extern-only", "--format=posix"]
    if dynamic:
        command.append("--dynamic")
    output = subprocess.run(
        [*command, str(library)], check=True, capture_output=True, text=True
    ).stdout
    symbols = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < SYMBOL_FIELDS or line.endswith(":"):
            continue
        name, _, version = fields[0].partition("@")
        symbols[name] = version.lstrip("@")
    return symbols


def soname_problem(
    readelf: str, library: pathlib.Path, major: str
) -> str | None:
    """Return a problem unless the SONAME is libxxh3.so.<major>."""
    dynamic = subprocess.run(
        [readelf, "--dynamic", str(library)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    soname = re.search(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]", dynamic)
    wanted = f"libxxh3.so.{major}"
    if soname is None or soname.group(1) != wanted:
        return (
            f"{library.name}: SONAME is "
            f"{soname.group(1) if soname else 'missing'}, "
            f"expected {wanted}"
        )
    return None


def check_shared(
    tools: Binutils,
    library: pathlib.Path,
    interface: Interface,
    major: str,
) -> list[str]:
    """Return the problems of a shared library."""
    api = interface.functions
    symbols = defined_symbols(tools.nm, library, dynamic=True)
    exported = {
        name
        for name in symbols
        if not name.startswith("_") and name not in interface.nodes
    }
    problems = [
        f"{library.name}: exports {name}, not in the API"
        for name in sorted(exported - api)
    ]
    problems.extend(
        f"{library.name}: does not export {name}"
        for name in sorted(api - exported)
    )
    problems.extend(
        f"{library.name}: {name} has version {symbols[name] or 'none'}, "
        f"expected {interface.node_of[name]}"
        for name in sorted(exported & api)
        if symbols[name] != interface.node_of.get(name)
    )
    soname = soname_problem(tools.readelf, library, major)
    if soname is not None:
        problems.append(soname)
    return problems


def check_static(
    nm: str, library: pathlib.Path, api: frozenset[str]
) -> list[str]:
    """Return the problems of a static library."""
    symbols = defined_symbols(nm, library, dynamic=False)
    problems = [
        f"{library.name}: does not define {name}"
        for name in sorted(api - set(symbols))
    ]
    # Reserved names belong to the compiler, such as the i686 PIC thunks
    # __x86.get_pc_thunk.*.
    problems.extend(
        f"{library.name}: external name {name} lacks a libxxh3 prefix"
        for name in sorted(symbols)
        if not name.startswith((*INTERNAL_PREFIXES, "_"))
    )
    return problems


def check_library(
    tools: Binutils, library: pathlib.Path, interface: Interface
) -> list[str]:
    """Return the problems of a static or shared library."""
    if library.suffix == ".a":
        return check_static(tools.nm, library, interface.functions)
    if ".so" in library.suffixes:
        try:
            major = str(version_source.read().major)
        except version_source.SourceError as error:
            return [f"{library.name}: no SONAME to expect: {error}"]
        return check_shared(tools, library, interface, major)
    return [f"{library}: neither .a nor .so"]


def parse_arguments() -> Options:
    """Parse the command line; exit with status 2 when it is invalid."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument("--nm")
    parser.add_argument("--readelf")
    parser.add_argument("libraries", nargs="+", type=pathlib.Path)
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Check the libraries given on the command line; return the status."""
    options = parse_arguments()
    tools = Binutils(
        nm=tool("llvm-nm", "nm", options.nm),
        readelf=tool("llvm-readelf", "readelf", options.readelf),
    )

    api = header_functions()
    script = read_script()
    names = set(script.node_of)
    problems = [f"libxxh3.map: {problem}" for problem in script.problems]
    problems.extend(
        f"libxxh3.map: {name} is declared but not exported"
        for name in sorted(api - names)
    )
    problems.extend(
        f"libxxh3.map: {name} is exported but not declared"
        for name in sorted(names - api)
    )
    interface = Interface(
        frozenset(api), frozenset(script.nodes), script.node_of
    )
    for library in options.libraries:
        problems += check_library(tools, library, interface)
    for problem in problems:
        print(f"check_symbols: {problem}", file=sys.stderr)
    print(
        f"check_symbols: {len(api)} API functions, "
        f"{len(options.libraries)} libraries, {len(problems)} problems",
        file=sys.stderr,
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
