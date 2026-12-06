#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Run one CI job in the CI environment, from the repository root.
#
# Usage: ci/run_job.sh JOB
#
# JOB is the name of a CMake workflow preset without its "ci-" prefix
# (cmake --list-presets=workflow lists them), or one of the jobs below.
# The workflows that run the test suite (all but analyzer, bench and
# docs) and the package-ARCH jobs then write the evidence of their test
# runs to build/validation/JOB-MACHINE.json (tools/validation_report.py
# collect), even when a test fails. The docs job also writes the release
# archives of the documentation and of the sources, and the compliance
# summary of the release (tools/compliance_summary.py), to build/packages/.
# Every archive takes its times from the commit (SOURCE_DATE_EPOCH) and is
# written by tools/repro_archive.py or git archive, so that a rebuild gives
# the same bytes. The other jobs are:
#   style          clang-format, BARR-C:2018 checker and changelog check
#   tooling        linters and tests of the tooling: shell scripts
#                  (shellcheck, shfmt), workflows (actionlint, zizmor
#                  with its pedantic persona),
#                  Dockerfile (hadolint), CMake files (gersemi) and
#                  Python (ruff, mypy --strict, pytest)
#   dockerfile     BuildKit checks of ci/docker/Dockerfile (needs Docker)
#   lint           clang-tidy and cppcheck with MISRA C, for x86-64,
#                  AArch64 and RV64
#   package-ARCH   release archive for ARCH (x86_64, aarch64 or riscv64),
#                  checked as a client uses it
#   reproducible-ARCH
#                  rebuilds the release archive for ARCH, and on x86_64
#                  those of the docs job, from a copy of the sources at
#                  another path, under another umask, time zone and locale;
#                  each must equal the one in build/packages/ (built by
#                  the package-ARCH and docs jobs), or diffoscope explains
#                  the difference in build/reproducible-ARCH/
#   cmake-minimum  the cmake-minimum workflow, with the oldest CMake that
#                  CMakeLists.txt accepts (ci/cmake.lock, installed into
#                  build/cmake-tools), then ninja -t missingdeps on its
#                  build: every use of a generated file must depend on it
#   abi-ARCH       binary interface of the working tree against the latest
#                  stable release, for ARCH (x86_64 and aarch64 natively,
#                  riscv64 cross-compiled), with the release's consumers
#   upstream-oracle
#                  reference tests against the dev branch of xxHash
#                  instead of the pinned release (needs the network)
#   sbom           the SPDX 2.3 inventory of the release archives in
#                  build/packages/ (tools/make_sbom.py), from the evidence
#                  of the package jobs in build/validation/; the validator
#                  of the SPDX project must accept it, and tools/check_dist.py
#                  must find it true to the archives
#
# The GitHub Actions jobs (.github/workflows/ci.yml) and the local runner
# (ci/run_local.sh) both call this script, so a job runs the same commands
# in both places. ci/install_deps.sh installs the tools it needs.
set -eu

cd "$(dirname "$0")/.."

# The time of every archive member, and of anything else that a tool would
# date: the commit time, unless the caller chose one.
if [ -z "${SOURCE_DATE_EPOCH:-}" ] \
    && git rev-parse --quiet --verify HEAD >/dev/null 2>&1; then
    SOURCE_DATE_EPOCH="$(git log -1 --format=%ct HEAD)"
    export SOURCE_DATE_EPOCH
fi

style()
{
    # The gate fixtures (test/gates) are noncompliant on purpose: the gate
    # tests of the lint job check them.
    git ls-files --cached --others --exclude-standard -- "*.c" "*.h" "*.cpp" \
        ':(exclude)test/gates/*' \
        | xargs clang-format --dry-run -Werror
    # A header template (*.h.in) is not C until CMake configures it:
    # format the version header that the build generates and installs.
    generated="$(mktemp -d)"
    cmake -D "XXH3_VERSION_HEADER=${generated}/xxh3_version.h" \
        -P cmake/Xxh3VersionHeader.cmake
    clang-format --dry-run -Werror --style=file:.clang-format \
        "${generated}/xxh3_version.h"
    rm -r "${generated}"
    python3 tools/check_style.py
    python3 tools/check_changelog.py
}

# Print the tracked shell scripts: the files whose first line is a POSIX sh
# or bash interpreter line, whatever their name.
shell_scripts()
{
    git ls-files | while IFS= read -r file; do
        case "$(head -n 1 "${file}")" in
            '#!/bin/sh' | '#!/usr/bin/env sh' | \
                '#!/bin/bash' | '#!/usr/bin/env bash')
                printf '%s\n' "${file}"
                ;;
            *) ;;
        esac
    done
}

