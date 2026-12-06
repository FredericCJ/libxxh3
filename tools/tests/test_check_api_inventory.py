# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Tests of check_api_inventory.py, on small headers and Doxygen XML."""

import pathlib
import subprocess
import sys

import pytest

import check_api_inventory
import check_symbols

ROOT = check_api_inventory.ROOT
TOOL = ROOT / "tools" / "check_api_inventory.py"

HEADER = """\
/** @file */
#ifndef LIBXXH3_T_H
#define LIBXXH3_T_H
/* xxh3_mentioned_only (in a comment) is not declared. */
#define XXH3_SIZE (8U)
typedef unsigned _BitInt(64) xxh3_u64_t;
typedef enum
{
    XXH3_STATUS_OK = 0, /**< Fine. */
    XXH3_STATUS_BAD     /**< Not fine. */
} xxh3_status_t;
typedef struct
{
    xxh3_u64_t low; /**< Low half. */
} xxh3_pair_t;
[[nodiscard]] xxh3_status_t xxh3_old (xxh3_u64_t * p_out);
[[nodiscard]] xxh3_status_t xxh3_new (xxh3_pair_t * p_out);
#endif
"""

SCRIPT = """\
LIBXXH3_1.0 { global: xxh3_old; local: *; };
LIBXXH3_1.1 { global: xxh3_new; } LIBXXH3_1.0;
"""

GROUP = """\
<?xml version="1.0"?>
<doxygen><compounddef id="{key}" kind="group">
<compoundname>{name}</compoundname>{inner}
<sectiondef kind="func">{members}</sectiondef>
</compounddef></doxygen>
"""

MEMBER = """
<memberdef kind="{kind}" id="{name}"><name>{name}</name>
<briefdescription><para>{brief}</para></briefdescription>
<detaileddescription>{since}</detaileddescription>{values}</memberdef>"""

VALUE = """
<enumvalue><name>{name}</name><briefdescription><para>{brief}</para>
</briefdescription></enumvalue>"""

SINCE = '<para><simplesect kind="since"><para>{}</para></simplesect></para>'

CLASS = """\
<?xml version="1.0"?>
<doxygen><compounddef id="{key}" kind="struct">
<briefdescription><para>{brief}</para></briefdescription>
</compounddef></doxygen>
"""


def member(kind: str, name: str, brief: str = "Text.", since: str = "") -> str:
    """Return the XML of one documented member."""
    values = ""
    if kind == "enum":
        values = "".join(
            VALUE.format(name=value, brief="Text.")
            for value in ("XXH3_STATUS_OK", "XXH3_STATUS_BAD")
        )
    return MEMBER.format(
        kind=kind,
        name=name,
        brief=brief,
        since=SINCE.format(since) if since else "",
        values=values,
    )


def complete() -> dict[str, str]:
    """Return the members of a reference that documents everything."""
    return {
        "XXH3_SIZE": member("define", "XXH3_SIZE"),
        "xxh3_u64_t": member("typedef", "xxh3_u64_t"),
        "xxh3_status_t": member("enum", "xxh3_status_t"),
        "xxh3_old": member("function", "xxh3_old"),
        "xxh3_new": member("function", "xxh3_new", since="1.1.0"),
    }


def write_reference(
    xml: pathlib.Path,
    members: dict[str, str],
    *,
    classes: dict[str, str] | None = None,
    stray: bool = False,
) -> None:
    """Write group xxh3_api, its subgroup and the struct compounds."""
    xml.mkdir(parents=True, exist_ok=True)
    classes = {"xxh3_pair_t": "Two halves."} if classes is None else classes
    inner = "".join(
        f'\n<innerclass refid="struct{name}">{name}</innerclass>'
        for name in classes
    )
    (xml / "group__xxh3__api.xml").write_text(
        GROUP.format(
            key="group__xxh3__api",
            name="xxh3_api",
            inner='\n<innergroup refid="group__xxh3__sub">Sub</innergroup>',
            members="",
        ),
        encoding="utf-8",
    )
    (xml / "group__xxh3__sub.xml").write_text(
        GROUP.format(
            key="group__xxh3__sub",
            name="xxh3_sub",
            inner=inner,
            members="".join(members.values()),
        ),
        encoding="utf-8",
    )
    for name, brief in classes.items():
        (xml / f"struct{name}.xml").write_text(
            CLASS.format(key=f"struct{name}", brief=brief), encoding="utf-8"
        )
    if stray:
        (xml / "group__other.xml").write_text(
            GROUP.format(
                key="group__other", name="other", inner="", members=""
            ),
            encoding="utf-8",
        )


