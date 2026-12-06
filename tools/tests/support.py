# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Throwaway repositories, signing keys and fake programs for the tests.

Every tool finds the repository from its own path (the parent of tools/),
so the tests copy the tools into a temporary git repository and run them
there, as subprocesses, the way CI and the hooks call them. Nothing reads
or writes the state of the real repository, apart from copying the tools
and the git hooks.
"""

import dataclasses
import os
import pathlib
import shutil
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence

TOOLS = pathlib.Path(__file__).resolve().parent.parent
SOURCE = TOOLS.parent
REPOSITORY = "https://github.com/FredericCJ/libxxh3"
USER_NAME = "Test User"
USER_EMAIL = "test@example.com"
INITIAL_MESSAGE = "build: add the initial layout"

C_LICENSE = """\
/*
 * SPDX-License-Identifier: MPL-2.0
 * Copyright (c) 2026 FredericCJF
 *
 * This Source Code Form is subject to the terms of the Mozilla Public
 * License, v. 2.0. If a copy of the MPL was not distributed with this
 * file, You can obtain one at mozilla.org/MPL/2.0/.
 */
"""

CMAKE_LICENSE = """\
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
"""


@dataclasses.dataclass(frozen=True)
class Key:
    """A throwaway SSH signing key made by ssh-keygen."""

    private: pathlib.Path
    principal: str

    @property
    def public(self) -> str:
        """The public key line, without its comment."""
        text = self.private.with_suffix(".pub").read_text(encoding="utf-8")
        return " ".join(text.split()[:2])

    @property
    def allowed_signer(self) -> str:
        """The line of an allowed_signers file that trusts this key."""
        return f'{self.principal} namespaces="git" {self.public}\n'

    def git_options(self) -> list[str]:
        """The git -c options that sign with this key and nothing else."""
        return [
            "-c",
            "gpg.format=ssh",
            "-c",
            f"user.signingkey={self.private}",
        ]


def make_key(directory: pathlib.Path, name: str, principal: str) -> Key:
    """Create an unencrypted ed25519 key; no agent is involved."""
    directory.mkdir(parents=True, exist_ok=True)
    private = directory / name
    subprocess.run(
        [
            "ssh-keygen",
            "-q",
            "-t",
            "ed25519",
            "-N",
            "",
            "-C",
            principal,
            "-f",
            str(private),
        ],
        check=True,
        capture_output=True,
    )
    return Key(private, principal)


def write_program(path: pathlib.Path, source: str) -> pathlib.Path:
    """Write an executable Python script run by this interpreter."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"#!{sys.executable}\n{source}", encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP)
    return path


def header_text() -> str:
    """A public header that declares two functions."""
    return f"""{C_LICENSE}
#ifndef XXH3_H
#define XXH3_H

/* xxh3_commented_out(void) is in a comment, so it is not declared. */
unsigned xxh3_version_number(void);
int xxh3_hash64(void const *p_data, unsigned size);

#endif /* XXH3_H */
"""


def version_source(version: str = "1.0.0") -> str:
    """A version source, cmake/Xxh3Version.cmake, that declares version."""
    return f"""{CMAKE_LICENSE}
# The version of libxxh3.
set(XXH3_VERSION "{version}")

# The grammar check of the real file follows.
"""


VERSION_SCRIPT = """\
/* xxh3_not_in_the_script; is in a comment. */
LIBXXH3_1.0 {
    global:
        xxh3_hash64;
        xxh3_version_number;
    local:
        *;
};
"""


def changelog(
    releases: Sequence[tuple[str, str]] = (),
    unreleased: str = "",
) -> str:
    """A valid changelog with the given (version, date) releases.

    The releases are listed newest first; each one adds one entry.
    """
    lines = [
        "# Changelog",
        "",
        "All notable changes are documented in this file.",
        "",
        "## [Unreleased]",
        "",
    ]
    if unreleased:
        lines += [unreleased, ""]
    for version, date in releases:
        lines += [
            f"## [{version}] - {date}",
            "",
            "### Added",
            "",
            f"- The features of {version}.",
            "",
        ]
    names = [version for version, _ in releases]
    if names:
        lines.append(f"[unreleased]: {REPOSITORY}/compare/v{names[0]}...HEAD")
    else:
        lines.append(f"[unreleased]: {REPOSITORY}/commits/main")
    for index, version in enumerate(names):
        if index + 1 < len(names):
            url = f"{REPOSITORY}/compare/v{names[index + 1]}...v{version}"
        else:
            url = f"{REPOSITORY}/releases/tag/v{version}"
        lines.append(f"[{version}]: {url}")
    return "\n".join(lines) + "\n"


