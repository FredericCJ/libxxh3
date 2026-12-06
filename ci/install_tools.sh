#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Install the pinned tools of a lock file into PREFIX/bin: by default the
# linters of ci/tools.lock. Each download is checked against its SHA-256
# before it is unpacked, and each installed tool must report its pinned
# version. A tool that is already installed at its pinned digest is kept,
# so the script can run before every job.
#
# Usage: ci/install_tools.sh [--lock FILE] PREFIX
#
# Each line of the lock file is NAME VERSION ARCH KIND SHA256 URL. KIND
# is bin (the download is the program), tar.gz or tar.xz (the archive
# holds the program NAME somewhere), or tree (the archive is a whole
# distribution, unpacked into PREFIX/NAME-VERSION, whose bin/ programs are
# linked from PREFIX/bin).
set -eu

usage()
{
    echo "usage: install_tools.sh [--lock FILE] PREFIX" >&2
    exit 2
}

here="$(cd "$(dirname "$0")" && pwd)"
lock="${here}/tools.lock"
if [ "${1:-}" = "--lock" ]; then
    [ "$#" -ge 2 ] || usage
    lock="$2"
    shift 2
fi
[ "$#" -eq 1 ] || usage

mkdir -p "$1/bin"
prefix="$(cd "$1" && pwd)"

case "$(uname -m)" in
    x86_64 | amd64)
        arch="x86_64"
        ;;
    aarch64 | arm64)
        arch="aarch64"
        ;;
    *)
        echo "install_tools.sh: no pinned tools for $(uname -m)" >&2
        exit 1
        ;;
esac

work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

# Install the executable NAME found in the unpacked archive DIR.
install_from_archive()
{
    found="$(find "$2" -type f -name "$1")"
    if [ "$(printf '%s\n' "${found}" | grep -c .)" -ne 1 ]; then
        echo "install_tools.sh: expected one '$1' in its archive" >&2
        exit 1
    fi
    install -m 0755 "${found}" "${prefix}/bin/$1"
}

# Download, verify and install one tool of the lock file.
install_tool()
{
    name="$1"
    version="$2"
    kind="$3"
    digest="$4"
    url="$5"
    stamp="${prefix}/.${name}-${version}-${digest}"
    if [ -e "${stamp}" ] && [ -x "${prefix}/bin/${name}" ]; then
        return 0
    fi
    file="${work}/${name}.download"
    curl --fail --silent --show-error --location --proto '=https' \
        --tlsv1.2 --retry 3 --output "${file}" "${url}"
    echo "${digest}  ${file}" | sha256sum --check --quiet -
    case "${kind}" in
        bin)
            install -m 0755 "${file}" "${prefix}/bin/${name}"
            ;;
        tar.gz | tar.xz)
            mkdir "${work}/${name}"
            tar -xf "${file}" -C "${work}/${name}"
            install_from_archive "${name}" "${work}/${name}"
            ;;
        tree)
            rm -rf "${prefix:?}/${name}-"*
            mkdir "${prefix}/${name}-${version}"
            tar -xf "${file}" -C "${prefix}/${name}-${version}" \
                --strip-components=1
            for program in "${prefix}/${name}-${version}"/bin/*; do
                ln -sf "../${name}-${version}/bin/${program##*/}" \
                    "${prefix}/bin/${program##*/}"
            done
            ;;
        *)
            echo "install_tools.sh: unknown kind '${kind}'" >&2
            exit 1
            ;;
    esac
    if ! "${prefix}/bin/${name}" --version </dev/null 2>&1 \
        | grep -qF "${version}"; then
        echo "install_tools.sh: ${name} does not report ${version}" >&2
        exit 1
    fi
    rm -f "${prefix}/.${name}-"*
    touch "${stamp}"
    echo "install_tools.sh: ${name} ${version}"
}

grep -v -e '^#' -e '^$' "${lock}" >"${work}/lock"
while read -r name version tool_arch kind digest url; do
    if [ "${tool_arch}" = "${arch}" ]; then
        install_tool "${name}" "${version}" "${kind}" "${digest}" "${url}"
    fi
done <"${work}/lock"
