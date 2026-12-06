# Security policy

## Supported versions

| Line | Supported | Fixes come from |
| --- | --- | --- |
| 1.0 (latest release: 1.0.0) | Yes | `main` |
| Older lines | No | |

Only the latest minor line is supported by default. Its fixes are released
as patch versions, from `main`. When users cannot upgrade, a fix may also be
released on an older line, from a `release/X.Y` branch; this table then
lists that line and the date on which its support ends.

## Reporting a vulnerability

Please do not open a public issue. Report the problem privately through
GitHub: **Security** tab of the repository → **Report a vulnerability**
([private vulnerability reporting](https://github.com/FredericCJ/libxxh3/security/advisories/new)).

Please include:
- the affected version and configuration (architecture, kernel, compiler);
- a description of the problem and its impact;
- a minimal input or program that reproduces it, if possible.

You will receive an acknowledgement within 7 days. After assessing the report,
we agree with you on a timeline for the fix and the disclosure. Fixes are
published with a GitHub security advisory and an entry in the `Security`
section of the changelog. With your consent, the advisory credits you.

## Scope

In scope:
- memory-safety errors, such as an out-of-bounds read or write, or use of
  uninitialized memory, for any input and any valid or invalid call;
- results that differ from the xxHash specification on some processor or
  kernel;
- problems in the build, CI or release process that could compromise the
  published packages.

Out of scope: the cryptographic strength of XXH3. XXH3 is a non-cryptographic
hash. Anyone can compute collisions and second preimages on purpose, and the
seed and secret only make that harder; they are not a security boundary. Do
not use XXH3 to authenticate data or to resist attackers who choose the
inputs.

## Verifying releases

Every release tag is signed by a key of `.github/release_signers`, on a
commit signed by a key of `.github/allowed_signers`, and no key of
`.github/revoked_signers` is accepted (see
[signing keys](doc/signing_keys.md)). In a clone of the repository:

```sh
git -c gpg.ssh.allowedSignersFile=.github/release_signers \
    -c gpg.ssh.revocationFile=.github/revoked_signers verify-tag v1.1.0
```

A tag is only made on a commit that passed CI, and the release workflow
checks that again before it publishes anything (see
[branching and releases](doc/branching_and_release.md)). A published
release is immutable: its assets and its tag can never change.

From 1.1.0-rc.1 on, every asset but `SHA256SUMS` carries a
build-provenance attestation, and every archive an attestation of the SPDX
inventory,
`libxxh3-X.Y.Z.spdx.json`. Both are signed for the workflow
`.github/workflows/release.yml` of `FredericCJ/libxxh3`, run for the tag on
a GitHub-hosted runner. To verify a release, with the GitHub CLI 2.102.0 or
later (earlier versions match `--signer-workflow` too loosely), where
`SHA` is the commit that the tag names (`git rev-parse v1.1.0^{commit}`):

```sh
gh release download v1.1.0 --repo FredericCJ/libxxh3 --dir libxxh3-1.1.0
cd libxxh3-1.1.0
sha256sum --check --strict SHA256SUMS
for asset in libxxh3-*; do
    gh attestation verify "${asset}" --repo FredericCJ/libxxh3 \
        --signer-workflow FredericCJ/libxxh3/.github/workflows/release.yml \
        --source-ref refs/tags/v1.1.0 --source-digest SHA \
        --deny-self-hosted-runners
done
gh attestation verify libxxh3-1.1.0-linux-x86_64.tar.gz \
    --repo FredericCJ/libxxh3 \
    --signer-workflow FredericCJ/libxxh3/.github/workflows/release.yml \
    --predicate-type https://spdx.dev/Document/v2.3
gh release verify v1.1.0 --repo FredericCJ/libxxh3
gh release verify-asset v1.1.0 libxxh3-1.1.0-src.tar.gz \
    --repo FredericCJ/libxxh3
```

`gh release verify` checks GitHub's own attestation of the release and the
digests of its assets. It does not cover the source code archives that
GitHub generates for every tag; the signed tag and
`libxxh3-X.Y.Z-src.tar.gz` are the reference for the sources. The release
workflow runs these checks itself, on a fresh runner, once the release is
published (`ci/verify_release.sh`).