# Put the pinned linters (ci/tools.lock) and the locked Python environment
# (tools/uv.lock) first on the PATH. They live in the build tree, which
# persists between local runs; the sources may be mounted read-only.
python_tools()
{
    tools="$(pwd)/build/tooling"
    ci/install_tools.sh "${tools}"
    PATH="${tools}/bin:${PATH}"
    UV_CACHE_DIR="${tools}/uv-cache"
    UV_PROJECT_ENVIRONMENT="${tools}/venv"
    UV_PYTHON_DOWNLOADS="never"
    RUFF_CACHE_DIR="${tools}/ruff-cache"
    MYPY_CACHE_DIR="${tools}/mypy-cache"
    PYTHONDONTWRITEBYTECODE=1
    export PATH UV_CACHE_DIR UV_PROJECT_ENVIRONMENT UV_PYTHON_DOWNLOADS \
        RUFF_CACHE_DIR MYPY_CACHE_DIR PYTHONDONTWRITEBYTECODE
    uv sync --locked --project tools --quiet
    PATH="${UV_PROJECT_ENVIRONMENT}/bin:${PATH}"
}

tooling()
{
    python_tools
    scripts="$(shell_scripts)"
    if [ -z "${scripts}" ]; then
        echo "tooling: no shell script found" >&2
        exit 1
    fi
    echo "tooling: shell scripts"
    printf '%s\n' "${scripts}" | sed 's/^/    /'
    # shellcheck disable=SC2086 # one argument per script
    shellcheck ${scripts}
    # shellcheck disable=SC2086 # one argument per script
    shfmt --diff ${scripts}
    echo "tooling: workflows"
    actionlint
    zizmor --quiet --persona pedantic .github
    echo "tooling: Dockerfile"
    hadolint ci/docker/Dockerfile
    echo "tooling: CMake files"
    git ls-files -- CMakeLists.txt '*/CMakeLists.txt' '*.cmake' \
        | xargs gersemi --check --no-cache
    echo "tooling: Python"
    (
        cd tools
        ruff check --no-fix .
        ruff format --check .
        mypy
        pytest -q -p no:cacheprovider
    )
}

dockerfile()
{
    docker build --check -f ci/docker/Dockerfile ci
}

lint()
{
    tidy="$(command -v run-clang-tidy || command -v run-clang-tidy-21)"
    sources="^$(pwd)/(src|test|bench|example)/"
    cmake --workflow --preset ci-lint
    "${tidy}" -p build/lint -quiet "${sources}"
    python3 tools/run_cppcheck.py build/lint
    for preset in aarch64-clang riscv64-clang; do
        cmake --preset "${preset}" >/dev/null
        "${tidy}" -p "build/${preset}" -quiet "${sources}"
        python3 tools/run_cppcheck.py "build/${preset}"
    done
}

# Run the workflow preset ci-$1, which runs the test suite, then collect
# the evidence of its test runs as job $2, even when a test failed, so that
# the evidence shows the failure.
tested_workflow()
{
    status=0
    cmake --workflow --preset "ci-$1" || status=$?
    python3 tools/validation_report.py collect --workflow "ci-$1" \
        --job "$2" --commit "${GITHUB_SHA:-$(git rev-parse HEAD)}" \
        --output "build/validation/$2-$(uname -m).json" \
        || [ "${status}" -ne 0 ] || status=1
    return "${status}"
}

package()
{
    arch="$1"
    rm -f build/packages/libxxh3-*-linux-"${arch}".tar.gz
    tested_workflow "release-${arch}" "package-${arch}"
    python3 tools/repro_archive.py normalize \
        build/packages/libxxh3-*-linux-"${arch}".tar.gz
    # The name, root directory and version fields carry the full version.
    python3 tools/check_dist.py "$(python3 tools/version_source.py)" \
        build/packages/libxxh3-*-linux-"${arch}".tar.gz
    rm -rf "build/unpacked-${arch}"
    mkdir -p "build/unpacked-${arch}"
    tar -xzf build/packages/libxxh3-*-linux-"${arch}".tar.gz \
        -C "build/unpacked-${arch}"
    if [ "${arch}" = "riscv64" ]; then
        XXH3_TOOLCHAIN_FILE="$(pwd)/cmake/toolchains/riscv64-linux-gnu-clang.cmake"
        export XXH3_TOOLCHAIN_FILE
    else
        # GCC built the library; consumers built by both compilers.
        XXH3_CXX_COMPILERS="g++ clang++"
        export XXH3_CXX_COMPILERS
    fi
    ci/check_package.sh "build/unpacked-${arch}"/libxxh3-*-linux-"${arch}"
}

# The HTML documentation built in $1/build/docs, as a release archive in
# $1/build/packages.
docs_archive()
{
    version="$(python3 tools/version_source.py)"
    mkdir -p "$1/build/packages"
    python3 tools/repro_archive.py pack \
        --root "libxxh3-${version}-docs-html" \
        --output "$1/build/packages/libxxh3-${version}-docs-html.tar.gz" \
        "$1/build/docs/doc/html"
}

