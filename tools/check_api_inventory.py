#!/usr/bin/env python3
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Check the API reference against the headers and the version script.

Usage: tools/check_api_inventory.py [--script FILE] --xml DIR HEADER...

The HEADERs are the public headers as installed, the generated version
header included. Read as text, without their comments, they give an
inventory of the public interface:
- functions: the xxh3_ names that a declaration follows with "(";
- macros: the XXH3_ names of #define directives;
- types: the xxh3_..._t names that a typedef declares;
- enumerators: the XXH3_ names inside an enum body.

DIR is the XML output of Doxygen. The reference is what the group xxh3_api
and its subgroups document. The check reports:
- an entity of the inventory that no group documents, or that is
  documented without a description;
- an entity that a group documents but no header declares;
- a function that the version script (src/libxxh3.map by default) does not
  export, or an exported function that no header declares;
- a function of a later node of the version script, LIBXXH3_X.Y, whose
  documentation does not say "@since X.Y.0", or a function of the first
  node that has a "@since".
Doxygen's own warnings cannot see these problems: an entity that it
misreads, such as a typedef of a bit-precise integer, goes unreported.
"""

import argparse
import dataclasses
import pathlib
import re
import sys
import xml.etree.ElementTree as ET

import check_symbols

ROOT = check_symbols.ROOT
TOP_GROUP = "xxh3_api"
NODE_VERSION = re.compile(r"LIBXXH3_(\d+)\.(\d+)")
KINDS = ("function", "macro", "type", "enumerator")
DESCRIPTION = (__doc__ or "").partition("\n")[0]


class Options(argparse.Namespace):
    """Command-line options."""

    script: pathlib.Path
    xml: pathlib.Path
    headers: list[pathlib.Path]


@dataclasses.dataclass(frozen=True)
class Entry:
    """One documented entity.

    Its kind, whether it is described, and the version that its @since
    gives, if any.
    """

    kind: str
    described: bool
    since: str


def uncommented(path: pathlib.Path) -> str:
    """Return the text of a header without its comments."""
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", " ", text)


def inventory(headers: list[pathlib.Path]) -> dict[str, str]:
    """Return the kind of each public entity that the headers declare."""
    found: dict[str, str] = {}
    for header in headers:
        text = uncommented(header)
        for name in re.findall(r"#\s*define\s+(XXH3_\w+)", text):
            found[name] = "macro"
        for body in re.findall(r"\benum\b[^{;]*\{(.*?)\}", text, re.DOTALL):
            for name in re.findall(r"\b(XXH3_\w+)", body):
                found[name] = "enumerator"
        for name in re.findall(r"\b(xxh3_\w+_t)\s*;", text):
            found[name] = "type"
        for name in re.findall(r"\b(xxh3_[a-z0-9_]+)\s*\(", text):
            found[name] = "function"
    return found


def parse(path: pathlib.Path) -> ET.Element | None:
    """Return the compound that a Doxygen XML file defines, if any."""
    # The XML is Doxygen's output for this build, not untrusted data, and
    # xml.etree never resolves external entities. The tools use only the
    # standard library, which has no defusedxml.
    tree = ET.parse(path)  # noqa: S314
    return tree.getroot().find("compounddef")


def described(element: ET.Element) -> bool:
    """Tell whether an XML element has a brief or detailed description."""
    return any(
        "".join(part.itertext()).strip()
        for tag in ("briefdescription", "detaileddescription")
        if (part := element.find(tag)) is not None
    )


def since_of(element: ET.Element) -> str:
    """Return the text of the @since of a member, or ""."""
    for section in element.iter("simplesect"):
        if section.get("kind") == "since":
            return "".join(section.itertext()).strip()
    return ""


def group_entries(
    root: ET.Element, xml: pathlib.Path
) -> tuple[dict[str, Entry], list[str]]:
    """Return what one group documents, and its problems."""
    entries: dict[str, Entry] = {}
    problems: list[str] = []
    kinds = {
        "function": "function",
        "define": "macro",
        "typedef": "type",
        "enum": "type",
    }
    for member in root.iter("memberdef"):
        name = member.findtext("name", "")
        kind = kinds.get(member.get("kind", ""), member.get("kind", ""))
        entries[name] = Entry(kind, described(member), since_of(member))
        for value in member.findall("enumvalue"):
            entries[value.findtext("name", "")] = Entry(
                "enumerator", described(value), ""
            )
    for inner in root.iter("innerclass"):
        path = xml / f"{inner.get('refid', '')}.xml"
        try:
            compound = parse(path)
        except (OSError, ET.ParseError) as error:
            problems.append(f"{inner.text}: {error}")
            continue
        entries[inner.text or ""] = Entry(
            "type", compound is not None and described(compound), ""
        )
    return entries, problems


def reference(xml: pathlib.Path) -> tuple[dict[str, Entry], list[str]]:
    """Return what xxh3_api and its subgroups document, and the problems."""
    groups: dict[str, ET.Element] = {}
    for path in sorted(xml.glob("group__*.xml")):
        compound = parse(path)
        if compound is not None:
            groups[compound.get("id", "")] = compound
    names = {
        compound.findtext("compoundname", ""): key
        for key, compound in groups.items()
    }
    if TOP_GROUP not in names:
        return {}, [f"no group {TOP_GROUP} in {xml}"]
    entries: dict[str, Entry] = {}
    problems: list[str] = []
    pending = [names[TOP_GROUP]]
    seen: set[str] = set()
    while pending:
        key = pending.pop()
        if key in seen or key not in groups:
            continue
        seen.add(key)
        found, trouble = group_entries(groups[key], xml)
        entries |= found
        problems += trouble
        pending += [
            inner.get("refid", "") for inner in groups[key].iter("innergroup")
        ]
    outside = sorted(
        groups[key].findtext("compoundname", "")
        for key in groups.keys() - seen
    )
    problems += [f"group {name} is not under {TOP_GROUP}" for name in outside]
    return entries, problems


def expected_since(node: str, first: str) -> str:
    """Return the @since that a function of a node must carry."""
    match = NODE_VERSION.fullmatch(node)
    if node == first or match is None:
        return ""
    return f"{match.group(1)}.{match.group(2)}.0"


def check(
    declared: dict[str, str],
    documented: dict[str, Entry],
    script: check_symbols.Script,
) -> list[str]:
    """Compare the inventory, the reference and the version script."""
    problems = list(script.problems)
    for name, kind in sorted(declared.items()):
        entry = documented.get(name)
        if entry is None:
            problems.append(f"{kind} {name} is not in the API reference")
        elif not entry.described:
            problems.append(f"{kind} {name} has no description")
    problems += [
        f"{entry.kind} {name} is documented but no header declares it"
        for name, entry in sorted(documented.items())
        if name not in declared
    ]
    functions = {name for name, kind in declared.items() if kind == "function"}
    problems += [
        f"function {name} is not exported by the version script"
        for name in sorted(functions - script.node_of.keys())
    ]
    problems += [
        f"function {name} is exported but no header declares it"
        for name in sorted(script.node_of.keys() - functions)
    ]
    first = script.nodes[0] if script.nodes else ""
    for name in sorted(functions & script.node_of.keys()):
        entry = documented.get(name)
        wanted = expected_since(script.node_of[name], first)
        if entry is not None and entry.since != wanted:
            problems.append(
                f"function {name} of {script.node_of[name]} says since "
                f"{entry.since or 'nothing'}, not {wanted or 'nothing'}"
            )
    return problems


def parse_arguments() -> Options:
    """Parse the command line."""
    parser = argparse.ArgumentParser(description=DESCRIPTION)
    parser.add_argument(
        "--script",
        type=pathlib.Path,
        default=check_symbols.VERSION_SCRIPT,
        help="version script (default: src/libxxh3.map)",
    )
    parser.add_argument(
        "--xml", type=pathlib.Path, required=True, help="Doxygen XML output"
    )
    parser.add_argument(
        "headers", nargs="+", type=pathlib.Path, help="public header"
    )
    return parser.parse_args(namespace=Options())


def main() -> int:
    """Run the check; return 0 when the reference matches, else 1."""
    options = parse_arguments()
    try:
        declared = inventory(options.headers)
        documented, problems = reference(options.xml)
        script = check_symbols.read_script(options.script)
    except (OSError, ET.ParseError) as error:
        print(f"check_api_inventory: {error}", file=sys.stderr)
        return 1
    problems += check(declared, documented, script)
    for problem in problems:
        print(f"check_api_inventory: {problem}", file=sys.stderr)
    counts = ", ".join(
        f"{sum(kind == wanted for kind in declared.values())} {wanted}s"
        for wanted in KINDS
    )
    print(f"check_api_inventory: {counts}; {len(problems)} problems")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
