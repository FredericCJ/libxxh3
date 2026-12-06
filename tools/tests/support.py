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
import json
import os
import pathlib
import shutil
import stat
import subprocess
import sys
from collections.abc import Mapping, Sequence
from typing import Any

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


def add_origin(repo: Repo, path: pathlib.Path) -> pathlib.Path:
    """Give repo a bare remote named origin, with its branches and tags."""
    subprocess.run(
        [
            "git",
            "init",
            "--quiet",
            "--bare",
            "--initial-branch=main",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    repo.git("remote", "add", "origin", str(path))
    repo.git("push", "--quiet", "origin", "--all")
    repo.git("push", "--quiet", "origin", "--tags")
    repo.git("fetch", "--quiet", "origin")
    return path


# A gh that serves a simulated GitHub, kept in the JSON file $FAKE_GITHUB:
# pull requests by head branch, and CI runs. It logs every call.
FAKE_GH_PROGRAM = """\
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import urllib.parse

state_path = pathlib.Path(os.environ["FAKE_GITHUB"])
state = json.loads(state_path.read_text(encoding="utf-8"))
arguments = sys.argv[1:]
stdin = None
if "--body-file" in arguments or (
    "--input" in arguments
    and arguments[arguments.index("--input") + 1] == "-"
):
    stdin = sys.stdin.read()
state["calls"].append({"arguments": arguments, "stdin": stdin})


def save():
    state_path.write_text(json.dumps(state, indent=1), encoding="utf-8")


def option(name):
    return arguments[arguments.index(name) + 1]


def answer(value):
    save()
    print(json.dumps(value))
    sys.exit(0)


def refuse(message):
    save()
    sys.exit(message)


if state["broken"]:
    refuse("gh: HTTP 502: Bad Gateway")
if arguments[:2] == ["pr", "create"]:
    head = option("--head")
    commit = subprocess.run(
        ["git", "rev-parse", f"refs/heads/{head}"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    number = len(state["prs"]) + 1
    url = f"https://github.com/{option('--repo')}/pull/{number}"
    state["prs"][head] = {
        "number": number, "state": "OPEN", "url": url,
        "headRefName": head, "headRefOid": commit,
        "baseRefName": option("--base"), "isCrossRepository": False,
        "title": option("--title"), "body": stdin,
    }
    save()
    print(url)
    sys.exit(0)
if arguments[:2] == ["pr", "view"]:
    pr = state["prs"].get(arguments[2])
    if pr is None:
        refuse(f'no pull requests found for branch "{arguments[2]}"')
    answer(pr)
RELEASE_FIELDS = ("name", "body", "draft", "prerelease", "make_latest")


def not_found():
    refuse("gh: Not Found (HTTP 404)")


def view(release):
    repo = "/".join(parts[1:3])
    return {
        **release,
        "html_url": f"https://github.example/{repo}/releases/tag/"
        + release["tag_name"],
        "upload_url": f"https://uploads.github.com/repos/{repo}/releases/"
        + str(release["id"])
        + "/assets{?name,label}",
    }


def release_by_id(number):
    for release in state["releases"]:
        if release["id"] == int(number):
            return release
    return not_found()


def upload(release):
    if release["immutable"]:
        refuse("gh: Cannot upload assets to an immutable release (HTTP 422)")
    name = query["name"][0]
    if any(asset["name"] == name for asset in release["assets"]):
        refuse("gh: Validation Failed: already_exists (HTTP 422)")
    state["uploads"] += 1
    asset = {"id": 9000 + state["uploads"], "name": name}
    data = pathlib.Path(input_file).read_bytes()
    if state["corrupt_uploads"]:
        data += b"!"
    asset["digest"] = "sha256:" + hashlib.sha256(data).hexdigest()
    if state["fail_uploads_after"] == state["uploads"] - 1:
        # An asset that GitHub never marked as uploaded, whatever digest
        # it reports, is not complete.
        release["assets"].append({**asset, "state": "starter"})
        refuse("gh: HTTP 502: the connection was reset during the upload")
    asset["state"] = "uploaded"
    release["assets"].append(asset)
    answer(asset)


def tamper(release, name):
    for asset in release["assets"]:
        if asset["name"] == name:
            asset["digest"] = "sha256:" + "0" * 64


def publish(release):
    release["immutable"] = state["immutable_releases"]
    tamper(release, state["tamper_on_publish"])


def placeholder(release):
    # The tag of a draft that GitHub holds under no tag.
    digest = hashlib.sha256(str(release["id"]).encode()).hexdigest()
    return "untagged-" + digest[:20]


def unindexed():
    # Whether the tag is not indexed yet, for this attempt to use it.
    if state["untag_attempts"] > 0:
        state["untag_attempts"] -= 1
        return True
    return False


def releases_api():
    rest = parts[4:]
    if url.netloc == "uploads.github.com":
        upload(release_by_id(rest[0]))
    if method == "GET" and not rest:
        page = int(query["page"][0])
        size = int(query["per_page"][0])
        chosen = state["releases"][(page - 1) * size : page * size]
        answer([view(release) for release in chosen])
    if method == "GET" and rest[0] == "tags":
        for release in state["releases"]:
            if release["tag_name"] == rest[1] and not release["draft"]:
                answer(view(release))
        not_found()
    if method == "GET":
        answer(view(release_by_id(rest[0])))
    if method == "POST":
        release = {"id": 100 + len(state["releases"]), "assets": []}
        release.update(json.loads(stdin), immutable=False)
        if unindexed():
            release["tag_name"] = placeholder(release)
        state["releases"].insert(0, release)
        answer(view(release))
    if method == "PATCH":
        release = release_by_id(rest[0])
        fields = json.loads(stdin)
        if release["immutable"] and set(fields) - {"name", "body"}:
            refuse("gh: Cannot change an immutable release (HTTP 422)")
        publishing = release["draft"] and fields.get("draft") is False
        if publishing and state["untag_on_publish"]:
            fields["tag_name"] = placeholder(release)
        elif "tag_name" in fields and unindexed():
            fields["tag_name"] = placeholder(release)
        elif (
            release["draft"]
            and "tag_name" not in fields
            and state["untag_on_update"]
        ):
            # An update of a draft that leaves its tag out loses the tag.
            fields["tag_name"] = placeholder(release)
        if release["draft"] and fields.get("draft") is False:
            publish(release)
        elif release["draft"]:
            tamper(release, state["tamper_on_update"])
        release.update(fields)
        answer(view(release))
    if method == "DELETE" and rest[0] == "assets":
        for release in state["releases"]:
            for asset in release["assets"]:
                if asset["id"] == int(rest[1]):
                    if release["immutable"]:
                        refuse("gh: Cannot delete the asset (HTTP 422)")
                    release["assets"].remove(asset)
                    save()
                    sys.exit(0)
        not_found()


def git_api():
    if parts[4:6] == ["ref", "tags"] and parts[6] in state["tags"]:
        answer({"object": {"type": "tag", "sha": f"tag-{parts[6]}"}})
    if parts[4] == "tags" and parts[5].startswith("tag-"):
        commit = state["tags"][parts[5].removeprefix("tag-")]
        answer({"object": {"type": "commit", "sha": commit}})
    not_found()


if arguments[0] == "api":
    method, path, input_file = "GET", None, None
    rest = arguments[1:]
    while rest:
        argument = rest.pop(0)
        if argument == "--method":
            method = rest.pop(0)
        elif argument == "--input":
            input_file = rest.pop(0)
        elif argument == "--header":
            rest.pop(0)
        else:
            path = argument
    url = urllib.parse.urlsplit(path)
    query = urllib.parse.parse_qs(url.query)
    parts = url.path.strip("/").split("/")
    if parts[3] == "releases":
        releases_api()
    if parts[3] == "git":
        git_api()
    if parts[3:5] == ["actions", "runs"]:
        runs = [
            {
                "id": run["id"], "check_suite_id": 1000 + run["id"],
                "path": run["workflow"], "event": run["event"],
                "head_sha": run["commit"], "status": run["status"],
                "conclusion": run["conclusion"],
            }
            for run in state["runs"]
            if run["commit"] == query["head_sha"][0]
        ]
        answer({"total_count": len(runs), "workflow_runs": runs})
    if parts[3] == "commits" and parts[5] == "check-runs":
        checks = [
            {
                "id": 5000 + run["id"], "name": run["check"],
                "head_sha": run["commit"], "status": run["status"],
                "conclusion": run["conclusion"],
                "started_at": run["started_at"],
                "html_url": f"https://github.example/check/{run['id']}",
                "app": {"slug": run["app"]},
                "check_suite": {"id": 1000 + run["id"]},
            }
            for run in state["runs"]
            if run["commit"] == parts[4]
            and run["check"] == query["check_name"][0]
        ]
        answer({"total_count": len(checks), "check_runs": checks})
refuse(f"fake gh: unexpected call {arguments}")
"""


class FakeGitHub:
    """The simulated GitHub that FAKE_GH_PROGRAM serves."""

    def __init__(self, path: pathlib.Path) -> None:
        """Start with no pull request and no CI run."""
        self.path = path
        self.save(
            {
                "prs": {},
                "runs": [],
                "calls": [],
                "broken": False,
                "releases": [],
                "tags": {},
                "uploads": 0,
                "immutable_releases": False,
                "fail_uploads_after": None,
                "corrupt_uploads": False,
                "tamper_on_publish": None,
                "tamper_on_update": None,
                "untag_on_update": False,
                "untag_attempts": 0,
                "untag_on_publish": False,
            }
        )

    def load(self) -> dict[str, Any]:
        """Return the state."""
        state: dict[str, Any] = json.loads(
            self.path.read_text(encoding="utf-8")
        )
        return state

    def save(self, state: dict[str, Any]) -> None:
        """Replace the state."""
        self.path.write_text(json.dumps(state, indent=1), encoding="utf-8")

    def ci(  # noqa: PLR0913 - one argument per field of a run
        self,
        commit: str,
        conclusion: str | None = "success",
        *,
        workflow: str = ".github/workflows/ci.yml",
        event: str = "pull_request",
        check: str = "CI result",
        app: str = "github-actions",
    ) -> None:
        """Record a CI run on commit; None means that it still runs."""
        state = self.load()
        number = len(state["runs"]) + 1
        state["runs"].append(
            {
                "id": number,
                "commit": commit,
                "workflow": workflow,
                "event": event,
                "check": check,
                "app": app,
                "status": "in_progress" if conclusion is None else "completed",
                "conclusion": conclusion,
                "started_at": f"2026-12-06T10:{number:02d}:00Z",
            }
        )
        self.save(state)

    def pr(self, branch: str) -> dict[str, Any]:
        """Return the pull request of a branch."""
        pr: dict[str, Any] = self.load()["prs"][branch]
        return pr

    def update_pr(self, branch: str, **fields: object) -> None:
        """Change fields of the pull request of a branch."""
        state = self.load()
        state["prs"][branch].update(fields)
        self.save(state)

    def configure(self, **fields: object) -> None:
        """Change the behaviour of the simulated GitHub.

        immutable_releases: whether publishing makes a release immutable.
        fail_uploads_after: the number of uploads that succeed before one
        fails, leaving an incomplete asset, or None.
        corrupt_uploads: whether GitHub receives other bytes than sent.
        tamper_on_publish: the asset whose content changes when its draft
        is published, as if somebody replaced it just before, or None.
        tamper_on_update: the same, when the notes of its draft change.
        untag_on_update: whether an update of a draft that does not name
        its tag moves the draft to a placeholder tag, "untagged-" and a
        hash, as GitHub was seen to do.
        untag_attempts: the number of uses of the tag, at creation or in
        an update, that leave the draft under a placeholder instead, as
        when GitHub has not indexed a new tag yet.
        untag_on_publish: whether publishing a draft puts the release
        under a placeholder tag, whatever tag the update names.
        """
        state = self.load()
        assert set(fields) <= set(state), fields
        state.update(fields)
        self.save(state)

    def tag(self, name: str, commit: str) -> None:
        """Record an annotated tag that names commit."""
        state = self.load()
        state["tags"][name] = commit
        self.save(state)

    def add_release(
        self,
        tag: str,
        assets: Mapping[str, str],
        *,
        draft: bool,
        prerelease: bool = False,
        name: str | None = None,
    ) -> None:
        """Record a release, newest first, with assets of given digests."""
        state = self.load()
        number = 100 + len(state["releases"])
        state["releases"].insert(
            0,
            {
                "id": number,
                "tag_name": tag,
                "name": name or f"old title of {tag}",
                "body": "old notes",
                "draft": draft,
                "prerelease": prerelease,
                "immutable": not draft and state["immutable_releases"],
                "assets": [
                    {
                        "id": number * 10 + index,
                        "name": name,
                        "state": "uploaded",
                        "digest": digest,
                    }
                    for index, (name, digest) in enumerate(assets.items())
                ],
            },
        )
        self.save(state)

    def releases(self) -> list[dict[str, Any]]:
        """Return every release, newest first."""
        releases: list[dict[str, Any]] = self.load()["releases"]
        return releases

    def break_down(self) -> None:
        """Make every later gh call fail."""
        state = self.load()
        state["broken"] = True
        self.save(state)

    def calls(self) -> list[list[str]]:
        """Return the arguments of every gh call so far."""
        return [call["arguments"] for call in self.load()["calls"]]
