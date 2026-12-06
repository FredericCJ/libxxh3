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
# Usage: ci/install_deps.sh <profile> [<profile> ...]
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
#   reference  upstream xxHash (differential tests)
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
        reference)
            packages="${packages} libxxhash-dev"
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
                reference aarch64 riscv64 s390x x86emu; do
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

if [ "$#" -eq 0 ]; then
    echo "usage: install_deps.sh <profile> [<profile> ...]" >&2
    exit 2
fi

for profile in "$@"; do
    add_profile "${profile}"
done

if [ "$(id -u)" -ne 0 ]; then
    sudo_cmd="sudo"
else
    sudo_cmd=""
fi

export DEBIAN_FRONTEND=noninteractive
${sudo_cmd} apt-get update -q
# shellcheck disable=SC2086 # word splitting of the package list is intended
${sudo_cmd} apt-get install -q -y --no-install-recommends ${packages}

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
