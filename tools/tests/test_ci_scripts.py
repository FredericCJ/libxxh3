# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""Failure-path tests of the CI scripts in ci/.

A CI script that exits 0 after a failure turns a red job green, so each
script's usage errors and refusals are checked by exit status. The
installer of pinned tools runs against a fake curl, offline. No test runs
git in this checkout, whose owner may differ from the test user in CI:
ci/check_abi.sh runs here in temporary repositories, as the git hooks do
in test_hooks.py.
"""

import hashlib
import json
import os
import pathlib
import platform
import re
import shutil
import subprocess
import tarfile

import pytest

from tests.support import Repo, create_repo, version_source, write_program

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
        "ci/check_abi.sh",
    ],
)
def test_usage_error_without_arguments(script: str) -> None:
    done = run(["sh", script])
    assert done.returncode == USAGE_ERROR
    assert "sage" in done.stdout + done.stderr


@pytest.mark.parametrize(
    "arguments",
    [["--lock"], ["--lock", "ci/cmake.lock"]],
    ids=["no-file", "no-prefix"],
)
def test_install_tools_needs_a_lock_file_and_a_prefix(
    arguments: list[str],
) -> None:
    done = run(["sh", "ci/install_tools.sh", *arguments])
    assert done.returncode == USAGE_ERROR
    assert "usage: install_tools.sh [--lock FILE] PREFIX" in done.stderr


def test_install_deps_rejects_an_unknown_profile() -> None:
    done = run(["sh", "ci/install_deps.sh", "no-such-profile"])
    assert done.returncode == USAGE_ERROR
    assert "unknown profile 'no-such-profile'" in done.stderr


def test_the_apt_snapshot_names_one_snapshot() -> None:
    text = (ROOT / "ci" / "apt-snapshot.txt").read_text(encoding="utf-8")
    lines = [
        line for line in text.splitlines() if line and not line.startswith("#")
    ]
    assert len(lines) == 1
    assert re.fullmatch(r"\d{8}T\d{6}Z", lines[0])


@pytest.mark.parametrize("content", ["", "# only a comment\n", "latest\n"])
def test_install_deps_rejects_a_malformed_snapshot(
    tmp_path: pathlib.Path, content: str
) -> None:
    ci = tmp_path / "ci"
    ci.mkdir()
    shutil.copy(ROOT / "ci" / "install_deps.sh", ci)
    (ci / "apt-snapshot.txt").write_text(content, encoding="utf-8")
    done = run(["sh", str(ci / "install_deps.sh"), "--snapshot", "base"])
    assert done.returncode == 1
    assert "names no snapshot" in done.stderr


def test_install_deps_needs_a_profile_after_the_snapshot_option() -> None:
    done = run(["sh", "ci/install_deps.sh", "--snapshot"])
    assert done.returncode == USAGE_ERROR
    assert "usage: install_deps.sh [--snapshot]" in done.stderr


def abi_repo(path: pathlib.Path, version: str) -> Repo:
    """A repository with ci/check_abi.sh, the tools and one commit."""
    script = (ROOT / "ci" / "check_abi.sh").read_text(encoding="utf-8")
    return create_repo(
        path,
        {
            "ci/check_abi.sh": script,
            "cmake/Xxh3Version.cmake": version_source(version),
        },
    )


def release(repo: Repo, version: str) -> None:
    """Commit a version source for version, and tag the commit."""
    repo.write("cmake/Xxh3Version.cmake", version_source(version))
    repo.commit(f"chore(release): {version}")
    repo.tag(f"v{version}")


def test_check_abi_compares_with_the_previous_stable_release(
    tmp_path: pathlib.Path,
) -> None:
    """A release commit is compared with the stable release before it."""
    repo = abi_repo(tmp_path / "repo", "1.0.0")
    repo.tag("v1.0.0")
    release(repo, "1.1.0-rc.1")
    release(repo, "1.1.0")
    work = tmp_path / "abi"
    done = run(["sh", "ci/check_abi.sh", str(work)], cwd=repo.path)
    # Nothing in the repository builds, so the check stops at the baseline.
    assert done.returncode == 1
    assert done.stdout.startswith(
        "check_abi: baseline v1.0.0, candidate 1.1.0\n"
    )
    baseline = work / "baseline-src" / "cmake" / "Xxh3Version.cmake"
    assert baseline.read_text(encoding="utf-8") == version_source("1.0.0")


def test_check_abi_needs_a_stable_release_before_head(
    tmp_path: pathlib.Path,
) -> None:
    repo = abi_repo(tmp_path / "repo", "1.0.0-rc.1")
    repo.tag("v1.0.0-rc.1")
    release(repo, "1.0.0")
    work = tmp_path / "abi"
    done = run(["sh", "ci/check_abi.sh", str(work)], cwd=repo.path)
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr.endswith(
        "check_abi: no stable release tag before HEAD "
        "(fetch the tags, or set XXH3_ABI_BASELINE)\n"
    )
    assert not work.exists()


def test_check_abi_rejects_an_unknown_baseline(tmp_path: pathlib.Path) -> None:
    repo = abi_repo(tmp_path / "repo", "1.1.0")
    work = tmp_path / "abi"
    done = run(
        ["sh", "ci/check_abi.sh", str(work)],
        env={"XXH3_ABI_BASELINE": "v0.0.0-no-such-tag"},
        cwd=repo.path,
    )
    assert (done.returncode, done.stdout) == (1, "")
    assert done.stderr == "check_abi: no release tag v0.0.0-no-such-tag\n"
    assert not work.exists()


def test_check_package_rejects_an_empty_prefix(tmp_path: pathlib.Path) -> None:
    prefix = tmp_path / "prefix"
    prefix.mkdir()
    done = run(["sh", "ci/check_package.sh", str(prefix)])
    assert done.returncode == 1
    assert "no libxxh3 installation" in done.stderr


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

    def run(self, lock: str | None = None) -> subprocess.CompletedProcess[str]:
        """Run the installer into the prefix, with the lock file named lock.

        Without a name, the pins go to the default lock, ci/tools.lock;
        with one, they go to that file, given by --lock, and the default
        lock pins nothing.
        """
        text = "# test lock\n" + "".join(f"{line}\n" for line in self.lines)
        argv = ["sh", str(self.ci / "install_tools.sh")]
        if lock is None:
            (self.ci / "tools.lock").write_text(text, encoding="utf-8")
        else:
            (self.ci / "tools.lock").write_text("# none\n", encoding="utf-8")
            (self.ci / lock).write_text(text, encoding="utf-8")
            argv += ["--lock", str(self.ci / lock)]
        path = f"{self.bin}:{os.environ.get('PATH', '/usr/bin:/bin')}"
        return run(
            [*argv, str(self.prefix)],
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


def test_installs_a_tree_from_another_lock(
    installer: Installer, tmp_path: pathlib.Path
) -> None:
    packed = archive(
        tmp_path / "archive",
        ["dist-1.2.3/bin/tree", "dist-1.2.3/bin/helper", "dist-1.2.3/doc/x"],
    )
    digest = installer.publish("tree.tar.gz", packed)
    installer.pin("tree", "tree", "tree.tar.gz", digest)

    first = installer.run(lock="other.lock")
    assert first.returncode == 0, first.stderr
    home = installer.prefix / f"tree-{FAKE_VERSION}"
    for program in ("tree", "helper"):
        link = installer.prefix / "bin" / program
        assert link.is_symlink()
        assert link.resolve() == (home / "bin" / program).resolve()
    assert (home / "doc" / "x").is_file()

    second = installer.run(lock="other.lock")
    assert second.returncode == 0, second.stderr
    assert second.stdout == ""
    assert len(installer.requests()) == 1


def test_the_cmake_lock_pins_the_declared_minimum() -> None:
    text = (ROOT / "CMakeLists.txt").read_text(encoding="utf-8")
    declared = re.search(
        r"^cmake_minimum_required\(VERSION ([\d.]+)\)", text, re.MULTILINE
    )
    assert declared is not None
    lock = (ROOT / "ci" / "cmake.lock").read_text(encoding="utf-8")
    pins = [
        line.split()
        for line in lock.splitlines()
        if line and not line.startswith("#")
    ]
    assert {pin[2] for pin in pins} == {"x86_64", "aarch64"}
    for name, version, _, kind, digest, url in pins:
        assert (name, kind) == ("cmake", "tree")
        assert version.startswith(f"{declared.group(1)}.")
        assert re.fullmatch(r"[0-9a-f]{64}", digest)
        assert url.startswith("https://github.com/Kitware/CMake/releases/")


FAKE_CMAKE = """\
import os
import sys

