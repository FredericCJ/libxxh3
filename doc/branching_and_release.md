# Branching, versioning and releases

## Branches

libxxh3 follows GitHub Flow:

- `main` is always releasable. Repository rulesets protect it, for
  everyone, administrators included:
  - commits must be signed, history must be linear, and force pushes and
    deletion are refused;
  - the `CI result` check must have passed on a commit before it reaches
    `main`. Release commits are no exception: they come through a pull
    request like any other change (see "Making a release" below). CI runs
    again on every push to `main`, and the release workflow runs it once
    more before it publishes anything.
- Work happens on short-lived branches named after the change type,
  `<type>/<topic>`: `feat/stream-reset`, `fix/avx2-tail`, `docs/misra-plan`.
- `release/X.Y` branches exist only to maintain an older minor version. One is
  created from the tag `vX.Y.Z` when a fix must be released for it. Fixes land
  on `main` first and are then cherry-picked, with `git cherry-pick -x -S`,
  in a pull request against the release branch. The same rulesets protect
  these branches.

A pull request is merged by fast-forward, so that the maintainer's signatures
on the commits are preserved:

```sh
git switch main
git merge --ff-only feat/stream-reset
git push origin main
```

GitHub then marks the pull request as merged. Rebase the branch on `main`
first if needed. A squash merge on GitHub is possible, but GitHub, not the
author, then signs the resulting commit.

## Commits

Every commit follows [Conventional Commits 1.0.0](https://www.conventionalcommits.org/en/v1.0.0/)
and carries an SSH signature by a key listed in `.github/allowed_signers`
and not in `.github/revoked_signers` (see [signing keys](signing_keys.md)).

```
<type>(<scope>): <summary in the imperative, at most 72 characters, no period>

<body: what changed and why, wrapped at 72 columns>

<footers, such as BREAKING CHANGE: ... or Refs: #12>
```

| Type | Use | Version bump |
| --- | --- | --- |
| `feat` | New feature of the interface | Minor |
| `fix` | Bug fix | Patch |
| `perf` | Performance improvement | Patch |
| `refactor` | Code change without behaviour change | Patch |
| `docs` | Documentation only | Patch |
| `test` | Tests only | Patch |
| `build` | CMake, presets, toolchains, packaging | Patch |
| `ci` | Workflows, CI scripts and images | Patch |
| `style` | Layout only | Patch |
| `chore` | Maintenance, such as releases | Patch |
| `revert` | Reverts an earlier commit | Patch |

Scopes: `api`, `arm`, `backend`, `bench`, `ci`, `cmake`, `core`, `cpu`, `deps`,
`dispatch`, `docs`, `example`, `release`, `riscv`, `scalar`, `stream`, `test`,
`tools` and `x86`.

A `!` after the type or scope, or a `BREAKING CHANGE:` footer, marks a
breaking change, which calls for a major version. The footer must have
exactly that form, in upper case and followed by a colon and a space,
because `tools/release.py` reads no other: the check rejects any other
spelling of it, wherever it appears in the message.

Footers form the last paragraph, which starts with a footer. A footer
that goes on to the next line indents that line, so that git reads the
same trailers. Commits made with `git commit --fixup` or `--squash`
must be squashed before they are pushed.

`.githooks/commit-msg` checks each message as it is written. The CI
conformance job checks the messages and the signatures of all new commits.
Enable the hooks with `git config core.hooksPath .githooks`.

## Versions

libxxh3 follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html):

- The **API** is the content of the public headers: the three in
  `inc/libxxh3/` and the generated `libxxh3/xxh3_version.h`.
- The **ABI** is the set of exported functions, their versions in
  `src/libxxh3.map`, and the layout of the public types, `xxh3_stream_t`
  included.
- A **major** version breaks the API or the ABI. The SONAME changes with it
  (`libxxh3.so.1`, `libxxh3.so.2`, and so on), together with the version-script
  node.