# The committed sources, as a release archive in $1. git archive takes the
# member times from the commit, and compresses without a time or a name.
source_archive()
{
    version="$(python3 tools/version_source.py)"
    mkdir -p "$1"
    git archive --format=tar.gz --prefix="libxxh3-${version}/" \
        --output="$1/libxxh3-${version}-src.tar.gz" HEAD
}

# The documentation, then the release archives that do not depend on the
# architecture: the documentation and the sources.
docs()
{
    cmake --workflow --preset ci-docs
    # The API reference against the headers, as installed, and the
    # version script.
    python3 tools/check_api_inventory.py --xml build/docs/doc/xml \
        inc/libxxh3/*.h build/docs/inc/libxxh3/xxh3_version.h
    rm -f build/packages/libxxh3-*-docs-html.tar.gz \
        build/packages/libxxh3-*-src.tar.gz \
        build/packages/libxxh3-*-compliance.md
    docs_archive .
    source_archive build/packages
    version="$(python3 tools/version_source.py)"
    stem="build/packages/libxxh3-${version}"
    python3 tools/compliance_summary.py \
        --commit "${GITHUB_SHA:-$(git rev-parse HEAD)}" \
        --output "${stem}-compliance.md" "${version}"
    python3 tools/check_dist.py "${version}" "${stem}-docs-html.tar.gz" \
        "${stem}-src.tar.gz" "${stem}-compliance.md"
    # The record of this build, for the site (ci/docs_site.sh), in the HTML
    # that CI keeps but not in its archive, which must stay reproducible.
    set --
    if [ -n "${GITHUB_RUN_ID:-}" ]; then
        set -- --run "${GITHUB_SERVER_URL}/${GITHUB_REPOSITORY}/actions/runs/${GITHUB_RUN_ID}/attempts/${GITHUB_RUN_ATTEMPT}"
    fi
    python3 tools/docs_site.py build-info \
        --commit "${GITHUB_SHA:-$(git rev-parse HEAD)}" "$@" "${version}" \
        build/docs/doc/html/build-info.json
}

# Write the SPDX inventory of the release archives in build/packages/, from
# the evidence of the package jobs in build/validation/, then validate it
# with the SPDX project's tool and check it against the archives.
sbom()
{
    version="$(python3 tools/version_source.py)"
    stem="build/packages/libxxh3-${version}"
    set -- "${stem}-src.tar.gz" "${stem}-docs-html.tar.gz"
    for arch in x86_64 aarch64 riscv64; do
        set -- "$@" "${stem}-linux-${arch}.tar.gz"
    done
    for archive in "$@"; do
        if [ ! -f "${archive}" ]; then
            echo "run_job.sh: no ${archive} to inventory" >&2
            exit 1
        fi
    done
    python_tools
    # shellcheck disable=SC2046 # one option per evidence file
    python3 tools/make_sbom.py --epoch "$(git log -1 --format=%ct HEAD)" \
        --output "${stem}.spdx.json" \
        $(printf -- '--evidence=%s ' build/validation/package-*.json) \
        "${version}" "$@"
    pyspdxtools -i "${stem}.spdx.json"
    python3 tools/check_dist.py "${version}" "${stem}.spdx.json" "$@"
}

# Rebuild the release archives of $1, and on x86_64 those of the docs job,
# then compare each with the one in build/packages/, which another build
# wrote: in CI, the package and docs jobs, on other runners. The rebuild
# starts from the committed sources, copied to another path, and runs under
# another umask, time zone and locale. diffoscope explains a difference.
reproducible()
{
    arch="$1"
    version="$(python3 tools/version_source.py)"
    out="$(pwd)/build/reproducible-${arch}"
    names="libxxh3-${version}-linux-${arch}.tar.gz"
    if [ "${arch}" = "x86_64" ]; then
        names="${names} libxxh3-${version}-docs-html.tar.gz"
        names="${names} libxxh3-${version}-src.tar.gz"
    fi
    for name in ${names}; do
        if [ ! -f "build/packages/${name}" ]; then
            echo "run_job.sh: no build/packages/${name} to compare with" >&2
            exit 1
        fi
    done
    rm -rf "${out}"
    mkdir -p "${out}/rebuilt"
    work="$(mktemp -d)"
    copy="${work}/libxxh3-rebuilt"
    mkdir "${copy}"
    (
        umask 0027
        git archive HEAD | tar -x -C "${copy}"
        cd "${copy}"
        TZ="UTC-14"
        LC_ALL="C.UTF-8"
        export TZ LC_ALL
        cmake --preset "release-${arch}" >/dev/null
        cmake --build --preset "release-${arch}"
        cpack --preset "release-${arch}" >/dev/null
        python3 tools/repro_archive.py normalize \
            build/packages/libxxh3-*-linux-"${arch}".tar.gz
        if [ "${arch}" = "x86_64" ]; then
            cmake --workflow --preset ci-docs >/dev/null
            docs_archive .
        fi
    )
    cp "${copy}"/build/packages/libxxh3-*.tar.gz "${out}/rebuilt/"
    if [ "${arch}" = "x86_64" ]; then
        source_archive "${out}/rebuilt"
    fi
    rm -rf "${work}"
    status=0
    for name in ${names}; do
        before="$(sha256sum <"build/packages/${name}" | cut -c1-64)"
        after="$(sha256sum <"${out}/rebuilt/${name}" | cut -c1-64)"
        if [ "${before}" = "${after}" ]; then
            echo "reproducible: ${name} ${after}"
        else
            echo "run_job.sh: ${name} is not reproducible:" \
                "${before}, then ${after}" >&2
            diffoscope --text "${out}/${name}.diffoscope.txt" \
                "build/packages/${name}" "${out}/rebuilt/${name}" || true
            status=1
        fi
    done
    return "${status}"
}

# The release build and its tests with the oldest CMake that CMakeLists.txt
# accepts, which ci/cmake.lock pins. A dependency on a generated file that
# the build does not declare would let a target build before its input:
# ninja -t missingdeps fails on one.
cmake_minimum()
{
    tools="$(pwd)/build/cmake-tools"
    ci/install_tools.sh --lock ci/cmake.lock "${tools}"
    PATH="${tools}/bin:${PATH}"
    export PATH
    required="$(sed -n 's/^cmake_minimum_required(VERSION \([0-9.]*\)).*/\1/p' \
        CMakeLists.txt)"
    found="$(cmake --version | head -n 1)"
    case "${found}" in
        "cmake version ${required}."*) ;;
        *)
            echo "run_job.sh: cmake-minimum needs CMake ${required}," \
                "not '${found}'" >&2
            exit 1
            ;;
    esac
    tested_workflow cmake-minimum cmake-minimum
    ninja -C build/cmake-minimum -t missingdeps
}