sys.exit(int(os.environ["FAKE_CMAKE_STATUS"]))
"""
FAKE_COLLECT = """\
import os
import sys

with open(os.environ["FAKE_COLLECT_LOG"], "a", encoding="utf-8") as log:
    log.write(" ".join(sys.argv[1:]) + "\\n")
sys.exit(int(os.environ["FAKE_COLLECT_STATUS"]))
"""
COMMIT = "0123456789abcdef0123456789abcdef01234567"


def run_job(
    tmp_path: pathlib.Path, job: str, workflow: int, collect: int
) -> tuple[subprocess.CompletedProcess[str], pathlib.Path]:
    """Run ci/run_job.sh JOB with a fake cmake and a fake collector."""
    script = (ROOT / "ci" / "run_job.sh").read_text(encoding="utf-8")
    repo = create_repo(
        tmp_path / "repo",
        {"ci/run_job.sh": script, "tools/validation_report.py": FAKE_COLLECT},
    )
    cmake = write_program(tmp_path / "bin" / "cmake", FAKE_CMAKE)
    log = tmp_path / "collect.log"
    done = run(
        ["sh", "ci/run_job.sh", job],
        env={
            "PATH": f"{cmake.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_CMAKE_STATUS": str(workflow),
            "FAKE_COLLECT_STATUS": str(collect),
            "FAKE_COLLECT_LOG": str(log),
            "GITHUB_SHA": COMMIT,
        },
        cwd=repo.path,
    )
    return done, log


@pytest.mark.parametrize(
    ("workflow", "collect", "expected"),
    [(0, 0, 0), (8, 0, 8), (0, 1, 1), (8, 1, 8)],
    ids=["both-pass", "test-fails", "collection-fails", "both-fail"],
)
def test_run_job_collects_the_evidence_even_after_a_failure(
    tmp_path: pathlib.Path, workflow: int, collect: int, expected: int
) -> None:
    """A failed test keeps its status; a failed collection fails the job."""
    done, log = run_job(tmp_path, "gcc-release", workflow, collect)
    assert done.returncode == expected
    assert log.read_text(encoding="utf-8") == (
        "collect --workflow ci-gcc-release --job gcc-release "
        f"--commit {COMMIT} "
        f"--output build/validation/gcc-release-{platform.machine()}.json\n"
    )


@pytest.mark.parametrize("job", ["analyzer", "bench"])
def test_run_job_collects_nothing_without_the_test_suite(
    tmp_path: pathlib.Path, job: str
) -> None:
    done, log = run_job(tmp_path, job, 0, 1)
    assert done.returncode == 0
    assert not log.exists()


# Doxygen as the docs job runs it, whose output is dated FAKE_TIME.
FAKE_DOCS_CMAKE = """\
import os
import pathlib

