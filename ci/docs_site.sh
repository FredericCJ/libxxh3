#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Assemble the documentation site from the builds that CI and the releases
# published.
#
# Usage: ci/docs_site.sh --repository OWNER/NAME DIR
#
# DIR must not exist. The site goes to DIR/site (see tools/docs_site.py),
# from:
# - the docs-html artifact of the successful CI run of a push of the
#   current tip of main; the artifact must say that it was built from that
#   commit. When CI has not passed on the tip yet, the script stops without
#   a site, with status 0: the end of that run publishes the site;
# - the documentation archive of each published release, which must match
#   its line of the release's SHA256SUMS, carry a build provenance
#   attestation of .github/workflows/release.yml of OWNER/NAME, run for
#   its tag by a GitHub-hosted runner, and pass tools/check_dist.py.
# The downloads are only read and copied, never run. Any failed check
# stops the script, with a nonzero exit status.
set -eu

usage()
{
    echo "usage: docs_site.sh --repository OWNER/NAME DIR" >&2
    exit 2
}

[ "$#" -eq 3 ] && [ "$1" = "--repository" ] && [ -n "$2" ] || usage
repository="$2"
dir="$3"
here="$(cd "$(dirname "$0")/.." && pwd)"
if [ -e "${dir}" ]; then
    echo "docs_site: ${dir} exists" >&2
    exit 2
fi

say()
{
    echo "docs_site: $*"
}

sh "${here}/ci/check_gh.sh"
mkdir -p "${dir}"

# The documentation of main, as CI built and tested it.
tip="$(gh api "repos/${repository}/commits/main" --jq .sha)"
run="$(gh run list --repo "${repository}" --workflow ci.yml --branch main \
    --event push --status success --commit "${tip}" --limit 1 \
    --json databaseId --jq '.[0].databaseId // empty')"
if [ -z "${run}" ]; then
    say "CI has not passed on ${tip}, the tip of main, yet: no site"
    exit 0
fi
gh run download "${run}" --repo "${repository}" --name docs-html \
    --dir "${dir}/dev"
say "main at ${tip}: documentation of CI run ${run}"

# The documentation of each release, verified.
gh api --paginate --slurp "repos/${repository}/releases?per_page=100" \
    >"${dir}/releases.json"
tags="$(python3 "${here}/tools/docs_site.py" tags <"${dir}/releases.json")"
set --
for tag in ${tags}; do
    version="${tag#v}"
    name="libxxh3-${version}-docs-html.tar.gz"
    assets="${dir}/releases/${tag}"
    mkdir -p "${assets}"
    gh release download "${tag}" --repo "${repository}" --dir "${assets}" \
        --pattern "${name}" --pattern SHA256SUMS
    (cd "${assets}" && awk -v name="${name}" '$2 == name' SHA256SUMS \
        | sha256sum --check --strict)
    gh attestation verify "${assets}/${name}" --repo "${repository}" \
        --signer-workflow "${repository}/.github/workflows/release.yml" \
        --source-ref "refs/tags/${tag}" --deny-self-hosted-runners \
        >/dev/null
    python3 "${here}/tools/check_dist.py" "${version}" "${assets}/${name}"
    say "${tag}: documentation verified"
    set -- "$@" --release "${assets}/${name}"
done

python3 "${here}/tools/docs_site.py" assemble --commit "${tip}" \
    --dev "${dir}/dev" "$@" "${dir}/site"
