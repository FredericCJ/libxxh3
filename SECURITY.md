# Security policy

## Supported versions

| Version | Supported |
| --- | --- |
| 1.x (latest minor version) | Yes |
| Older | No |

Fixes are released as patch versions of the latest minor version. A fix may
also be released on an older minor line, from a `release/X.Y` branch, when
users cannot upgrade.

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

Release archives come with `SHA256SUMS` and GitHub build-provenance
attestations. Verify them with
`gh attestation verify <archive> --repo FredericCJ/libxxh3`.
