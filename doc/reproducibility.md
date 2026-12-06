# Reproducible builds

This page explains how libxxh3 keeps the inputs of its builds fixed, and
how they are kept up to date. A CI job installs the same tools whenever it
runs, so a result changes only when the code or a pin changes, and only
through a reviewed pull request.

## Pinned inputs

| Input | Pinned by | Where |
| --- | --- | --- |
| Base image | The digest of the `ubuntu:26.04` image index, which covers x86-64 and arm64 | Every `container:` of `.github/workflows/*.yml`, and the `FROM` line of `ci/docker/Dockerfile` |
| Ubuntu packages | A snapshot of the Ubuntu archive, named in `ci/apt-snapshot.txt` | `ci/install_deps.sh --snapshot`, in every CI job and in the development image |
| Linters | Their SHA-256 and version, in `ci/tools.lock` | `ci/install_tools.sh` |
| Python checkers | Their versions and hashes, in `tools/uv.lock` | `uv sync --locked` |
| Intel SDE | Its SHA-256, in `ci/install_sde.sh` | The AVX-512 jobs |
| GitHub Actions | A full commit SHA, with the version in a comment | Every `uses:` |
| xxHash, the test oracle | The SHA-256 of the release tarball, in `cmake/Xxh3Oracle.cmake` | The reference tests (see [validation](validation.md)) |

`tools/tests/test_ci_workflow.py` checks that every container uses the image
of the Dockerfile, and that every package installation uses the snapshot.

### How the snapshot works

[snapshot.ubuntu.com](https://snapshot.ubuntu.com/) serves the Ubuntu
archive as it was at any moment. With `--snapshot`, `ci/install_deps.sh`:

1. installs the CA certificates if they are missing, from the archive that
   the image names, because the snapshot service answers HTTPS only;
2. sets `APT::Snapshot` to the time in `ci/apt-snapshot.txt`, so that every
   later `apt-get` reads the archive as it was then;
3. gives the packages of that archive the priority 1001, above which APT
   prefers their version even to a newer one already installed;
4. upgrades, or downgrades, every installed package to its version in the
   snapshot, then installs the packages of the requested profiles.

A job installs `git` from the live archive before it checks out the
repository, since the snapshot time is part of the repository. Step 4 then
replaces that `git` with the version of the snapshot. The packages of a job
therefore depend neither on the day it runs nor on what the image or an
earlier step installed.

`--snapshot` rewrites the APT configuration of the system. It is meant for
containers: on a workstation, run `ci/install_deps.sh` without it.

### Not pinned

- The runner: the host kernel and its Docker engine, which GitHub updates.
- The Dockerfile job, which checks the Dockerfile with the Docker of the
  runner.
- The rolling lane, on purpose (see below).

## Refreshing the pins

A snapshot freezes security updates along with everything else. The image
digest and the snapshot are therefore refreshed together, at least every
month, and as soon as a security update matters to the build (a compiler,
`git`, or the TLS library that downloads the pinned tools):

1. Find the digest of the image index:
   `docker buildx imagetools inspect ubuntu:26.04`.
2. Take a snapshot time later than the publication of that image: the start
   of the current day in UTC, such as `20261206T000000Z`.
3. Replace the digest in the Dockerfile and in every workflow, and the time
   in `ci/apt-snapshot.txt`. The workflow tests fail until all of them
   agree.
4. Open a pull request. CI then runs on the new inputs.

## Rolling lane

`.github/workflows/upstream.yml` runs some CI jobs every week on the rolling
inputs: the `ubuntu:26.04` tag instead of its digest, and the live archive
instead of the snapshot. These jobs are the static analysis, the GCC and
Clang release builds with their tests, and the documentation. A failure
there does not block anything. It shows what the next refresh of the pins
will have to fix, such as a new compiler warning, and it is investigated
before that refresh.

## Local image

`ci/run_local.sh` builds the development image from the same pins and
names it `libxxh3-ci:HASH`. HASH derives from the files that the image is
built from: the Dockerfile, `ci/apt-snapshot.txt` and the scripts that it
runs. A change to one of them therefore builds a new image, and a local
job never runs in a stale one.