class Repo:
    """A temporary git repository that holds a copy of the tools."""

    def __init__(self, path: pathlib.Path) -> None:
        """Wrap the repository at path."""
        self.path = path

    def git(
        self,
        *arguments: str,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> str:
        """Run git in the repository; return its standard output.

        env adds variables to the environment.
        """
        result = subprocess.run(
            ["git", *arguments],
            cwd=self.path,
            input=stdin,
            env=None if env is None else {**os.environ, **env},
            check=True,
            capture_output=True,
            text=True,
        )
        return result.stdout

    def write(self, relative: str, text: str) -> pathlib.Path:
        """Write a file of the repository, creating its directories."""
        path = self.path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, relative: str) -> str:
        """Read a file of the repository."""
        return (self.path / relative).read_text(encoding="utf-8")

    def commit(
        self,
        message: str,
        *,
        key: Key | None = None,
        stage: bool = True,
        date: str | None = None,
    ) -> str:
        """Commit every change, signed with key if given; return the id.

        date, such as 2026-03-01T00:00:00Z, is the author and committer
        date, which git compares with the validity dates of the key.
        """
        if stage:
            self.git("add", "--all")
        options = key.git_options() if key is not None else []
        sign = "--gpg-sign" if key is not None else "--no-gpg-sign"
        dates = (
            None
            if date is None
            else {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        )
        self.git(
            *options,
            "commit",
            "--quiet",
            "--allow-empty",
            sign,
            "--file=-",
            stdin=message,
            env=dates,
        )
        return self.git("rev-parse", "HEAD").strip()

    def tag(
        self,
        name: str,
        message: str | None = None,
        *,
        key: Key | None = None,
    ) -> None:
        """Create a lightweight, annotated or signed annotated tag."""
        if key is not None:
            self.git(
                *key.git_options(),
                "tag",
                "--sign",
                "--message",
                message or name,
                name,
            )
        elif message is not None:
            self.git("tag", "--annotate", "--message", message, name)
        else:
            self.git("tag", name)

    def tool(
        self,
        name: str,
        *arguments: str,
        cwd: pathlib.Path | None = None,
        env: Mapping[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """Run the copy of tools/name with this interpreter."""
        return subprocess.run(
            [sys.executable, str(self.path / "tools" / name), *arguments],
            cwd=self.path if cwd is None else cwd,
            env=None if env is None else dict(env),
            check=False,
            capture_output=True,
            text=True,
        )


def create_repo(
    path: pathlib.Path,
    files: Mapping[str, str] | None = None,
) -> Repo:
    """Create a repository with the tools, files and one commit."""
    tools = path / "tools"
    tools.mkdir(parents=True)
    for script in TOOLS.glob("*.py"):
        shutil.copy2(script, tools / script.name)
    shutil.copytree(TOOLS / "analysis", tools / "analysis")
    repo = Repo(path)
    for relative, text in (files or {}).items():
        repo.write(relative, text)
    repo.git("init", "--quiet", "--initial-branch=main")
    for name, value in (
        ("user.name", USER_NAME),
        ("user.email", USER_EMAIL),
        ("commit.gpgsign", "false"),
        ("tag.gpgsign", "false"),
    ):
        repo.git("config", "--local", name, value)
    repo.commit(INITIAL_MESSAGE)
    return repo


def create_project(
    path: pathlib.Path,
    key: Key,
    releases: Sequence[tuple[str, str]] = (("1.0.0", "2026-01-01"),),
    unreleased: str = "",
) -> Repo:
    """A repository with a version source, a changelog and a trusted key.

    key may sign commits and release tags, and no key is revoked. git
    signs with key by default in this repository, as tools/release.py
    expects of the maintainer's clone. The version source declares the
    version of the first release, or 0.0.0.
    """
    version = releases[0][0] if releases else "0.0.0"
    repo = create_repo(
        path,
        {
            "cmake/Xxh3Version.cmake": version_source(version),
            "CHANGELOG.md": changelog(releases, unreleased),
            ".github/allowed_signers": key.allowed_signer,
            ".github/release_signers": key.allowed_signer,
            ".github/revoked_signers": REVOKED_SIGNERS,
        },
    )
    repo.git("config", "--local", "gpg.format", "ssh")
    repo.git("config", "--local", "user.signingkey", str(key.private))
    return repo


def install_hooks(repo: Repo) -> None:
    """Copy the project's git hooks and attributes; enable the hooks.

    The attributes allow the blank line that ends every C file, which
    git diff --check, run by the pre-commit hook, would report.
    """
    shutil.copytree(SOURCE / ".githooks", repo.path / ".githooks")
    shutil.copy2(SOURCE / ".gitattributes", repo.path / ".gitattributes")
    repo.git("config", "--local", "core.hooksPath", ".githooks")


def lines(text: str) -> list[str]:
    """The non-empty lines of a tool's output."""
    return [line for line in text.splitlines() if line]


def signer_line(
    key: Key, valid_after: str | None = None, valid_before: str | None = None
) -> str:
    """An allowed_signers line for key, with optional validity dates.

    The dates are ssh-keygen times, such as 20260101 or 20260101Z.
    """
    options = ['namespaces="git"']
    if valid_after is not None:
        options.append(f'valid-after="{valid_after}"')
    if valid_before is not None:
        options.append(f'valid-before="{valid_before}"')
    return f"{key.principal} {','.join(options)} {key.public}\n"


REVOKED_SIGNERS = "# Revoked keys, one public key per line.\n"