def run(
    tmp_path: pathlib.Path, *, script: str = SCRIPT, header: str = HEADER
) -> subprocess.CompletedProcess[str]:
    """Run the tool on the reference in tmp_path/xml."""
    (tmp_path / "t.h").write_text(header, encoding="utf-8")
    (tmp_path / "t.map").write_text(script, encoding="utf-8")
    return subprocess.run(
        [
            sys.executable,
            str(TOOL),
            "--script",
            str(tmp_path / "t.map"),
            "--xml",
            str(tmp_path / "xml"),
            str(tmp_path / "t.h"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def problems(done: subprocess.CompletedProcess[str]) -> list[str]:
    """Return the problems that the tool reported."""
    prefix = "check_api_inventory: "
    return [line.removeprefix(prefix) for line in done.stderr.splitlines()]


def test_a_complete_reference(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete())
    done = run(tmp_path)
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == (
        "check_api_inventory: 2 functions, 1 macros, 3 types, "
        "2 enumerators; 0 problems\n"
    )


@pytest.mark.parametrize(
    ("name", "problem"),
    [
        ("xxh3_u64_t", "type xxh3_u64_t is not in the API reference"),
        ("xxh3_old", "function xxh3_old is not in the API reference"),
        ("XXH3_SIZE", "macro XXH3_SIZE is not in the API reference"),
    ],
)
def test_an_entity_missing_from_the_reference(
    tmp_path: pathlib.Path, name: str, problem: str
) -> None:
    members = complete()
    del members[name]
    write_reference(tmp_path / "xml", members)
    done = run(tmp_path)
    assert done.returncode == 1
    assert problems(done) == [problem]


def test_a_misread_typedef(tmp_path: pathlib.Path) -> None:
    """What Doxygen 1.15 makes of a typedef of a bit-precise integer."""
    members = complete()
    del members["xxh3_u64_t"]
    members["_BitInt"] = member("typedef", "_BitInt")
    write_reference(tmp_path / "xml", members)
    assert problems(run(tmp_path)) == [
        "type xxh3_u64_t is not in the API reference",
        "type _BitInt is documented but no header declares it",
    ]


def test_undescribed_entities(tmp_path: pathlib.Path) -> None:
    members = complete()
    members["XXH3_SIZE"] = member("define", "XXH3_SIZE", brief="")
    write_reference(tmp_path / "xml", members, classes={"xxh3_pair_t": ""})
    assert problems(run(tmp_path)) == [
        "macro XXH3_SIZE has no description",
        "type xxh3_pair_t has no description",
    ]


def test_the_functions_and_the_version_script(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete())
    script = """\
LIBXXH3_1.0 { global: xxh3_old; xxh3_gone; local: *; };
"""
    assert problems(run(tmp_path, script=script)) == [
        "function xxh3_new is not exported by the version script",
        "function xxh3_gone is exported but no header declares it",
    ]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("", "1.1.0", []),
        (
            "",
            "",
            [
                (
                    "function xxh3_new of LIBXXH3_1.1 says since nothing, "
                    "not 1.1.0"
                )
            ],
        ),
        (
            "",
            "1.0.0",
            [("function xxh3_new of LIBXXH3_1.1 says since 1.0.0, not 1.1.0")],
        ),
        (
            "1.0.0",
            "1.1.0",
            [
                (
                    "function xxh3_old of LIBXXH3_1.0 says since "
                    "1.0.0, not nothing"
                )
            ],
        ),
    ],
)
def test_since_follows_the_version_node(
    tmp_path: pathlib.Path, old: str, new: str, expected: list[str]
) -> None:
    members = complete()
    members["xxh3_old"] = member("function", "xxh3_old", since=old)
    members["xxh3_new"] = member("function", "xxh3_new", since=new)
    write_reference(tmp_path / "xml", members)
    assert problems(run(tmp_path)) == expected


def test_an_enumerator_without_description(tmp_path: pathlib.Path) -> None:
    members = complete()
    members["xxh3_status_t"] = members["xxh3_status_t"].replace(
        "<name>XXH3_STATUS_BAD</name><briefdescription><para>Text.",
        "<name>XXH3_STATUS_BAD</name><briefdescription><para>",
    )
    write_reference(tmp_path / "xml", members)
    assert problems(run(tmp_path)) == [
        "enumerator XXH3_STATUS_BAD has no description"
    ]


def test_groups_outside_the_interface(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete(), stray=True)
    assert problems(run(tmp_path)) == ["group other is not under xxh3_api"]


def test_no_interface_group(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete())
    (tmp_path / "xml" / "group__xxh3__api.xml").unlink()
    found = problems(run(tmp_path))
    assert found[0] == f"no group xxh3_api in {tmp_path / 'xml'}"
    assert "group xxh3_sub is not under xxh3_api" not in found


def test_a_missing_struct_compound(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete())
    (tmp_path / "xml" / "structxxh3_pair_t.xml").unlink()
    done = run(tmp_path)
    assert done.returncode == 1
    assert problems(done)[0].startswith("xxh3_pair_t: [Errno 2]")


def test_unreadable_xml(tmp_path: pathlib.Path) -> None:
    write_reference(tmp_path / "xml", complete())
    (tmp_path / "xml" / "group__xxh3__sub.xml").write_text("<doxygen>")
    done = run(tmp_path)
    assert done.returncode == 1
    assert problems(done)[0].startswith("no element found")


def test_usage_error(tmp_path: pathlib.Path) -> None:
    done = subprocess.run(
        [sys.executable, str(TOOL), str(tmp_path / "t.h")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 2
    assert "--xml" in done.stderr


def test_the_inventory_of_the_real_headers() -> None:
    """The parser finds every public entity of the headers, and only those."""
    headers = sorted((ROOT / "inc" / "libxxh3").glob("*.h"))
    found = check_api_inventory.inventory(
        [*headers, ROOT / "inc" / "libxxh3" / "xxh3_version.h.in"]
    )
    script = check_symbols.read_script()
    functions = {name for name, kind in found.items() if kind == "function"}
    assert functions == script.node_of.keys()
    assert sorted(n for n, k in found.items() if k == "type") == [
        "xxh3_backend_t",
        "xxh3_byte_t",
        "xxh3_canonical128_t",
        "xxh3_canonical64_t",
        "xxh3_hash128_t",
        "xxh3_secret_t",
        "xxh3_status_t",
        "xxh3_stream_t",
        "xxh3_u32_t",
        "xxh3_u64_t",
    ]
    counts = [
        list(found.values()).count(kind) for kind in check_api_inventory.KINDS
    ]
    assert counts == [26, 12, 10, 11]
