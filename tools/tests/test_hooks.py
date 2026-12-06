# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The tools as the git hooks of .githooks/ run them.

The hooks are copied from the repository into a throwaway one, enabled
with core.hooksPath, and triggered by git commit.
"""

import os
import pathlib
import shutil
import subprocess
import sys

import pytest

from tests.support import (
    C_LICENSE,
    REPOSITORY,
    Repo,
    changelog,
    install_hooks,
    write_program,
)

# A clang-format that reports how it was called and rejects the files.
FAKE_CLANG_FORMAT = """\
import sys

sys.exit("clang-format " + " ".join(sys.argv[1:]))
"""


def commit(
    repo: Repo, *arguments: str, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "commit", "--quiet", *arguments],
        cwd=repo.path,
        env=env,
        check=False,
        capture_output=True,
        text=True,
    )


@pytest.fixture
def hooked(repo: Repo) -> Repo:
    install_hooks(repo)
    return repo


def test_commit_msg_rejects_a_bad_message(hooked: Repo) -> None:
    result = commit(hooked, "--allow-empty", "-m", "Added things.")
    assert result.returncode == 1
    assert result.stderr == (
        "check_commits: header is not 'type(scope)!: subject': "
        "'Added things.'\n"
        "See CONTRIBUTING.md for the commit message format.\n"
    )
    assert hooked.git("rev-list", "--count", "HEAD") == "1\n"


def test_commit_msg_accepts_a_good_message(hooked: Repo) -> None:
    result = commit(
        hooked,
        "--allow-empty",
        "-m",
        "feat(api): add a thing",
        "-m",
        "Refs: #3",
    )
    assert (result.returncode, result.stderr) == (0, "")
    assert hooked.git("rev-list", "--count", "HEAD") == "2\n"


def test_commit_msg_sees_the_cleaned_message(hooked: Repo) -> None:
    message = hooked.path / "message.txt"
    message.write_text(
        "# a comment git removes\nfix: x\n\nbody\n", encoding="utf-8"
    )
    result = commit(hooked, "--allow-empty", "--file", str(message))
    assert (result.returncode, result.stderr) == (0, "")


def test_pre_commit_checks_a_staged_changelog(hooked: Repo) -> None:
    hooked.write("CHANGELOG.md", "# Changes\n\n## [Unreleased]\n")
    hooked.git("add", "CHANGELOG.md")
    result = commit(hooked, "-m", "docs: start the changelog")
    assert result.returncode == 1
    assert result.stderr == (
        "CHANGELOG.md:1: the first line must be '# Changelog'\n"
        "CHANGELOG.md:missing link definition [unreleased]: "
        f"{REPOSITORY}/commits/main\n"
    )
    hooked.write("CHANGELOG.md", changelog())
    hooked.git("add", "CHANGELOG.md")
    result = commit(hooked, "-m", "docs: start the changelog")
    assert (result.returncode, result.stderr) == (0, "")


def test_pre_commit_ignores_an_unstaged_changelog(hooked: Repo) -> None:
    hooked.write("CHANGELOG.md", "# Changes\n")
    hooked.write("notes.txt", "notes\n")
    hooked.git("add", "notes.txt")
    result = commit(hooked, "-m", "docs: add notes")
    assert (result.returncode, result.stderr) == (0, "")


def minimal_path(directory: pathlib.Path) -> dict[str, str]:
    """A PATH with git, python3 and grep only: no clang-format."""
    directory.mkdir()
    for name in ("git", "grep"):
        program = shutil.which(name)
        assert program is not None
        (directory / name).symlink_to(program)
    (directory / "python3").symlink_to(sys.executable)
    return {**os.environ, "PATH": str(directory)}


def test_pre_commit_checks_staged_c_files(
    hooked: Repo, tmp_path: pathlib.Path
) -> None:
    env = minimal_path(tmp_path / "minimal")
    header = (
        f"{C_LICENSE}\n/**\n * @file\n */\n\n#ifndef GOOD_H\n#define GOOD_H\n"
        "\n#endif /* GOOD_H */\n\n/*** end of file ***/\n\n"
    )
    hooked.write("src/good.h", header)
    hooked.write("src/other.c", "int x;\n")
    hooked.git("add", "src/good.h")
    result = commit(hooked, "-m", "feat: add a header", env=env)
    assert (result.returncode, result.stdout) == (0, "")
    assert result.stderr == (
        "pre-commit: clang-format not found, format not checked\n"
        "check_style: 1 files, 0 findings\n"
    )
    hooked.write("src/bad.h", header.replace("@file", "file"))
    hooked.git("add", "src/bad.h")
    result = commit(hooked, "-m", "feat: add another header", env=env)
    # git sends the output of a hook to its standard error; the order
    # of the tool's two streams depends on buffering.
    assert (result.returncode, result.stdout) == (1, "")
    assert sorted(result.stderr.splitlines()) == [
        "check_style: 1 files, 1 findings",
        "pre-commit: clang-format not found, format not checked",
        "src/bad.h:1: BARR 2.2.h: file without a Doxygen @file comment",
    ]


def test_pre_commit_formats_staged_cxx_files(
    hooked: Repo, tmp_path: pathlib.Path
) -> None:
    """C++ files get clang-format only: the BARR-C checker is for C."""
    env = minimal_path(tmp_path / "minimal")
    write_program(tmp_path / "minimal" / "clang-format", FAKE_CLANG_FORMAT)
    hooked.write("test/cxx/api_main.cpp", "int main () {}\n")
    hooked.git("add", "test/cxx/api_main.cpp")
    result = commit(hooked, "-m", "test: add a C++ test", env=env)
    assert (result.returncode, result.stdout) == (1, "")
    assert result.stderr == (
        "clang-format --dry-run -Werror test/cxx/api_main.cpp\n"
    )
