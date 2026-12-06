# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Fixtures: an isolated environment, repositories and signing keys."""

import os
import pathlib
import shutil
from collections.abc import Iterator

import pytest

from tests.support import (
    FAKE_GH_PROGRAM,
    FakeGitHub,
    Key,
    Repo,
    create_repo,
    make_key,
    write_program,
)

# Variables that would leak the user's or the CI runner's state into git,
# ssh-keygen or the tools.
LEAKY_VARIABLES = (
    "EMAIL",
    "GITHUB_OUTPUT",
    "GNUPGHOME",
    "SSH_AGENT_PID",
    "SSH_ASKPASS",
    "SSH_AUTH_SOCK",
)

FAKE_GH = """\
import os
import sys

with open(os.environ["FAKE_GH_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.exit("gh must not be called by the tests")
"""


@pytest.fixture(autouse=True)
def isolated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: pathlib.Path
) -> Iterator[None]:
    """Cut every test off the user's git config, ssh-agent and gh.

    HOME is tmp_path, the global git config is an empty temporary file,
    the system config is ignored and no ssh-agent is reachable, so git
    can only sign with the throwaway keys that the tests create. A fake
    gh, first on the PATH, records any call; none is expected. Python
    writes no bytecode: a tool that imports a sibling module would
    otherwise leave tools/__pycache__/ in its temporary repository, which
    no .gitignore hides, and the tools that require a clean tree would
    refuse to run.
    """
    for name in list(os.environ):
        if name.startswith("GIT_") or name in LEAKY_VARIABLES:
            monkeypatch.delenv(name)
    global_config = tmp_path / "gitconfig"
    global_config.write_text("", encoding="utf-8")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / ".config"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(global_config))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    monkeypatch.setenv("LC_ALL", "C")
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    fake_bin = tmp_path / "fake-bin"
    write_program(fake_bin / "gh", FAKE_GH)
    gh_log = tmp_path / "gh.log"
    monkeypatch.setenv("FAKE_GH_LOG", str(gh_log))
    monkeypatch.setenv("PATH", f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    yield
    assert not gh_log.exists(), "a tool called gh"


@pytest.fixture
def repo(tmp_path: pathlib.Path) -> Repo:
    """A repository with the tools and one unsigned commit."""
    return create_repo(tmp_path / "repo")


@pytest.fixture
def ssh_keygen() -> None:
    """Skip the test when ssh-keygen is not installed."""
    if shutil.which("ssh-keygen") is None:
        pytest.skip("ssh-keygen is needed to sign commits")


@pytest.fixture
def maintainer(tmp_path: pathlib.Path, ssh_keygen: None) -> Key:
    """A throwaway key listed in the repository's allowed_signers."""
    del ssh_keygen
    return make_key(tmp_path / "keys", "maintainer", "test@example.com")


@pytest.fixture
def stranger(tmp_path: pathlib.Path, ssh_keygen: None) -> Key:
    """A throwaway key that no allowed_signers file lists."""
    del ssh_keygen
    return make_key(tmp_path / "keys", "stranger", "stranger@example.com")


@pytest.fixture
def github(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> FakeGitHub:
    """A simulated GitHub, served by a fake gh first on the PATH.

    It replaces the gh of the isolated fixture, which refuses every call.
    """
    fake = FakeGitHub(tmp_path / "github.json")
    directory = tmp_path / "github-bin"
    write_program(directory / "gh", FAKE_GH_PROGRAM)
    monkeypatch.setenv("FAKE_GITHUB", str(fake.path))
    monkeypatch.setenv("PATH", f"{directory}{os.pathsep}{os.environ['PATH']}")
    return fake


@pytest.fixture
def successor(tmp_path: pathlib.Path, ssh_keygen: None) -> Key:
    """A throwaway key that takes over from the maintainer's key."""
    del ssh_keygen
    return make_key(tmp_path / "keys", "successor", "test@example.com")
