# Reproducible builds

This page explains how libxxh3 keeps the inputs of its builds fixed, how
they are kept up to date, and how its release archives come out the same
from every build:

- a CI job installs the same tools whenever it runs, so a result changes
  only when the code or a pin changes, and only through a reviewed pull
  request;
- a release archive depends only on the tagged commit and on those pins,
  and CI rebuilds each one on another runner to show it.

## Pinned inputs

| Input | Pinned by | Where |
| --- | --- | --- |
| Base image | The digest of the `ubuntu:26.04` image index, which covers x86-64 and arm64 | Every `container:` of `.github/workflows/*.yml`, and the `FROM` line of `ci/docker/Dockerfile` |
| Ubuntu packages | A snapshot of the Ubuntu archive, named in `ci/apt-snapshot.txt` | `ci/install_deps.sh --snapshot`, in every CI job and in the development image |
| Linters | Their SHA-256 and version, in `ci/tools.lock` | `ci/install_tools.sh` |
| Python checkers | Their versions and hashes, in `tools/uv.lock` | `uv sync --locked` |
| Intel SDE | Its SHA-256, in `ci/install_sde.sh` | The AVX-512 jobs |
| CMake 3.25, the oldest that the project accepts | Its SHA-256, in `ci/cmake.lock`, from the checksum list that Kitware signs | `ci/install_tools.sh --lock`, in the `cmake-minimum` job |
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

## Reproducible archives

Every release archive depends only on the tagged commit and on the pinned
inputs. Built again from the tag, it is identical to the published one,
byte for byte.

| Archive | Built by | Made reproducible by |
| --- | --- | --- |
| `libxxh3-X.Y.Z-linux-ARCH.tar.gz` | CPack, in `ci/run_job.sh package-ARCH` | `tools/repro_archive.py normalize` |
| `libxxh3-X.Y.Z-docs-html.tar.gz` | Doxygen, in `ci/run_job.sh docs` | `tools/repro_archive.py pack` |
| `libxxh3-X.Y.Z-src.tar.gz` | `git archive`, in `ci/run_job.sh docs` | `git archive` itself: the member times are the commit time, and the gzip header has no time |

The SPDX inventory, `libxxh3-X.Y.Z.spdx.json`, is not rebuilt: it is a
function of the archives, of the tool versions that the package jobs
record and of the commit time, which dates it, and
`tools/tests/test_make_sbom.py` checks that the same inputs give the same
bytes. So is the compliance summary, `libxxh3-X.Y.Z-compliance.md`: a
function of the records in `doc/compliance/` and of the commit. The
validation report, `libxxh3-X.Y.Z-validation.md`, is not: it records the
test runs of one CI run, with the processors they ran on.

`tools/repro_archive.py` writes the same canonical form whatever the build
directory, the umask, the user, the file system and the time of the build:

- the members in the byte order of their names;
- owner and group 0, without user or group names;
- mode 0755 for directories and executable files, 0644 for the other files
  and 0777 for symbolic links;
- one time for every member, `SOURCE_DATE_EPOCH`, which `ci/run_job.sh`
  sets to the time of the commit;
- the POSIX.1-2001 (pax) format, compressed by gzip at level 9, with
  neither a file name nor a time in the gzip header.

The content needs no such treatment. Given the same sources, options and
tools, the compilers and the linker write the same bytes. The release
builds have no debug information, and the library uses no `__FILE__`, so
the build directory leaves no trace in the binaries. Doxygen shows the
paths of the documented files relative to the source tree. If a later
change brought a build path into an archive, the check below would fail,
and `-ffile-prefix-map` would be the remedy.

### The reproducibility check

The `Reproducible ARCH` jobs of CI (`ci/run_job.sh reproducible-ARCH`) run
on other runners than the jobs that built the archives. Each one:

1. copies the committed sources to another directory;
2. rebuilds there the package of ARCH, and on x86-64 the documentation and
   source archives, under another umask (0027), time zone (UTC+14) and
   locale (`C.UTF-8`), without running the tests;
3. compares the SHA-256 of each archive with that of the archive built by
   the package job, or by the documentation job.

Any difference fails the job. diffoscope then writes what differs to
`build/reproducible-ARCH/`, which CI keeps as an artifact.

## Checking a release yourself

The archives of a release can be rebuilt from its tag, with Docker on an
x86-64 host, to check that they come from that commit:

```sh
git clone https://github.com/FredericCJ/libxxh3.git
cd libxxh3
git checkout vX.Y.Z
mkdir -p build/packages
gh release download vX.Y.Z --dir build/packages \
    --pattern 'libxxh3-X.Y.Z-linux-x86_64.tar.gz' \
    --pattern 'libxxh3-X.Y.Z-docs-html.tar.gz' \
    --pattern 'libxxh3-X.Y.Z-src.tar.gz'
ci/run_local.sh reproducible-x86_64
```

The job rebuilds the three archives from the tag, in the image of that
tag, and compares them with the downloaded ones. It prints the SHA-256 of
each archive that matches, and fails on any that does not. The RV64
package can be checked the same way, with `reproducible-riscv64`, and the
AArch64 package on an AArch64 host. This holds for the releases from
1.1.0-rc.1 on; earlier archives were not normalized.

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
