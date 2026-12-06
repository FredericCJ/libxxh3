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
# - The C example and the C++ example (a project that enables C++ only)
#   build against the CMake package with the default, the static and the
#   shared library, and pass.
# - Natively, both examples also build with pkg-config against the shared
#   and the static library, and pass.
# Natively, the C++ example is built with each compiler that
# XXH3_CXX_COMPILERS lists (default: c++), so that a consumer compiler
# other than the one that built the library is tested.
# Set XXH3_TOOLCHAIN_FILE to a CMake toolchain file to check a package of
# another architecture; the examples then use its compilers and run under
# its emulator.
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

# Build one example project against the CMake package with each library,
# and run it: $1 is the project, $2 a name for the build trees, and $3, if
# given, the C++ compiler.
check_cmake_example()
{
    project="$1"
    name="$2"
    cxx="${3:-}"
    for link in default static shared; do
        build="${work}/${name}-${link}"
        set -- -S "${project}" -B "${build}" -G Ninja \
            -DCMAKE_BUILD_TYPE=Release \
            -Dlibxxh3_DIR="$(dirname "${config}")" \
            -DXXH3_EXAMPLE_LINK="${link}"
        if [ -n "${cxx}" ]; then
            set -- "$@" -DCMAKE_CXX_COMPILER="${cxx}"
        fi
        if [ -n "${toolchain}" ]; then
            set -- "$@" -DCMAKE_TOOLCHAIN_FILE="${toolchain}"
        fi
        cmake "$@" >"${build}.log" 2>&1 || fail_with_log "${build}.log"
        cmake --build "${build}" >>"${build}.log" 2>&1 \
            || fail_with_log "${build}.log"
        ctest --test-dir "${build}" --output-on-failure
        echo "check_package: ${name}, CMake package, ${link} library: ok"
    done
}

# Build one example with pkg-config against the shared and the static
# library, and run both: $1 is the compiler, $2 the language standard,
# $3 the source and $4 a name for the programs.
check_pkgconfig_example()
{
    compiler="$1"
    standard="$2"
    source="$3"
    program="${work}/pkgconfig-$4"
    # shellcheck disable=SC2086 # pkg-config output is a list of options
    "${compiler}" -std="${standard}" ${cflags} "${source}" ${libs} \
        -o "${program}-shared"
    LD_LIBRARY_PATH="${libdir}" "${program}-shared"
    # shellcheck disable=SC2086 # pkg-config output is a list of options
    "${compiler}" -std="${standard}" ${cflags} "${source}" \
        -L"${libdir}" -Wl,-Bstatic -lxxh3 -Wl,-Bdynamic \
        -o "${program}-static"
    "${program}-static"
    echo "check_package: $4, pkg-config, shared and static libraries: ok"
}

check_cmake_example "${root}/example" c
if [ -n "${toolchain}" ]; then
    check_cmake_example "${root}/example/cxx" cxx
else
    for cxx in ${XXH3_CXX_COMPILERS:-c++}; do
        check_cmake_example "${root}/example/cxx" "cxx-${cxx}" "${cxx}"
    done
fi

if [ -z "${toolchain}" ]; then
    export PKG_CONFIG_PATH="${libdir}/pkgconfig"
    cflags="$(pkg-config --cflags libxxh3)"
    libs="$(pkg-config --libs libxxh3)"
    check_pkgconfig_example "${CC:-cc}" c23 "${root}/example/example_main.c" c
    for cxx in ${XXH3_CXX_COMPILERS:-c++}; do
        check_pkgconfig_example "${cxx}" c++17 \
            "${root}/example/cxx/example_main.cpp" "cxx-${cxx}"
    done
fi
