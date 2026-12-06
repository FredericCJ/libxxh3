#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Check that the GitHub CLI on the PATH can verify attestations exactly.
#
# Usage: ci/check_gh.sh
#
# gh before 2.102.0 matched --signer-workflow too loosely (see ci/gh.lock).
# The script prints the version of gh, and exits with status 1 when it is
# older or unknown.
set -eu

minimum="2.102.0"
cli="$(gh --version | sed -n 's/^gh version \([0-9.]*\).*/\1/p')"
lowest="$(printf '%s\n%s\n' "${minimum}" "${cli}" | sort -t. -k1,1n -k2,2n \
    -k3,3n | head -n 1)"
if [ -z "${cli}" ] || [ "${lowest}" != "${minimum}" ]; then
    echo "check_gh: gh ${cli:-of unknown version} is older than ${minimum}" >&2
    exit 1
fi
echo "check_gh: gh ${cli}"
