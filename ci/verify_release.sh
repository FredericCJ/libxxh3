#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Verify a published release as a consumer does, from what GitHub serves.
#
# Usage: ci/verify_release.sh --repository OWNER/NAME --commit SHA TAG DIR
#
# DIR must not exist. The script downloads every asset of the release TAG
# into DIR/assets, then checks, in this order, that:
# 1. the GitHub CLI is 2.102.0 or later: earlier versions matched
#    --signer-workflow too loosely (see ci/gh.lock);
# 2. every asset matches its SHA-256 sum in SHA256SUMS;
# 3. tools/check_dist.py --release finds the assets of the version, with
#    the same version everywhere, and an inventory true to the archives;
# 4. each asset but SHA256SUMS has a build provenance attestation signed
#    by .github/workflows/release.yml of OWNER/NAME, run for the tag TAG on
#    the commit SHA by a GitHub-hosted runner; each archive has an SPDX
#    attestation of the same signer;
# 5. GitHub's own attestation of the release lists every asset with its
#    digest (gh release verify and verify-asset);
# 6. GitHub reports the release as immutable;
# 7. the C and C++ examples of the source archive build and run against
#    the x86_64 package, with ci/check_package.sh of that source archive.
#    Set XXH3_CXX_COMPILERS as for check_package.sh.
# The first failure stops the script, with a nonzero exit status.
set -eu

usage()
{
    echo "usage: verify_release.sh --repository OWNER/NAME --commit SHA" \
        "TAG DIR" >&2
    exit 2
}

repository=""
commit=""
while [ "$#" -gt 2 ]; do
    case "$1" in
        --repository) repository="$2" ;;
        --commit) commit="$2" ;;
        *) usage ;;
    esac
    shift 2
done
[ "$#" -eq 2 ] && [ -n "${repository}" ] && [ -n "${commit}" ] || usage
tag="$1"
dir="$2"
version="${tag#v}"
here="$(cd "$(dirname "$0")/.." && pwd)"
if [ -e "${dir}" ]; then
    echo "verify_release: ${dir} exists" >&2
    exit 2
fi

say()
{
    echo "verify_release: $*"
}

# 1. The version of the GitHub CLI.
minimum="2.102.0"
cli="$(gh --version | sed -n 's/^gh version \([0-9.]*\).*/\1/p')"
lowest="$(printf '%s\n%s\n' "${minimum}" "${cli}" | sort -t. -k1,1n -k2,2n \
    -k3,3n | head -n 1)"
if [ -z "${cli}" ] || [ "${lowest}" != "${minimum}" ]; then
    echo "verify_release: gh ${cli:-of unknown version} is older than" \
        "${minimum}" >&2
    exit 1
fi
say "gh ${cli}"

mkdir -p "${dir}/assets"
gh release download "${tag}" --repo "${repository}" --dir "${dir}/assets"
assets="$(cd "${dir}/assets" && ls)"
say "downloaded $(echo "${assets}" | wc -l) assets of ${tag}"

# 2. and 3. Digests and contents.
(cd "${dir}/assets" && sha256sum --check --strict SHA256SUMS)
python3 "${here}/tools/check_dist.py" --release "${version}" \
    "${dir}"/assets/*

# 4. Who built each asset, from which tag and commit.
for name in ${assets}; do
    [ "${name}" != "SHA256SUMS" ] || continue
    set -- "${dir}/assets/${name}" --repo "${repository}" \
        --signer-workflow "${repository}/.github/workflows/release.yml" \
        --source-ref "refs/tags/${tag}" --source-digest "${commit}" \
        --deny-self-hosted-runners
    gh attestation verify "$@" >/dev/null
    say "${name}: build provenance verified"
    case "${name}" in
        *.tar.gz)
            gh attestation verify "$@" \
                --predicate-type "https://spdx.dev/Document/v2.3" >/dev/null
            say "${name}: SPDX inventory attestation verified"
            ;;
        *) ;;
    esac
done

# 5. and 6. The release as GitHub attests and serves it.
gh release verify "${tag}" --repo "${repository}" >/dev/null
for name in ${assets}; do
    gh release verify-asset "${tag}" "${dir}/assets/${name}" \
        --repo "${repository}" >/dev/null
done
say "GitHub attests the release and its ${tag} assets"
immutable="$(gh api "repos/${repository}/releases/tags/${tag}" \
    --jq .immutable)"
if [ "${immutable}" != "true" ]; then
    echo "verify_release: ${tag} is not immutable" >&2
    exit 1
fi
say "${tag} is immutable"

# 7. A consumer build, from the verified sources and package.
mkdir -p "${dir}/sources" "${dir}/package"
tar -xzf "${dir}/assets/libxxh3-${version}-src.tar.gz" -C "${dir}/sources"
tar -xzf "${dir}/assets/libxxh3-${version}-linux-x86_64.tar.gz" \
    -C "${dir}/package"
sh "${dir}/sources/libxxh3-${version}/ci/check_package.sh" \
    "${dir}/package/libxxh3-${version}-linux-x86_64" "${dir}/check"
say "the examples build and run against the package"
say "${tag} verified"
