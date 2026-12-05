# Branching, versioning and releases

## Branches

libxxh3 follows GitHub Flow:

- `main` is always releasable. Repository rulesets protect it:
  - for everyone, commits must be signed, history must be linear, and force
    pushes and deletion are refused;
  - the `CI result` check must have passed on a commit before it reaches
    `main`. Repository administrators may push without it, because the
    release commit is created on `main` itself. CI runs on every push to
    `main`, and the release workflow runs it again before it publishes
    anything.
- Work happens on short-lived branches named after the change type,
  `<type>/<topic>`: `feat/stream-reset`, `fix/avx2-tail`, `docs/misra-plan`.
- `release/X.Y` branches exist only to maintain an older minor version. One is
  created from the tag `vX.Y.Z` when a fix must be released for it. Fixes land
  on `main` first and are then cherry-picked, with `git cherry-pick -x`. The
  same rulesets protect these branches.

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
and carries an SSH signature by a key listed in `.github/allowed_signers`.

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
breaking change, which calls for a major version.

`.githooks/commit-msg` checks each message as it is written. The CI
conformance job checks the messages and the signatures of all new commits.
Enable the hooks with `git config core.hooksPath .githooks`.

## Versions

libxxh3 follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html):

- The **API** is the content of the three public headers.
- The **ABI** is the set of exported functions, their versions in
  `src/libxxh3.map`, and the layout of `xxh3_stream_t`.
- A **major** version breaks the API or the ABI. The SONAME changes with it
  (`libxxh3.so.1`, `libxxh3.so.2`, and so on), together with the version-script
  node.
- A **minor** version adds to the API: new functions get a new node in the
  version script.
- A **patch** version fixes bugs without changing the interface.
- Hash values never change for given inputs: they are defined by the xxHash
  specification.

`XXH3_VERSION_MAJOR`, `_MINOR` and `_PATCH` in `inc/libxxh3/xxh3.h` are the
single source of the version. CMake, the package files and the release
checks read them.

## Tags

- A release is tagged `vX.Y.Z`; a release candidate is tagged `vX.Y.Z-rc.N`.
- Tags are annotated and SSH-signed. The tag message is the changelog section.
- Tags are never moved or deleted. A faulty release is superseded by a new
  version.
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

## Making a release

1. Check that `main` is green and that `[Unreleased]` lists every change.
2. Preview, then run, the release script on an up-to-date `main` (or
   `release/X.Y`):

   ```sh
   tools/release.py --dry-run 1.1.0
   tools/release.py 1.1.0
   ```

   The script refuses a smaller bump than the commits since the last tag call
   for. It then:
   - sets the version macros;
   - turns `[Unreleased]` into `[1.1.0] - <date>` and updates the comparison
     links;
   - creates the signed commit `chore(release): 1.1.0` and the signed tag
     `v1.1.0`.
3. Push both at once:

   ```sh
   git push --atomic origin main v1.1.0
   ```

4. The release workflow verifies the tag and runs the full CI. It then
   publishes the GitHub release with the packages, the documentation, the
   source archive, `SHA256SUMS` and provenance attestations (see
   [CI/CD](ci_cd.md)).

A patch release of an older line works the same way, from `release/X.Y`.
