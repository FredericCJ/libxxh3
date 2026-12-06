#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Check an installed libxxh3 tree as a client sees it: the result of
# "cmake --install" or an unpacked release archive.
#
# Usage: ci/check_package.sh PREFIX [WORK_DIR]
#
# - The exported symbols must match the public interface.
# - The example builds against the CMake package with the default, the
#   static and the shared library, and passes.
# - Natively, the example also builds with pkg-config against the shared
#   and the static library, and passes.
# Set XXH3_TOOLCHAIN_FILE to a CMake toolchain file to check a package of
# another architecture; the example then runs under its emulator.
set -eu

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "usage: check_package.sh PREFIX [WORK_DIR]" >&2
    exit 2
fi

root="$(cd "$(dirname "$0")/.." && pwd)"
prefix="$(cd "$1" && pwd)"
work="${2:-${prefix}-check}"
toolchain="${XXH3_TOOLCHAIN_FILE:-}"
rm -rf "${work}"
mkdir -p "${work}"

library="$(find "${prefix}" -name libxxh3.a | head -n 1)"
config="$(find "${prefix}" -name libxxh3Config.cmake | head -n 1)"
if [ -z "${library}" ] || [ -z "${config}" ]; then
    echo "check_package: no libxxh3 installation under ${prefix}" >&2
    exit 1
fi
libdir="$(dirname "${library}")"

# Print a build log, then stop: called when a configure or build step fails.
fail_with_log()
{
    cat "$1"
    exit 1
}

python3 "${root}/tools/check_symbols.py" "${libdir}"/libxxh3.so.*.*.* \
    "${library}"

for link in default static shared; do
    build="${work}/cmake-${link}"
    set -- -S "${root}/example" -B "${build}" -G Ninja \
        -DCMAKE_BUILD_TYPE=Release \
        -Dlibxxh3_DIR="$(dirname "${config}")" \
        -DXXH3_EXAMPLE_LINK="${link}"
    if [ -n "${toolchain}" ]; then
        set -- "$@" -DCMAKE_TOOLCHAIN_FILE="${toolchain}"
    fi
    cmake "$@" >"${build}.log" 2>&1 || fail_with_log "${build}.log"
    cmake --build "${build}" >>"${build}.log" 2>&1 \
        || fail_with_log "${build}.log"
    ctest --test-dir "${build}" --output-on-failure
    echo "check_package: CMake package, ${link} library: ok"
done

if [ -z "${toolchain}" ]; then
    export PKG_CONFIG_PATH="${libdir}/pkgconfig"
    cc="${CC:-cc}"
    cflags="$(pkg-config --cflags libxxh3)"
    libs="$(pkg-config --libs libxxh3)"
    # shellcheck disable=SC2086 # pkg-config output is a list of options
    "${cc}" -std=c23 ${cflags} "${root}/example/example_main.c" \
        ${libs} -o "${work}/pkgconfig-shared"
    LD_LIBRARY_PATH="${libdir}" "${work}/pkgconfig-shared"
    # shellcheck disable=SC2086 # pkg-config output is a list of options
    "${cc}" -std=c23 ${cflags} "${root}/example/example_main.c" \
        -L"${libdir}" -Wl,-Bstatic -lxxh3 -Wl,-Bdynamic \
        -o "${work}/pkgconfig-static"
    "${work}/pkgconfig-static"
    echo "check_package: pkg-config, shared and static libraries: ok"
fi
