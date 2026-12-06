# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Failure-path tests of the CI scripts in ci/ and .githooks/.

A CI script that exits 0 after a failure turns a red job green, so each
script's usage errors and refusals are checked by exit status. The
installer of pinned tools runs against a fake curl, offline.
"""

import hashlib
import os
import pathlib
import shutil
import subprocess
import tarfile

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
USAGE_ERROR = 2
FAKE_VERSION = "1.2.3"


def run(
    argv: list[str],
    env: dict[str, str] | None = None,
    cwd: pathlib.Path = ROOT,
) -> subprocess.CompletedProcess[str]:
    base = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    return subprocess.run(
        argv,
        cwd=cwd,
        env=base | (env or {}),
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize(
    "script",
    [
        "ci/run_job.sh",
        "ci/run_local.sh",
        "ci/install_deps.sh",
        "ci/install_sde.sh",
        "ci/install_tools.sh",
        "ci/check_package.sh",
    ],
)
def test_usage_error_without_arguments(script: str) -> None:
    done = run(["sh", script])
    assert done.returncode == USAGE_ERROR
    assert "sage" in done.stdout + done.stderr


def test_install_deps_rejects_an_unknown_profile() -> None:
    done = run(["sh", "ci/install_deps.sh", "no-such-profile"])
    assert done.returncode == USAGE_ERROR
    assert "unknown profile 'no-such-profile'" in done.stderr


def test_check_package_rejects_an_empty_prefix(tmp_path: pathlib.Path) -> None:
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    done = run(["sh", "ci/check_package.sh", str(prefix)])
    assert done.returncode == 1
    assert "no libxxh3 installation" in done.stderr


@pytest.mark.parametrize(
    ("message", "accepted"),
    [
        ("ci: lint the shell scripts\n", True),
        ("feat(api)!: drop the old entry point\n", True),
        ("Lint the shell scripts\n", False),
        ("ci lint the shell scripts\n", False),
    ],
)
def test_commit_msg_hook(
    tmp_path: pathlib.Path, message: str, *, accepted: bool
) -> None:
    file = tmp_path / "COMMIT_EDITMSG"
    file.write_text(message, encoding="utf-8")
    done = run(["sh", ".githooks/commit-msg", str(file)])
    assert (done.returncode == 0) is accepted, done.stdout + done.stderr


FAKE_CURL = """#!/bin/sh
# Offline curl: serves URLs from $FAKE_SERVER and logs each request.
set -eu
output=""
while [ "$#" -gt 1 ]; do
    if [ "$1" = "--output" ]; then
        output="$2"
        shift
    fi
    shift
done
echo "$1" >>"${FAKE_SERVER}/requests"
cp "${FAKE_SERVER}/$(basename "$1")" "${output}"
"""


class Installer:
    """A copy of ci/install_tools.sh with its own lock file and server."""

    def __init__(self, root: pathlib.Path) -> None:
        """Lay out the script, an empty lock, a fake curl and a server."""
        self.ci = root / "ci"
        self.server = root / "server"
        self.bin = root / "fake-bin"
        self.prefix = root / "prefix"
        for directory in (self.ci, self.server, self.bin):
            directory.mkdir()
        shutil.copy(ROOT / "ci" / "install_tools.sh", self.ci)
        curl = self.bin / "curl"
        curl.write_text(FAKE_CURL, encoding="utf-8")
        curl.chmod(0o755)
        self.lines: list[str] = []

    def publish(self, name: str, content: bytes) -> str:
        """Serve content as asset name; return its SHA-256."""
        (self.server / name).write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def pin(self, name: str, kind: str, asset: str, digest: str) -> None:
        """Add a lock line for every architecture the script knows."""
        url = f"https://example.invalid/download/{asset}"
        for arch in ("x86_64", "aarch64"):
            self.lines.append(
                f"{name} {FAKE_VERSION} {arch} {kind} {digest} {url}"
            )

    def requests(self) -> list[str]:
        """Return the URLs fetched so far."""
        log = self.server / "requests"
        if not log.exists():
            return []
        return log.read_text(encoding="utf-8").split()

    def run(self) -> subprocess.CompletedProcess[str]:
        """Run the installer into the prefix."""
        lock = "# test lock\n" + "".join(f"{line}\n" for line in self.lines)
        (self.ci / "tools.lock").write_text(lock, encoding="utf-8")
        path = f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
        return run(
            ["sh", str(self.ci / "install_tools.sh"), str(self.prefix)],
            env={"PATH": path, "FAKE_SERVER": str(self.server)},
        )


def tool(version: str = FAKE_VERSION) -> bytes:
    return f"#!/bin/sh\necho 'faketool {version}'\n".encode()


def archive(work: pathlib.Path, members: list[str]) -> bytes:
    work.mkdir()
    payload = work / "payload"
    payload.write_bytes(tool())
    payload.chmod(0o755)
    packed = work / "packed.tar.gz"
    with tarfile.open(packed, "w:gz") as tar:
        for member in members:
            tar.add(payload, arcname=member)
    return packed.read_bytes()


@pytest.fixture
def installer(tmp_path: pathlib.Path) -> Installer:
    if shutil.which("sha256sum") is None:
        pytest.skip("sha256sum is not installed")
    root = tmp_path / "installer"
    root.mkdir()
    return Installer(root)


def test_installs_verified_tools_once(
    installer: Installer, tmp_path: pathlib.Path
) -> None:
    digest = installer.publish("plain", tool())
    installer.pin("plain", "bin", "plain", digest)
    packed = archive(
        tmp_path / "archive", ["pkg-1.2.3/packed", "pkg-1.2.3/README"]
    )
    digest = installer.publish("packed.tar.gz", packed)
    installer.pin("packed", "tar.gz", "packed.tar.gz", digest)

    first = installer.run()
    assert first.returncode == 0, first.stderr
    for name in ("plain", "packed"):
        assert (installer.prefix / "bin" / name).is_file()
        assert f"{name} {FAKE_VERSION}" in first.stdout
    assert len(installer.requests()) == 2

    second = installer.run()
    assert second.returncode == 0, second.stderr
    assert second.stdout == ""
    assert len(installer.requests()) == 2


def test_rejects_a_download_with_another_digest(
    installer: Installer,
) -> None:
    installer.publish("plain", tool())
    installer.pin("plain", "bin", "plain", "0" * 64)
    done = installer.run()
    assert done.returncode != 0
    assert not (installer.prefix / "bin" / "plain").exists()


def test_rejects_a_tool_reporting_another_version(
    installer: Installer,
) -> None:
    digest = installer.publish("plain", tool("9.9.9"))
    installer.pin("plain", "bin", "plain", digest)
    done = installer.run()
    assert done.returncode != 0
    assert "does not report 1.2.3" in done.stderr


def test_rejects_an_archive_with_two_candidates(
    installer: Installer, tmp_path: pathlib.Path
) -> None:
    packed = archive(tmp_path / "archive", ["a/packed", "b/packed"])
    digest = installer.publish("packed.tar.gz", packed)
    installer.pin("packed", "tar.gz", "packed.tar.gz", digest)
    done = installer.run()
    assert done.returncode != 0
    assert "expected one 'packed'" in done.stderr