# The binary interface against the latest stable release (ci/check_abi.sh):
# $1 is the architecture. RV64 is cross-compiled and runs under QEMU; the
# others need a host of their architecture.
abi()
{
    arch="$1"
    if [ "${arch}" = "riscv64" ]; then
        XXH3_TOOLCHAIN_FILE="$(pwd)/cmake/toolchains/riscv64-linux-gnu-clang.cmake"
        export XXH3_TOOLCHAIN_FILE
    elif [ "${arch}" != "$(uname -m)" ]; then
        echo "run_job.sh: abi-${arch} needs an ${arch} host" >&2
        exit 2
    fi
    ci/check_abi.sh "build/abi-${arch}"
}

# The reference tests against the dev branch of xxHash, which the pinned
# oracle (cmake/Xxh3Oracle.cmake) does not follow. .github/workflows/
# upstream.yml runs it every week; it does not gate changes.
upstream_oracle()
{
    sources=build/upstream-xxhash
    rm -rf "${sources}" build/upstream-reference
    git clone --quiet --depth 1 --branch dev \
        https://github.com/Cyan4973/xxHash.git "${sources}"
    label="xxHash dev $(git -C "${sources}" rev-parse HEAD)"
    echo "upstream oracle: ${label}"
    cmake --preset reference -B build/upstream-reference \
        -DXXH3_ORACLE_SOURCE_DIR="$(pwd)/${sources}" \
        -DXXH3_ORACLE_LABEL="${label}"
    cmake --build build/upstream-reference
    ctest --test-dir build/upstream-reference --label-regex '^reference$' \
        --parallel 4 --output-on-failure
}

if [ "$#" -ne 1 ]; then
    sed -n '/^# Usage:/,/^# in both/p' "$0" | sed 's/^# \{0,1\}//' >&2
    exit 2
fi

case "$1" in
    style)
        style
        ;;
    tooling)
        tooling
        ;;
    dockerfile)
        dockerfile
        ;;
    lint)
        lint
        ;;
    package-x86_64 | package-aarch64 | package-riscv64)
        package "${1#package-}"
        ;;
    reproducible-x86_64 | reproducible-aarch64 | reproducible-riscv64)
        reproducible "${1#reproducible-}"
        ;;
    docs)
        docs
        ;;
    abi-x86_64 | abi-aarch64 | abi-riscv64)
        abi "${1#abi-}"
        ;;
    upstream-oracle)
        upstream_oracle
        ;;
    sbom)
        sbom
        ;;
    cmake-minimum)
        cmake_minimum
        ;;
    analyzer | bench)
        # These workflows do not run the test suite.
        cmake --workflow --preset "ci-$1"
        ;;
    *)
        tested_workflow "$1" "$1"
        ;;
esac
