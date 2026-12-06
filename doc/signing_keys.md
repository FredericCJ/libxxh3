# Signing keys

Every commit and every release tag of libxxh3 carries an SSH signature.
Three files under `.github/` say which keys the project trusts, in the
"allowed signers" format of `ssh-keygen(1)`:

| File | Lists | Checked by |
| --- | --- | --- |
| `allowed_signers` | The keys that may sign commits | The CI conformance job (`tools/check_commits.py --signatures`); `tools/release.py finish` for the release commit; the release workflow for the tagged commit |
| `release_signers` | The keys that may sign release tags | `tools/release.py finish`, before it pushes a tag; the release workflow (`tools/check_release.py`) |
| `revoked_signers` | Compromised or lost keys, one public key per line | Every check above |

A release signer also signs the release commit, so its key is in
`allowed_signers` too. A key of `allowed_signers` alone cannot sign a
release. `tools/release.py finish` reads the three files from the base
branch of the release, which was reviewed, never from the release commit
itself. `tools/signers.py` implements the checks.

## Validity dates

A line may carry `valid-after` and `valid-before` options, such as
`valid-after="20261205Z"`; the `Z` means UTC. git compares them with the
date of the commit or tag that it verifies. This needs git 2.35 and
OpenSSH 8.8 or later; the project tests it with git 2.53 and OpenSSH 10.2.

The signer chooses that date. The dates therefore record an orderly
hand-over from one key to the next, but they are no defence: whoever holds
a retired key can still date a new signature before its `valid-before`. A
key that may be in someone else's hands must be revoked.

## Revocation

git refuses every signature made by a key of `revoked_signers`, however old.
When the configured revocation file is missing, git only warns, and then
accepts revoked keys. The project's tools therefore fail when
`revoked_signers` is missing.

Revoking a key has consequences for the past:

- `git verify-commit` and `git verify-tag` fail for every commit and tag
  that the key signed, published releases included. History is not
  rewritten and tags are never moved.
- CI checks the signatures of new commits only, so it keeps passing.
- The release archives stay verifiable through their build-provenance
  attestations, which GitHub's signing service made for the release
  workflow, independently of any maintainer key.

## Procedures

Each change to the key files is a pull request of its own, of type `ci`,
reviewed like code. Because `finish` reads the files from the base branch, a
key change always lands before the first release that depends on it.

To see which key signed what:

```sh
git log --format='%h %G? %GK %s'
```

### Add a contributor's key

1. The contributor sends their public signing key, such as
   `ssh-ed25519 AAAA...`, and signs the commits of their first pull request
   with it.
2. Add the line `<email> namespaces="git",valid-after="<YYYYMMDD>Z" <key>`
   to `allowed_signers`, with today's date, in that pull request or in a
   maintainer's.

Expected: `tools/check_commits.py --signatures` accepts the contributor's
commits dated from that day on.

### Add a release key

Add the key to `release_signers`, with a `valid-after` date, and to
`allowed_signers` if it is not there yet.

Expected: `tools/release.py finish` and `tools/check_release.py` accept tags
signed by that key and dated from that day on.

### Rotate a key

1. Generate the new key, for example
   `ssh-keygen -t ed25519 -f ~/.ssh/sign_ed25519_2027`, and load it into
   your SSH agent.
2. In one pull request, signed with the old key, for a day D on or after
   the merge:
   - add the new key to `allowed_signers`, and to `release_signers` if it
     signs releases, with `valid-after="<D>Z"`;
   - give every line of the old key `valid-before="<D>Z"`.
3. After the merge, sign with the new key: `git config user.signingkey
   ~/.ssh/sign_ed25519_2027.pub`. Register it as a signing key of your
   GitHub account, so that GitHub shows its signatures as verified.

Expected: the commits and tags dated before D verify with the old key, and
those dated from D on only with the new one. The history still verifies.

### Retire a key

When a contributor leaves, give every line of their key a `valid-before`
date.

Expected: their earlier commits still verify; a signature that their key
makes later does not, unless it is backdated (see "Validity dates"
above).

### Revoke a compromised or lost key

1. Remove the key from its owner's GitHub account at once, so that GitHub
   stops showing its signatures as verified.
2. In a pull request signed by another trusted key, append the public key to
   `revoked_signers` and delete its lines from the other two files. With a
   single maintainer, first generate a new key, add it in the same pull
   request, and sign that pull request with it. CI then checks the pull
   request against its own key files, so the review of that pull request is
   the safeguard.
3. Publish a security advisory that gives the key's fingerprint, the period
   in which it may have been misused, and the commits and releases that it
   signed.

Expected: every signature by the key fails to verify, old ones included,
and the tools refuse them. The next release is signed by another key.