html = pathlib.Path("build/docs/doc/html")
html.mkdir(parents=True)
number = os.environ["FAKE_PROJECT_NUMBER"]
page = f'<span id="projectnumber">{number}</span>\\n'
(html / "index.html").write_text(page, encoding="utf-8")
time = int(os.environ["FAKE_TIME"])
for path in (html / "index.html", html):
    os.utime(path, (time, time))
"""


STUB_INVENTORY = """\
import os
import pathlib
import sys

pathlib.Path("build/inventory-arguments").write_text(" ".join(sys.argv[1:]))
sys.exit(1 if os.environ.get("FAKE_INVENTORY_FAILS") else 0)
"""


def archive_repo(path: pathlib.Path, version: str) -> Repo:
    """A repository with run_job.sh, the release tools and a version."""
    records = [
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "doc" / "compliance").glob("*.md"))
    ]
    files = {
        name: (ROOT / name).read_text(encoding="utf-8")
        for name in (
            "ci/run_job.sh",
            "tools/check_dist.py",
            "tools/compliance_summary.py",
            "tools/repro_archive.py",
            "tools/version_source.py",
            *records,
        )
    }
    files["cmake/Xxh3Version.cmake"] = version_source(version)
    # The API inventory check has tests of its own: here, a stub records
    # its arguments, and fails when FAKE_INVENTORY_FAILS is set.
    files["tools/check_api_inventory.py"] = STUB_INVENTORY
    files["inc/libxxh3/xxh3.h"] = "/* xxh3.h */\n"
    files["inc/libxxh3/xxh3_stream.h"] = "/* xxh3_stream.h */\n"
    return create_repo(path, files)


def test_run_job_docs_writes_the_same_archives_twice(
    tmp_path: pathlib.Path,
) -> None:
    repo = archive_repo(tmp_path / "repo", "1.2.3-rc.1")
    cmake = write_program(tmp_path / "bin" / "cmake", FAKE_DOCS_CMAKE)
    env = {
        "PATH": f"{cmake.parent}{os.pathsep}{os.environ['PATH']}",
        "FAKE_PROJECT_NUMBER": "1.2.3-rc.1",
    }
    packages = repo.path / "build" / "packages"
    head = repo.git("rev-parse", "HEAD").strip()
    ci = {
        "GITHUB_SERVER_URL": "https://github.com",
        "GITHUB_REPOSITORY": "FredericCJ/libxxh3",
        "GITHUB_RUN_ID": "77",
        "GITHUB_RUN_ATTEMPT": "2",
    }
    records = []
    digests = []
    # Two builds at different times, under different umasks, the second
    # as CI runs it: its record names the run, but not its archives.
    for time, umask, extra in (
        ("1000000000", "022", {}),
        ("2000000000", "077", ci),
    ):
        shutil.rmtree(repo.path / "build", ignore_errors=True)
        done = run(
            ["sh", "-c", f"umask {umask} && exec sh ci/run_job.sh docs"],
            env=env | extra | {"FAKE_TIME": time},
            cwd=repo.path,
        )
        assert done.returncode == 0, done.stderr
        archives = sorted(packages.glob("libxxh3-*"))
        assert [path.name for path in archives] == [
            "libxxh3-1.2.3-rc.1-compliance.md",
            "libxxh3-1.2.3-rc.1-docs-html.tar.gz",
            "libxxh3-1.2.3-rc.1-src.tar.gz",
        ]
        digests.append(
            [hashlib.sha256(a.read_bytes()).digest() for a in archives]
        )
        record = (
            repo.path / "build" / "docs" / "doc" / "html" / "build-info.json"
        )
        records.append(json.loads(record.read_text(encoding="utf-8")))
        with tarfile.open(archives[1]) as archive:
            assert not [n for n in archive.getnames() if "build-info" in n]
        inventory = repo.path / "build" / "inventory-arguments"
        assert inventory.read_text(encoding="utf-8") == (
            "--xml build/docs/doc/xml inc/libxxh3/xxh3.h "
            "inc/libxxh3/xxh3_stream.h build/docs/inc/libxxh3/xxh3_version.h"
        )
    assert digests[0] == digests[1]
    assert records == [
        {"commit": head, "version": "1.2.3-rc.1"},
        {
            "commit": head,
            "run": "https://github.com/FredericCJ/libxxh3/actions/runs/77"
            "/attempts/2",
            "version": "1.2.3-rc.1",
        },
    ]


def test_run_job_docs_stops_on_an_incomplete_reference(
    tmp_path: pathlib.Path,
) -> None:
    repo = archive_repo(tmp_path / "repo", "1.2.3")
    cmake = write_program(tmp_path / "bin" / "cmake", FAKE_DOCS_CMAKE)
    done = run(
        ["sh", "ci/run_job.sh", "docs"],
        env={
            "PATH": f"{cmake.parent}{os.pathsep}{os.environ['PATH']}",
            "FAKE_PROJECT_NUMBER": "1.2.3",
            "FAKE_TIME": "1000000000",
            "FAKE_INVENTORY_FAILS": "1",
        },
        cwd=repo.path,
    )
    assert done.returncode == 1
    assert not (repo.path / "build" / "packages").exists()


def test_run_job_reproducible_needs_the_archives_to_compare(
    tmp_path: pathlib.Path,
) -> None:
    repo = archive_repo(tmp_path / "repo", "1.2.3")
    done = run(["sh", "ci/run_job.sh", "reproducible-riscv64"], cwd=repo.path)
    assert done.returncode == 1
    assert (
        "no build/packages/libxxh3-1.2.3-linux-riscv64.tar.gz to compare with"
        in done.stderr
    )


# docker as run_local.sh calls it: the image exists, and a container
# starts only if the mount point of the build tree exists in the read-only
# sources, as with the real Docker.
FAKE_DOCKER = """\
import os
import sys

