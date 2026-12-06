# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Characterization of tools/check_changelog.py.

Callers: the CI style job and the pre-commit hook (no argument), the
release workflow (--notes VERSION > notes.md), and check_release.py and
release.py, which import check() and notes().
"""

import pathlib
import re

import pytest

import check_changelog
from tests.support import REPOSITORY, Repo, changelog, create_repo, lines

TWO_RELEASES = changelog([("1.1.0", "2026-02-01"), ("1.0.0", "2026-01-01")])

# Line numbers matter: the problems name them.
FULL = f"""\
# Changelog

## [Unreleased]

### Added

- Something new.

## [2.0.0] - 2026-03-01

### Added

- A.

### Changed

- B.

### Deprecated

- C.

### Removed

- D.

### Fixed

- E.

### Security

- F.

## [2.0.0-rc.1] - 2026-02-15

### Fixed

- G.

[unreleased]: {REPOSITORY}/compare/v2.0.0...HEAD
[2.0.0]: {REPOSITORY}/compare/v2.0.0-rc.1...v2.0.0
[2.0.0-rc.1]: {REPOSITORY}/releases/tag/v2.0.0-rc.1
"""

BROKEN = f"""\
Changelog

## [Unreleased]

### Misc

- X.

## [1.2] - 2026-01-01

### Added

- Y.

## [1.1.0] - 2026-02-30

### Fixed

- Z.

### Added

- W.

### Fixed

- V.

## [1.0.0] - 2026-01-01

## [1.0.1] - 2025-12-01

### Added

- U.

