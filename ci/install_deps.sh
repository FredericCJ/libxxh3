#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Install the Ubuntu 26.04 packages required by one or more CI profiles.
# The same profiles are used by the GitHub Actions jobs and by the local
# development image (ci/docker/Dockerfile), so both see identical tools.
#
# Usage: ci/install_deps.sh [--snapshot] <profile> [<profile> ...]
#
# With --snapshot, every package comes from the Ubuntu archive as it was
# at the time that ci/apt-snapshot.txt names (snapshot.ubuntu.com): those
# of the profiles, and those already installed, which are upgraded or
# downgraded to their version in the snapshot. A job then installs the
# same packages whenever it runs. The CI jobs and the development image use
# it; the rolling lane of .github/workflows/upstream.yml does not. It
# rewrites the APT configuration of the system: use it in a container.
#
# Profiles:
#   base       git, CMake, Ninja, Python, pkg-config and archive tools
#   gcc        GCC 15 with G++ (native)
#   clang      Clang/LLVM 21 (C and C++) with lld and sanitizer runtimes
#   lint       clang-format, clang-tidy and cppcheck
#   docs       Doxygen and Graphviz
#   coverage   gcovr
#   valgrind   Valgrind
#   abi        libabigail tools (abidiff)
#   repro      diffoscope, which explains why two archives differ
#   release    GitHub CLI, which asks whether CI passed on a release commit
#   i686       32-bit x86 GCC 15 cross toolchain (C and C++), sysroot and QEMU
#   aarch64    AArch64 GCC 15 cross toolchain (C and C++), sysroot and QEMU
#   riscv64    RV64 GCC 15/16 cross toolchains (C++ with 16), sysroot and QEMU
#   s390x      s390x (big-endian) cross toolchain (C and C++), sysroot and QEMU
#   x86emu     QEMU user-mode emulation for x86-64 CPU models
#   all        every profile above
set -eu

packages=""

add_profile()
{
    case "$1" in
        base)
            packages="${packages} ca-certificates curl file git make cmake \
ninja-build openssh-client pkg-config python3 xz-utils"
            ;;
        gcc)
            packages="${packages} gcc-15 g++-15 libc6-dev"
            ;;
        clang)
            packages="${packages} clang-21 lld-21 llvm-21 libclang-rt-21-dev \
libc6-dev"
            ;;
        lint)
            packages="${packages} clang-format-21 clang-tidy-21 cppcheck"
            ;;
        docs)
            packages="${packages} doxygen graphviz"
            ;;
        coverage)
            packages="${packages} gcovr"
            ;;
        valgrind)
            packages="${packages} valgrind"
            ;;
        abi)
            packages="${packages} abigail-tools"
            ;;
        repro)
            packages="${packages} diffoscope-minimal"
            ;;
        release)
            packages="${packages} gh"
            ;;
        i686)
            packages="${packages} gcc-15-i686-linux-gnu g++-15-i686-linux-gnu \
libc6-dev-i386-cross qemu-user"
            ;;
        aarch64)
            packages="${packages} gcc-15-aarch64-linux-gnu \
g++-15-aarch64-linux-gnu libc6-dev-arm64-cross qemu-user"
            ;;
        riscv64)
            packages="${packages} gcc-15-riscv64-linux-gnu \
gcc-16-riscv64-linux-gnu g++-16-riscv64-linux-gnu \
binutils-riscv64-linux-gnu libc6-dev-riscv64-cross qemu-user"
            ;;
        s390x)
            packages="${packages} gcc-15-s390x-linux-gnu \
g++-15-s390x-linux-gnu binutils-s390x-linux-gnu libc6-dev-s390x-cross \
qemu-user"
            ;;
        x86emu)
            packages="${packages} qemu-user"
            ;;
        all)
            for profile in base gcc clang lint docs coverage valgrind abi \
                repro release aarch64 riscv64 s390x x86emu; do
                add_profile "${profile}"
            done
            # The i686 cross toolchain is only published for x86-64 hosts.
            if [ "$(dpkg --print-architecture)" = "amd64" ]; then
                add_profile i686
            fi
            ;;
        *)
            echo "install_deps.sh: unknown profile '$1'" >&2
            exit 2
            ;;
    esac
}