- A **minor** version adds to the API: new functions get a new node in the
  version script.
- A **patch** version fixes bugs without changing the interface.
- Hash values never change for given inputs: they are defined by the xxHash
  specification.

[Compatibility](compatibility.md) details these rules, the deprecation of
functions, and how CI checks each change against the latest release.

### Version source

`cmake/Xxh3Version.cmake` holds the version, once:
`set(XXH3_VERSION "X.Y.Z")`, or `"X.Y.Z-rc.N"` for a release candidate. Its
grammar is SemVer 2.0.0 without leading zeros, with `rc.N` (N >= 1) as the
only pre-release; MINOR and PATCH stay below 100 and MAJOR below 1000, so
that `XXH3_VERSION_NUMBER` is unambiguous. CMake validates it before
`project()`, and `tools/version_source.py` applies the same grammar: its
tests run both on the same versions. `tools/release.py prepare` is the only tool
that writes it.

Every other version field derives from it:

| Field | For 1.1.0-rc.1 |
| --- | --- |
| Release tag, checked by `tools/check_release.py` | `v1.1.0-rc.1` |
| `XXH3_VERSION_STRING` and `xxh3_version_string()` | `1.1.0-rc.1` |
| Names and root directories of the packages, documentation and source archives | `libxxh3-1.1.0-rc.1-…` |
| Doxygen project number | `1.1.0-rc.1` |
| `XXH3_VERSION_MAJOR`, `_MINOR`, `_PATCH` | 1, 1, 0 |
| `XXH3_VERSION_NUMBER` and `xxh3_version_number()` | 10100 |
| CMake project and package version file, pkg-config `Version` | `1.1.0` |
| Shared library | `libxxh3.so.1.1.0`, SONAME `libxxh3.so.1` |

The last fields keep MAJOR.MINOR.PATCH: CMake and pkg-config compare
versions as numbers and cannot order a pre-release. `tools/check_dist.py`
cross-checks the fields of each package in CI, and of every asset before a
release is published.

## Tags

- A release is tagged `vX.Y.Z`; a release candidate is tagged `vX.Y.Z-rc.N`,
  where N starts at 1 and has no leading zero.
- `tools/release.py finish` creates every tag on the release commit that
  passed CI. Tags are annotated and SSH-signed by a key of
  `.github/release_signers`. The tag message is the release notes.
- Versions only increase. A new version must be newer than every release
  tag of its branch, and a release candidate never follows the release of
  its own version.
- Tags are never moved or deleted, and published releases are immutable. A
  faulty release is superseded by a new version. It is withdrawn, never
  deleted: its notes say that it is withdrawn, and why, and if it was the
  latest release, the stable release before it becomes the latest again
  until the new version is out. An immutable release keeps its notes and
  flags editable.
- Repository rulesets protect `v*` tags: only repository administrators can
  create them, and nobody can move or delete them.

## Changelog

`CHANGELOG.md` follows [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/).

- Every pull request that changes behaviour adds a line under `[Unreleased]`,
  in the right section: Added, Changed, Deprecated, Removed, Fixed or Security.
- The line describes the change for the user of the library, not the commit.
- `tools/check_changelog.py` checks the structure, the version order and the
  links. CI runs it, and the pre-commit hook runs it when the changelog is
  staged.
- Git merges the changelog with the `union` driver, so that concurrent entries
  do not conflict.
- A release candidate adds no section: its notes are the `[Unreleased]`
  section as it stands. The stable release moves everything since the last
  stable release into its own section, so promoting a candidate needs no
  edit.

## Making a release

A release is a change like any other: a pull request with a single commit
that sets the version, and CI must pass on that commit before it is tagged.
Nobody pushes a release commit to `main` directly.