arguments = sys.argv[1:]
if arguments[:2] == ["image", "inspect"]:
    sys.exit(0)
volumes = [
    arguments[index + 1]
    for index, argument in enumerate(arguments)
    if argument == "--volume"
]
sources = next(v.split(":")[0] for v in volumes if v.endswith(":/src:ro"))
build = next(v.split(":")[0] for v in volumes if v.endswith(":/src/build"))
if not os.path.isdir(os.path.join(sources, "build")):
    print('error mounting "' + build + '" to rootfs at "/src/build": '
          "read-only file system", file=sys.stderr)
    sys.exit(125)
print("ran", arguments[-1])
"""


def test_run_local_takes_a_build_directory_outside_the_sources(
    tmp_path: pathlib.Path,
) -> None:
    """-b works in a fresh checkout, which has no build/ directory."""
    repo = create_repo(
        tmp_path / "repo",
        {
            f"ci/{name}": (ROOT / "ci" / name).read_text(encoding="utf-8")
            for name in (
                "run_local.sh",
                "docker/Dockerfile",
                "apt-snapshot.txt",
                "install_deps.sh",
                "install_sde.sh",
            )
        },
    )
    docker = write_program(tmp_path / "bin" / "docker", FAKE_DOCKER)
    build = tmp_path / "elsewhere"
    assert not (repo.path / "build").exists()
    done = run(
        ["sh", "ci/run_local.sh", "-b", str(build), "style"],
        env={"PATH": f"{docker.parent}{os.pathsep}{os.environ['PATH']}"},
        cwd=repo.path,
    )
    assert (done.returncode, done.stderr) == (0, "")
    assert done.stdout == (
        "=== style\nran style\nrun_local: all jobs passed\n"
    )
    assert build.is_dir()
