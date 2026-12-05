#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Download and unpack the Intel(R) Software Development Emulator (SDE),
# which emulates AVX-512 capable CPUs on hosts that lack them.
#
# Usage: ci/install_sde.sh <install-directory>
#
# The kit is fetched from the mirror used by the setup-sde GitHub Action
# because Intel's download page requires interactive licence acceptance.
# Its integrity is checked against the SHA-256 value that Intel publishes
# on the official download page for this exact file. SDE is used under
# Intel's licence at CI time and is never redistributed by libxxh3.
set -eu

SDE_VERSION="10.13.1"
SDE_DATE="2026-07-28"
SDE_SHA256="94e97d623fec54385686e1e7ba65ebc9941748c05ee451423948334892bf2b50"
SDE_FILE="sde-external-${SDE_VERSION}-${SDE_DATE}-lin.tar.xz"
SDE_URL="https://github.com/petarpetrovt/setup-sde/releases/download/binaries/${SDE_FILE}"

if [ "$#" -ne 1 ]; then
    echo "usage: install_sde.sh <install-directory>" >&2
    exit 2
fi

case "$(uname -m)" in
    x86_64 | amd64)
        ;;
    *)
        echo "install_sde.sh: SDE only runs on x86-64 hosts; skipping."
        exit 0
        ;;
esac

destination="$1"
work="$(mktemp -d)"
trap 'rm -rf "${work}"' EXIT

curl --fail --silent --show-error --location --retry 3 \
    --output "${work}/${SDE_FILE}" "${SDE_URL}"
echo "${SDE_SHA256}  ${work}/${SDE_FILE}" | sha256sum --check --strict -

mkdir -p "${destination}"
tar -xJf "${work}/${SDE_FILE}" -C "${destination}" --strip-components=1
"${destination}/sde64" -version | head -n 2