[Unreleased]: {REPOSITORY}/compare/v1.1.0...HEAD
[1.1.0]: {REPOSITORY}/compare/v1.0.0...v1.1.0
[1.0.0]: {REPOSITORY}/releases/tag/v1.0.0
[0.9.0]: {REPOSITORY}/releases/tag/v0.9.0
"""

BROKEN_PROBLEMS = [
    "1: the first line must be '# Changelog'",
    "9: release heading is not '## [X.Y.Z] - YYYY-MM-DD'",
    "15: invalid date 2026-02-30",
    "31: 1.0.1 is not older than 1.0.0",
    "5: unknown change type 'Misc'",
    # Only the previous heading is compared: the second Fixed passes.
    "21: Added is repeated or out of the Keep a Changelog order",
    "29: release without changes",
    f"39: link [1.0.0] should be {REPOSITORY}/compare/v1.0.1...v1.0.0",
    f"missing link definition [1.0.1]: {REPOSITORY}/releases/tag/v1.0.1",
    "40: link [0.9.0] has no section",
]


def test_valid_changelogs() -> None:
    assert check_changelog.check(TWO_RELEASES, None) == []
    assert check_changelog.check(FULL, None) == []


def test_release_must_be_the_latest() -> None:
    assert check_changelog.check(TWO_RELEASES, "1.1.0") == []
    assert check_changelog.check(TWO_RELEASES, "1.0.0") == [
        "1.0.0 is not the latest release section"
    ]


def test_release_option_without_any_release() -> None:
    assert check_changelog.check(changelog(), "1.0.0") == [
        "1.0.0 is not the latest release section"
    ]


def test_only_unreleased_links_to_main() -> None:
    assert check_changelog.check(changelog(), None) == []
    text = changelog().replace("commits/main", "compare/v0.1.0...HEAD")
    assert check_changelog.check(text, None) == [
        f"7: link [unreleased] should be {REPOSITORY}/commits/main"
    ]


def test_every_problem_is_reported_in_order() -> None:
    assert check_changelog.check(BROKEN, None) == BROKEN_PROBLEMS


@pytest.mark.parametrize(
    ("text", "problems"),
    [
        (
            "",
            [
                "1: the first line must be '# Changelog'",
                "the first section must be '## [Unreleased]'",
            ],
        ),
        (
            "# Changes\n",
            [
                "1: the first line must be '# Changelog'",
                "the first section must be '## [Unreleased]'",
            ],
        ),
        (
            "# Changelog\n\n## [1.0.0] - 2026-01-01\n",
            ["the first section must be '## [Unreleased]'"],
        ),
        (
            "# Changelog\n\n## [unreleased]\n",
            ["the first section must be '## [Unreleased]'"],
        ),
    ],
)
def test_unreleased_first_or_nothing_else_is_checked(
    text: str, problems: list[str]
) -> None:
    assert check_changelog.check(text, "1.0.0") == problems


def test_link_labels_are_case_insensitive() -> None:
    text = TWO_RELEASES.replace("[unreleased]:", "[UNRELEASED]:")
    assert check_changelog.check(text, None) == []


def test_missing_and_wrong_links() -> None:
    text = TWO_RELEASES.replace(
        f"[1.0.0]: {REPOSITORY}/releases/tag/v1.0.0\n", ""
    ).replace("compare/v1.1.0...HEAD", "compare/v1.0.0...HEAD")
    assert check_changelog.check(text, None) == [
        f"19: link [unreleased] should be {REPOSITORY}/compare/v1.1.0...HEAD",
        f"missing link definition [1.0.0]: {REPOSITORY}/releases/tag/v1.0.0",
    ]


def test_equal_dates_are_allowed() -> None:
    text = changelog([("1.0.1", "2026-01-01"), ("1.0.0", "2026-01-01")])
    assert check_changelog.check(text, None) == []


def test_repeated_version_is_rejected() -> None:
    text = changelog([("1.0.0", "2026-01-01"), ("1.0.0", "2026-01-01")])
    assert "13: 1.0.0 is not older than 1.0.0" in check_changelog.check(
        text, None
    )


def test_labels_match_whatever_their_case() -> None:
    # As in CommonMark: [1.0.0-RC.1] uses the definition [1.0.0-rc.1].
    text = changelog([("1.0.0-RC.1", "2026-01-01")])
    assert check_changelog.check(text, None) == []
    lower = text.replace("[1.0.0-RC.1]:", "[1.0.0-rc.1]:")
    assert lower != text
    assert check_changelog.check(lower, None) == []


def test_link_urls_keep_their_case() -> None:
    # Tag names are case-sensitive: v1.0.0-rc.1 is not v1.0.0-RC.1.
    text = changelog([("1.0.0-RC.1", "2026-01-01")]).replace(
        "tag/v1.0.0-RC.1", "tag/v1.0.0-rc.1"
    )
    assert check_changelog.check(text, None) == [
        (
            "14: link [1.0.0-RC.1] should be "
            f"{REPOSITORY}/releases/tag/v1.0.0-RC.1"
        )
    ]


@pytest.mark.parametrize(
    "ordered",
    [
        [
            "1.0.0-alpha",
            "1.0.0-alpha.1",
            "1.0.0-alpha.beta",
            "1.0.0-beta",
            "1.0.0-beta.2",
            "1.0.0-beta.11",
            "1.0.0-rc.1",
            "1.0.0",
            "1.0.1",
            "1.1.0",
            "1.10.0",
            "2.0.0",
        ]
    ],
)
def test_version_key_follows_semver_precedence(ordered: list[str]) -> None:
    assert sorted(ordered, key=check_changelog.version_key) == ordered
    shuffled = ordered[1::2] + ordered[::2]
    assert sorted(shuffled, key=check_changelog.version_key) == ordered


def test_version_key_values() -> None:
    assert check_changelog.version_key("1.2.3") == ((1, 2, 3), (1,))
    assert check_changelog.version_key("1.2.3-rc.1") == (
        (1, 2, 3),
        (0, ((1, 0, "rc"), (0, 1, ""))),
    )


@pytest.mark.parametrize(
    ("version", "matches"),
    [
        ("1.2.3", True),
        ("0.0.0", True),
        ("10.20.30", True),
        ("1.0.0-rc.1", True),
        ("1.0.0-0A.is.legal", True),
        ("1.0.0-0", True),
        ("1.0.0-rc.10", True),
        ("1.0.0--x.0-1", True),
        ("1.0.0-01", False),
        ("1.0.0-rc.01", False),
        ("1.0.0-rc..1", False),
        ("01.2.3", False),
        ("1.2", False),
        ("1.2.3+build.1", False),
        ("v1.2.3", False),
        ("1.2.3-", False),
    ],
)
def test_semver_pattern(version: str, *, matches: bool) -> None:
    assert (
        re.fullmatch(check_changelog.SEMVER, version) is not None
    ) is matches


# Release notes.


def test_notes_of_a_release() -> None:
    assert check_changelog.notes(TWO_RELEASES, "1.0.0") == (
        "### Added\n\n- The features of 1.0.0.\n"
    )
    assert check_changelog.notes(FULL, "2.0.0-rc.1") == "### Fixed\n\n- G.\n"


def test_notes_of_an_unknown_version() -> None:
    assert check_changelog.notes(TWO_RELEASES, "9.9.9") is None
    assert check_changelog.notes(TWO_RELEASES, "unreleased") is None


def test_notes_of_the_unreleased_changes() -> None:
    """A release candidate takes its notes from [Unreleased]."""
    text = changelog([("1.0.0", "2026-01-01")], "### Fixed\n\n- A fix.")
    assert (
        check_changelog.notes(text, "Unreleased") == "### Fixed\n\n- A fix.\n"
    )
    assert check_changelog.has_changes(text, "Unreleased")
    assert check_changelog.notes(TWO_RELEASES, "Unreleased") == "\n"
    assert not check_changelog.has_changes(TWO_RELEASES, "Unreleased")
    assert check_changelog.has_changes(TWO_RELEASES, "1.0.0")
    assert not check_changelog.has_changes(TWO_RELEASES, "9.9.9")


def test_cli_notes_of_the_unreleased_changes(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(
        changelog([("1.0.0", "2026-01-01")], "### Fixed\n\n- A fix."),
        encoding="utf-8",
    )
    result = repo.tool(
        "check_changelog.py", "--file", str(path), "--notes", "Unreleased"
    )
    assert (result.returncode, result.stdout, result.stderr) == (
        0,
        "### Fixed\n\n- A fix.\n",
        "",
    )


def test_notes_drop_link_definitions_only() -> None:
    text = TWO_RELEASES.replace(
        "- The features of 1.0.0.",
        "- The features of 1.0.0, see [docs].\n\n[docs]: https://x.invalid/",
    )
    assert check_changelog.notes(text, "1.0.0") == (
        "### Added\n\n- The features of 1.0.0, see [docs].\n"
    )


def test_notes_of_an_empty_release() -> None:
    text = "# Changelog\n\n## [Unreleased]\n\n## [1.0.0] - 2026-01-01\n"
    assert check_changelog.notes(text, "1.0.0") == "\n"


# Command line.


@pytest.fixture
def file(tmp_path: pathlib.Path) -> pathlib.Path:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(TWO_RELEASES, encoding="utf-8")
    return path


def test_cli_valid(repo: Repo, file: pathlib.Path) -> None:
    result = repo.tool("check_changelog.py", "--file", str(file))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_cli_release(repo: Repo, file: pathlib.Path) -> None:
    missing = repo.tool("check_changelog.py", "--file", str(file), "--release")
    assert missing.returncode == 2
    good = repo.tool(
        "check_changelog.py", "--file", str(file), "--release", "1.1.0"
    )
    assert (good.returncode, good.stdout, good.stderr) == (0, "", "")
    bad = repo.tool(
        "check_changelog.py", "--release", "1.0.0", "--file", str(file)
    )
    assert bad.returncode == 1
    assert bad.stdout == ""
    assert bad.stderr == (
        "CHANGELOG.md:1.0.0 is not the latest release section\n"
    )


def test_cli_problems_are_prefixed_by_file_name(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    path = tmp_path / "CHANGES.txt"
    path.write_text(BROKEN, encoding="utf-8")
    result = repo.tool("check_changelog.py", "--file", str(path))
    assert result.returncode == 1
    assert result.stdout == ""
    assert lines(result.stderr) == [
        f"CHANGES.txt:{problem}" for problem in BROKEN_PROBLEMS
    ]


def test_cli_notes(repo: Repo, file: pathlib.Path) -> None:
    result = repo.tool("check_changelog.py", "--file", str(file), "--notes")
    assert result.returncode == 2
    result = repo.tool(
        "check_changelog.py", "--file", str(file), "--notes", "1.1.0"
    )
    assert result.returncode == 0
    assert result.stdout == "### Added\n\n- The features of 1.1.0.\n"
    assert result.stderr == ""


def test_cli_notes_do_not_check_the_structure(
    repo: Repo, tmp_path: pathlib.Path
) -> None:
    path = tmp_path / "CHANGELOG.md"
    path.write_text(BROKEN, encoding="utf-8")
    result = repo.tool(
        "check_changelog.py", "--file", str(path), "--notes", "1.1.0"
    )
    assert result.returncode == 0
    assert result.stdout == (
        "### Fixed\n\n- Z.\n\n### Added\n\n- W.\n\n### Fixed\n\n- V.\n"
    )


def test_cli_notes_of_unknown_version(repo: Repo, file: pathlib.Path) -> None:
    result = repo.tool(
        "check_changelog.py", "--file", str(file), "--notes", "3.0.0"
    )
    assert result.returncode == 1
    assert result.stdout == ""
    assert result.stderr == "check_changelog: no section for 3.0.0\n"


def test_cli_release_and_notes_exclude_each_other(
    repo: Repo, file: pathlib.Path
) -> None:
    result = repo.tool(
        "check_changelog.py",
        "--file",
        str(file),
        "--release",
        "1.1.0",
        "--notes",
        "1.1.0",
    )
    assert result.returncode == 2
    assert result.stderr.startswith("usage: check_changelog.py")
    assert "argument --notes: not allowed with argument --release" in (
        result.stderr
    )


def test_cli_defaults_to_the_repository_changelog(
    tmp_path: pathlib.Path,
) -> None:
    repo = create_repo(
        tmp_path / "repo",
        {"CHANGELOG.md": TWO_RELEASES.replace("# Changelog", "# Changes")},
    )
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "CHANGELOG.md").write_text(TWO_RELEASES, encoding="utf-8")
    result = repo.tool("check_changelog.py", cwd=elsewhere)
    assert result.returncode == 1
    assert result.stderr == (
        "CHANGELOG.md:1: the first line must be '# Changelog'\n"
    )


def test_cli_missing_file(repo: Repo, tmp_path: pathlib.Path) -> None:
    result = repo.tool(
        "check_changelog.py", "--file", str(tmp_path / "missing.md")
    )
    assert result.returncode == 1
    assert "FileNotFoundError" in result.stderr


def test_cli_help(repo: Repo) -> None:
    result = repo.tool("check_changelog.py", "--help")
    assert result.returncode == 0
    assert result.stdout.startswith("usage: check_changelog.py")
    assert (
        "Check CHANGELOG.md against Keep a Changelog 1.1.0 and SemVer 2.0.0."
        in result.stdout
    )