usage()
{
    echo "usage: install_deps.sh [--snapshot] <profile> [<profile> ...]" >&2
    exit 2
}

snapshot=""
if [ "${1:-}" = "--snapshot" ]; then
    snapshot="$(grep -v -e '^#' -e '^$' "$(dirname "$0")/apt-snapshot.txt" \
        || true)"
    if ! printf '%s\n' "${snapshot}" | grep -qx '[0-9]\{8\}T[0-9]\{6\}Z'; then
        echo "install_deps.sh: ci/apt-snapshot.txt names no snapshot" \
            "(expected YYYYMMDDTHHMMSSZ)" >&2
        exit 1
    fi
    shift
fi
[ "$#" -gt 0 ] || usage

for profile in "$@"; do
    add_profile "${profile}"
done

if [ "$(id -u)" -ne 0 ]; then
    sudo_cmd="sudo"
else
    sudo_cmd=""
fi

export DEBIAN_FRONTEND=noninteractive
if [ -n "${snapshot}" ]; then
    # snapshot.ubuntu.com answers HTTPS only, so the CA certificates come
    # first, from the archive that the image names (its InRelease files are
    # signed either way).
    if ! dpkg-query -W -f '${Status}' ca-certificates 2>/dev/null \
        | grep -q 'install ok installed'; then
        ${sudo_cmd} apt-get update -q
        ${sudo_cmd} apt-get install -q -y --no-install-recommends \
            ca-certificates
    fi
    printf 'APT::Snapshot "%s";\n' "${snapshot}" \
        | ${sudo_cmd} tee /etc/apt/apt.conf.d/50libxxh3-snapshot >/dev/null
    # A priority above 1000 makes the snapshot's version the candidate even
    # when a newer one is installed. The installed packages have no origin,
    # so they keep the default priority.
    printf 'Package: *\nPin: release o=Ubuntu\nPin-Priority: 1001\n' \
        | ${sudo_cmd} tee /etc/apt/preferences.d/libxxh3-snapshot >/dev/null
    echo "install_deps.sh: Ubuntu archive snapshot ${snapshot}"
fi
${sudo_cmd} apt-get update -q
if [ -n "${snapshot}" ]; then
    ${sudo_cmd} apt-get dist-upgrade -q -y --no-install-recommends \
        --allow-downgrades
fi
# shellcheck disable=SC2086 # word splitting of the package list is intended
${sudo_cmd} apt-get install -q -y --no-install-recommends --allow-downgrades \
    ${packages}

# Expose the versioned LLVM tools under their plain names.
for tool in clang clang++ clang-format clang-tidy run-clang-tidy ld.lld \
    llvm-nm llvm-objdump llvm-readelf llvm-ar llvm-ranlib; do
    if [ -x "/usr/bin/${tool}-21" ] && [ ! -e "/usr/local/bin/${tool}" ]; then
        ${sudo_cmd} ln -s "/usr/bin/${tool}-21" "/usr/local/bin/${tool}"
    fi
done

# Expose GCC 15 under its plain name when only the versioned driver exists.
if [ -x /usr/bin/gcc-15 ] && [ ! -e /usr/bin/gcc ] \
    && [ ! -e /usr/local/bin/gcc ]; then
    ${sudo_cmd} ln -s /usr/bin/gcc-15 /usr/local/bin/gcc
fi
if [ -x /usr/bin/gcc-15 ] && [ ! -e /usr/bin/cc ] \
    && [ ! -e /usr/local/bin/cc ]; then
    ${sudo_cmd} ln -s /usr/bin/gcc-15 /usr/local/bin/cc
fi
if [ -x /usr/bin/g++-15 ] && [ ! -e /usr/bin/g++ ] \
    && [ ! -e /usr/local/bin/g++ ]; then
    ${sudo_cmd} ln -s /usr/bin/g++-15 /usr/local/bin/g++
fi
if [ -x /usr/bin/g++-15 ] && [ ! -e /usr/bin/c++ ] \
    && [ ! -e /usr/local/bin/c++ ]; then
    ${sudo_cmd} ln -s /usr/bin/g++-15 /usr/local/bin/c++
fi
