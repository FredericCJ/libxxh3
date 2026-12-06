#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Run CI jobs locally in the development container. Each job runs
# ci/run_job.sh, as the jobs of .github/workflows/ci.yml do.
#
# Usage: ci/run_local.sh [-i IMAGE] [-b BUILD_DIR] JOB...
#
# JOB is a job of ci/run_job.sh: a CMake workflow preset without its
# "ci-" prefix (cmake --list-presets=workflow lists them), style, tooling,
# dockerfile, lint, package-ARCH, reproducible-ARCH, abi-ARCH or sbom.
# "all" runs style, tooling, dockerfile, lint, the x86-64 and RV64
# packages and ABI checks, every workflow that an x86-64 host can run,
# then the reproducibility checks of the x86-64 and RV64 archives. The
# dockerfile job runs on the host, which has Docker.
#
# The image is built from ci/docker/Dockerfile when it is missing. Its
# default name, libxxh3-ci:HASH, derives from the files it is built from
# (the Dockerfile, ci/apt-snapshot.txt and the scripts it runs), so that a
# change to one of them builds a new image. The sources are mounted
# read-only; build trees go to BUILD_DIR (default: build/ in the
# repository). In a git worktree, the repository's common git directory
# is also mounted, read-only, at its own path.
set -eu

root="$(cd "$(dirname "$0")/.." && pwd)"
inputs="$(cd "${root}/ci" && cat docker/Dockerfile apt-snapshot.txt \
    install_deps.sh install_sde.sh | sha256sum)"
image="libxxh3-ci:$(printf '%.12s' "${inputs}")"
build="${root}/build"

usage()
{
    sed -n '/^# Usage:/,/^# is also mounted/p' "$0" | sed 's/^# \{0,1\}//'
    exit 2
}

while getopts "i:b:h" option; do
    case "${option}" in
        i) image="${OPTARG}" ;;
        b) build="${OPTARG}" ;;
        *) usage ;;
    esac
done
shift $((OPTIND - 1))
[ "$#" -gt 0 ] || usage

workflows="gcc-release clang-release limb scalar-gcc scalar-clang \
asan-gcc asan-clang valgrind reference coverage analyzer docs x86-sse2 \
x86-avx2 x86-avx512-skx x86-avx512-spr aarch64-gcc aarch64-clang \
riscv64-clang riscv64-gcc s390x-clang i686-gcc i686-limb"

if ! docker image inspect "${image}" >/dev/null 2>&1; then
    docker build -t "${image}" -f "${root}/ci/docker/Dockerfile" \
        "${root}/ci"
fi
mkdir -p "${build}"
# The build tree is mounted at /src/build, inside the read-only mount of
# the sources, where Docker cannot create the mount point. Create it in
# the sources, as build/, which git ignores.
mkdir -p "${root}/build"
# A worktree's .git file names a directory inside the main repository's
# .git, so git needs that directory at the same path in the container.
common="$(git -C "${root}" rev-parse --path-format=absolute --git-common-dir)"

run()
{
    echo "=== ${1}"
    if [ "${1}" = "dockerfile" ]; then
        "${root}/ci/run_job.sh" dockerfile
        return
    fi
    docker run --rm --user "$(id -u):$(id -g)" --env HOME=/tmp \
        --volume "${root}:/src:ro" --volume "${build}:/src/build" \
        --volume "${common}:${common}:ro" \
        --workdir /src "${image}" ci/run_job.sh "${1}"
}

failed=""
for job in "$@"; do
    if [ "${job}" = "all" ]; then
        jobs="style tooling dockerfile lint package-x86_64 package-riscv64 \
abi-x86_64 abi-riscv64 ${workflows} reproducible-x86_64 reproducible-riscv64"
    else
        jobs="${job}"
    fi
    for name in ${jobs}; do
        run "${name}" || failed="${failed} ${name}"
    done
done

if [ -n "${failed}" ]; then
    echo "run_local: failed:${failed}" >&2
    exit 1
fi
echo "run_local: all jobs passed"
