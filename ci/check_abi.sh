#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Check that the working tree keeps the binary interface of the latest
# stable release, as its existing consumers see it.
#
# Usage: ci/check_abi.sh WORK_DIR
#
# - The baseline is the latest stable release tag (vX.Y.Z) reachable from
#   the parent of HEAD, so that a release commit is compared with the
#   release before it. XXH3_ABI_BASELINE names another tag. Its sources
#   come from git archive, so the clone needs its tags.
# - The baseline and the working tree are built the same way: shared
#   library, debug information, same compiler. tools/check_abi.py
#   compares them with abidiff; the report is WORK_DIR/abi-report.txt.
# - The baseline's API test, regression test and example are built from
#   its sources against its installed package (test/compat), and pass
#   against it. Its library is then removed: they must fail to start
#   without a library, and pass with the candidate's alone. A candidate
#   with a greater MAJOR version has a new SONAME, so they are not run
#   against it. A candidate of another version reports that version, so
#   the checks of the API test that compare it with the baseline's
#   headers must fail, and only they (test/compat/run_api.cmake).
# Set XXH3_TOOLCHAIN_FILE to a CMake toolchain file to check another
# architecture; the programs then run under its emulator.
set -eu

if [ "$#" -ne 1 ]; then
    echo "usage: check_abi.sh WORK_DIR" >&2
    exit 2
fi

root="$(cd "$(dirname "$0")/.." && pwd)"
work="$1"
toolchain="${XXH3_TOOLCHAIN_FILE:-}"
tag="${XXH3_ABI_BASELINE:-}"
if [ -z "${tag}" ] && ! tag="$(git -C "${root}" describe --tags --abbrev=0 \
    --match 'v[0-9]*.[0-9]*.[0-9]*' --exclude 'v*-*' HEAD^)"; then
    echo "check_abi: no stable release tag before HEAD" \
        "(fetch the tags, or set XXH3_ABI_BASELINE)" >&2
    exit 1
fi
if ! git -C "${root}" rev-parse --quiet --verify "refs/tags/${tag}" \
    >/dev/null; then
    echo "check_abi: no release tag ${tag}" >&2
    exit 1
fi
baseline_version="${tag#v}"
candidate_version="$(python3 "${root}/tools/version_source.py")"
echo "check_abi: baseline ${tag}, candidate ${candidate_version}"

rm -rf "${work}"
mkdir -p "${work}/baseline-src"
work="$(cd "${work}" && pwd)"
git -C "${root}" archive "${tag}" | tar -x -C "${work}/baseline-src"

# Print a log, then stop: called when a configure or build step fails.
fail_with_log()
{
    cat "$1"
    exit 1
}

# Configure, build and install a library as the comparison needs it:
# $1 is the source tree and $2 the name of the installation.
install_library()
{
    name="$2"
    log="${work}/${name}.log"
    set -- -S "$1" -B "${work}/${name}-build" -G Ninja \
        -DCMAKE_BUILD_TYPE=RelWithDebInfo \
        -DCMAKE_INSTALL_PREFIX="${work}/${name}" \
        -DXXH3_BUILD_STATIC=OFF -DXXH3_BUILD_TESTS=OFF \
        -DXXH3_BUILD_EXAMPLES=OFF
    if [ -n "${toolchain}" ]; then
        set -- "$@" -DCMAKE_TOOLCHAIN_FILE="${toolchain}"
    fi
    cmake "$@" >"${log}" 2>&1 || fail_with_log "${log}"
    cmake --build "${work}/${name}-build" >>"${log}" 2>&1 \
        || fail_with_log "${log}"
    cmake --install "${work}/${name}-build" >>"${log}" 2>&1 \
        || fail_with_log "${log}"
}

# The real file of the shared library of an installation: $1.
library_of()
{
    found="$(find "$1" -name 'libxxh3.so.*.*.*' -type f)"
    if [ -z "${found}" ] || [ "$(echo "${found}" | wc -l)" -ne 1 ]; then
        echo "check_abi: not one shared library under $1" >&2
        exit 1
    fi
    echo "${found}"
}

install_library "${work}/baseline-src" baseline
install_library "${root}" candidate
baseline_library="$(library_of "${work}/baseline")"
candidate_library="$(library_of "${work}/candidate")"

python3 "${root}/tools/check_abi.py" --report "${work}/abi-report.txt" \
    "${baseline_version}" "${baseline_library}" "${candidate_library}"

if [ "${candidate_version%%.*}" -gt "${baseline_version%%.*}" ]; then
    echo "check_abi: new MAJOR version, so the ${tag} consumers are not run"
    exit 0
fi

consumers="${work}/consumers"
config="$(find "${work}/baseline" -name libxxh3Config.cmake)"
set -- -S "${root}/test/compat" -B "${consumers}" -G Ninja \
    -DCMAKE_BUILD_TYPE=RelWithDebInfo \
    -Dlibxxh3_DIR="$(dirname "${config}")" \
    -DXXH3_COMPAT_SOURCE="${work}/baseline-src" \
    -DXXH3_COMPAT_VERSION="${baseline_version}"
if [ -n "${toolchain}" ]; then
    set -- "$@" -DCMAKE_TOOLCHAIN_FILE="${toolchain}"
fi
cmake "$@" >"${consumers}.log" 2>&1 || fail_with_log "${consumers}.log"
cmake --build "${consumers}" >>"${consumers}.log" 2>&1 \
    || fail_with_log "${consumers}.log"

ctest --test-dir "${consumers}" --output-on-failure
echo "check_abi: ${tag} consumers with the ${tag} library: ok"

# Only the candidate library remains, so the loader cannot fall back on
# the baseline's through the programs' RUNPATH.
rm -f "$(dirname "${baseline_library}")"/libxxh3.so*
if ctest --test-dir "${consumers}" >"${work}/no-library.log" 2>&1; then
    echo "check_abi: the consumers ran without a libxxh3 library" >&2
    exit 1
fi
XXH3_COMPAT_CANDIDATE_VERSION="${candidate_version}" \
    LD_LIBRARY_PATH="$(dirname "${candidate_library}")" \
    ctest --test-dir "${consumers}" --output-on-failure
echo "check_abi: ${tag} consumers with the candidate library: ok"
