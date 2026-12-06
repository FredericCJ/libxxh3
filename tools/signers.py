# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
"""The SSH keys that the project trusts, and the checks of signatures.

Not a command: tools/check_commits.py, tools/check_release.py and
tools/release.py import it. Three files under .github/ list the keys,
in the format of ssh-keygen(1), section ALLOWED SIGNERS:
- allowed_signers: the keys that may sign commits;
- release_signers: the keys that may sign release tags, which may be
  fewer than those of allowed_signers;
- revoked_signers: compromised keys, one public key per line. git
  refuses every signature that such a key made, whatever its date.

A key of allowed_signers or release_signers may carry valid-after and
valid-before dates. git compares them with the date of the commit or
tag, which the signer chose: they record an orderly key rotation, but
they are no defence against a stolen key. Revocation is that defence.

git only warns when the revocation file is missing, and then accepts a
revoked key, so the checks here fail when it is missing.
doc/signing_keys.md explains how to add, rotate, retire and revoke keys.
"""

import pathlib
import subprocess
from typing import Literal

ROOT = pathlib.Path(__file__).resolve().parent.parent
ALLOWED = pathlib.Path(".github/allowed_signers")
RELEASE = pathlib.Path(".github/release_signers")
REVOKED = pathlib.Path(".github/revoked_signers")

ObjectKind = Literal["commit", "tag"]


def verify(
    kind: ObjectKind,
    revision: str,
    signers: pathlib.Path,
    revoked: pathlib.Path,
    cwd: pathlib.Path = ROOT,
) -> str | None:
    """Check the signature of a commit or tag; return a problem or None.

    signers lists the trusted keys and revoked the revoked keys; both
    are paths relative to cwd, the repository, or absolute. The problem
    quotes git's report when the signature does not verify.
    """
    if not (cwd / revoked).is_file():
        return f"{revoked} is missing; without it git accepts revoked keys"
    result = subprocess.run(
        [
            "git",
            "-c",
            f"gpg.ssh.allowedSignersFile={cwd / signers}",
            "-c",
            f"gpg.ssh.revocationFile={cwd / revoked}",
            f"verify-{kind}",
            revision,
        ],
        cwd=cwd,
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        return None
    # git prints nothing when the object carries no signature at all.
    report = (result.stdout + result.stderr).strip() or "it has none"
    return (
        f"the signature of {revision} does not verify against {signers}:"
        f"\n{report}"
    )
