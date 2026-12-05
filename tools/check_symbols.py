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
set. Then, for each LIBRARY:
- a shared library (.so) must export exactly that set, each name bound
  to a version of the script, and have the SONAME libxxh3.so.<major>;
- a static library (.a) must define the whole set, and every other
  external name it defines must carry a libxxh3 prefix, so that it cannot
  clash with a client's names (reserved names, which the compiler
  generates, are ignored).

llvm-nm and llvm-readelf are preferred because they read every target
architecture; GNU nm and readelf are used otherwise.
"""

import argparse
import pathlib
import re
import shutil
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
HEADERS = sorted((ROOT / "inc" / "libxxh3").glob("*.h"))
VERSION_SCRIPT = ROOT / "src" / "libxxh3.map"
INTERNAL_PREFIXES = ("xxh3_", "scalar_xxh3_", "sse2_xxh3_", "avx2_xxh3_",
                     "avx512_xxh3_", "neon_xxh3_", "sve2_xxh3_",
                     "rvv_xxh3_")


def tool(preferred, fallback, given):
    """Return the given tool, else the first one found on the PATH."""
    if given:
        return given
    for name in (preferred, fallback):
        if shutil.which(name):
            return name
    sys.exit(f"check_symbols: neither {preferred} nor {fallback} found")


def header_functions():
    """Names of the functions declared by the public headers."""
    names = set()
    for header in HEADERS:
        text = re.sub(r"/\*.*?\*/", " ", header.read_text(encoding="utf-8"),
                      flags=re.DOTALL)
        names |= set(re.findall(r"\b(xxh3_[a-z0-9_]+)\s*\(", text))
    return names


def script_names():
    """Global names and version nodes of the version script."""
    text = re.sub(r"/\*.*?\*/", " ", VERSION_SCRIPT.read_text("utf-8"),
                  flags=re.DOTALL)
    nodes = re.findall(r"([A-Z0-9_.]+)\s*\{", text)
    match = re.search(r"global:(.*?)local:", text, flags=re.DOTALL)
    names = set(re.findall(r"([a-z0-9_]+);", match.group(1))) \
        if match else set()
    return names, set(nodes)


def defined_symbols(nm, library, dynamic):
    """Map each defined external symbol of a library to its version."""
    command = [nm, "--defined-only", "--extern-only", "--format=posix"]
    if dynamic:
        command.append("--dynamic")
    output = subprocess.run(command + [str(library)], check=True,
                            capture_output=True, text=True).stdout
    symbols = {}
    for line in output.splitlines():
        fields = line.split()
        if len(fields) < 2 or line.endswith(":"):
            continue
        name, _, version = fields[0].partition("@")
        symbols[name] = version.lstrip("@")
    return symbols


def check_shared(nm, readelf, library, api, nodes, major):
    """Return the problems of a shared library."""
    problems = []
    symbols = defined_symbols(nm, library, dynamic=True)
    exported = {name for name in symbols if not name.startswith("_")
                and name not in nodes}
    for name in sorted(exported - api):
        problems.append(f"{library.name}: exports {name}, not in the API")
    for name in sorted(api - exported):
        problems.append(f"{library.name}: does not export {name}")
    for name in sorted(exported & api):
        if symbols[name] not in nodes:
            problems.append(f"{library.name}: {name} has version "
                            f"{symbols[name] or 'none'}")
    dynamic = subprocess.run([readelf, "--dynamic", str(library)],
                             check=True, capture_output=True,
                             text=True).stdout
    soname = re.search(r"\(SONAME\)\s+Library soname: \[([^\]]+)\]",
                       dynamic)
    wanted = f"libxxh3.so.{major}"
    if soname is None or soname.group(1) != wanted:
        problems.append(f"{library.name}: SONAME is "
                        f"{soname.group(1) if soname else 'missing'}, "
                        f"expected {wanted}")
    return problems


def check_static(nm, library, api):
    """Return the problems of a static library."""
    problems = []
    symbols = defined_symbols(nm, library, dynamic=False)
    for name in sorted(api - set(symbols)):
        problems.append(f"{library.name}: does not define {name}")
    for name in sorted(symbols):
        # Reserved names belong to the compiler, such as the i686 PIC
        # thunks __x86.get_pc_thunk.*.
        if not name.startswith(INTERNAL_PREFIXES + ("_",)):
            problems.append(f"{library.name}: external name {name} lacks a "
                            "libxxh3 prefix")
    return problems


def major_version():
    """XXH3_VERSION_MAJOR from the public header."""
    text = (ROOT / "inc" / "libxxh3" / "xxh3.h").read_text("utf-8")
    return re.search(r"#define XXH3_VERSION_MAJOR \(([0-9]+)U\)",
                     text).group(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--nm")
    parser.add_argument("--readelf")
    parser.add_argument("libraries", nargs="+", type=pathlib.Path)
    options = parser.parse_args()
    nm = tool("llvm-nm", "nm", options.nm)
    readelf = tool("llvm-readelf", "readelf", options.readelf)

    api = header_functions()
    names, nodes = script_names()
    problems = []
    for name in sorted(api - names):
        problems.append(f"libxxh3.map: {name} is declared but not exported")
    for name in sorted(names - api):
        problems.append(f"libxxh3.map: {name} is exported but not declared")
    for library in options.libraries:
        if library.suffix == ".a":
            problems += check_static(nm, library, api)
        elif ".so" in library.suffixes:
            problems += check_shared(nm, readelf, library, api, nodes,
                                     major_version())
        else:
            problems.append(f"{library}: neither .a nor .so")
    for problem in problems:
        print(f"check_symbols: {problem}", file=sys.stderr)
    print(f"check_symbols: {len(api)} API functions, "
          f"{len(options.libraries)} libraries, {len(problems)} problems",
          file=sys.stderr)
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