1. Check that `main` is green and that `[Unreleased]` lists every change.
2. On an up-to-date `main`, preview the release, then prepare it:

   ```sh
   tools/release.py prepare --dry-run 1.1.0
   tools/release.py prepare 1.1.0
   ```

   `prepare` refuses a version that does not follow the existing tags, and a
   smaller bump than the Conventional Commits since the last stable release
   call for. A patch holds only bug fixes, so `Added`, `Deprecated` or
   `Removed` changes in `[Unreleased]` call for at least a minor version.
   It creates the branch `chore/release-1.1.0` with the signed
   commit `chore(release): 1.1.0`. That commit sets the version source and,
   for a stable version, moves `[Unreleased]` to `[1.1.0] - <date>`.
   `prepare` then pushes the branch and opens its pull request.
3. CI runs on the pull request. Its ABI job refuses an incompatible change
   unless the version source has a new MAJOR version. Review the pull
   request.
4. When `CI result` is green on its head, finish the release:

   ```sh
   tools/release.py finish --dry-run 1.1.0
   tools/release.py finish 1.1.0
   ```

   `finish` checks the pull request and the signature of the release commit.
   The commit must sit directly on `main`, and the latest `CI result` check
   of `ci.yml` on that exact commit must have passed. `finish` then signs
   the tag `v1.1.0` and pushes `main` and the tag in one atomic push; GitHub
   marks the pull request as merged. [Signing keys](signing_keys.md)
   explains which keys may sign.
5. The release workflow checks the tag again, including the CI result of
   its commit. It runs the full CI, then publishes the GitHub release with
   the packages, the documentation, the source archive, `SHA256SUMS` and
   provenance attestations (see [CI/CD](ci_cd.md)). CI built every archive,
   and rebuilt each one identically on another runner (see
   [reproducible builds](reproducibility.md)).

### Release candidates

`tools/release.py prepare 1.1.0-rc.1` prepares a release candidate in the
same way. Its commit only sets the version: the release notes are the
`[Unreleased]` section, and the GitHub release is marked as a pre-release.
Fixes found in the candidate land on `main` with their changelog entries.
`1.1.0-rc.2` follows the same path, then `1.1.0`, whose section gathers
every change since 1.0.0.

### When main moves first

`finish` refuses when `main` has moved since the release commit was made:
CI tested that commit on top of the old `main`, not the new one. Delete the
release branch, locally and on GitHub, which closes the pull request. Then
run `prepare` again: it makes a new commit and a new pull request, and CI
runs again. No branch is rebased.

### When the release commit changes the workflows

CI on a pull request runs the workflows of the pull request itself, so a
release commit that changes `.github/` could change the check that approves
it. `finish` refuses such a commit unless `--workflows-reviewed` states
that a maintainer reviewed those changes. `prepare` never makes such a
commit; it can only come from someone adding one by hand.

### Patch release of an older line

When users cannot upgrade to the latest minor version, a fix may also be
released on an older line X.Y. The [security policy](../SECURITY.md) lists
the supported lines.

1. If `release/X.Y` does not exist, create it from the commit of the
   latest tag of the line, `vX.Y.Z`.
2. The fix lands on `main` first. Backport it in a pull request against
   `release/X.Y`, with `git cherry-pick -x -S <commit>`: `-x` records the
   original commit in the message, and `-S` signs the copy.
3. Run `tools/release.py prepare` with the next patch version on an
   up-to-date `release/X.Y`, then `finish`, as above.

### Break glass

Sometimes a security fix must ship while CI cannot pass for a reason
outside the change, such as a GitHub outage or a broken pinned package. In
that case, wait for the outage to end, or repair the pin in a pull request
of its own (see [reproducible builds](reproducibility.md)). Nobody can skip
the CI requirement: the rules of `main` and `release/X.Y` give no one a
bypass, administrators included. The rulesets have a single bypass: the
rule that stops version tags from being created lets administrators create
them, which is how tag creation is kept to administrators. It does not let
a tag skip CI: `tools/release.py finish` tags only a commit whose
`CI result` passed, and the release workflow checks that again before it
publishes anything. So every tag is on a commit that passed CI. The
security advisory records the delay.
