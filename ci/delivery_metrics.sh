#!/bin/sh
# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Measure one window of delivery: feedback time, CI friction and escaped
# errors (see doc/metrics.md).
#
# Usage: ci/delivery_metrics.sh --repository OWNER/NAME
#            [--since YYYY-MM-DD --until YYYY-MM-DD] DIR
#
# The window runs from 00:00 UTC on --since up to 00:00 UTC on --until; by
# default, it is the previous calendar month. DIR must not exist. The
# script only reads from GitHub, with the GitHub CLI, and writes to DIR:
# - pulls.json, the closed pull requests, and for each one merged in the
#   window, pulls/N/commits.json and pulls/N/timeline.json;
# - runs.json, the runs of .github/workflows/ci.yml since the day the
#   oldest of those pull requests was opened, and jobs/ID.json, the jobs of
#   each run of the window that passed or failed;
# - issues.json, the bug reports updated since the window began, and
#   releases.json;
# - report.md and report.json, which tools/delivery_metrics.py computes
#   from them.
set -eu

usage()
{
    echo "usage: delivery_metrics.sh --repository OWNER/NAME" \
        "[--since YYYY-MM-DD --until YYYY-MM-DD] DIR" >&2
    exit 2
}

repository=""
first=""
end=""
while [ "$#" -gt 1 ]; do
    [ "$#" -gt 2 ] || usage
    case "$1" in
        --repository) repository="$2" ;;
        --since) first="$2" ;;
        --until) end="$2" ;;
        *) usage ;;
    esac
    shift 2
done
[ "$#" -eq 1 ] && [ -n "${repository}" ] || usage
dir="$1"
here="$(cd "$(dirname "$0")/.." && pwd)"
tool="${here}/tools/delivery_metrics.py"
if [ -e "${dir}" ]; then
    echo "delivery_metrics: ${dir} exists" >&2
    exit 2
fi

# Check the dates, or take the previous month.
if [ -n "${first}${end}" ]; then
    window="$(python3 "${tool}" window --since "${first}" --until "${end}")"
else
    window="$(python3 "${tool}" window)"
fi
since="${window% *}"
until_day="${window#* }"
echo "delivery_metrics: ${repository}, from ${since} up to ${until_day}"

sh "${here}/ci/check_gh.sh"
mkdir -p "${dir}/pulls" "${dir}/jobs"

fetch()
{
    gh api --paginate --slurp "$1" >"$2"
}

fetch "repos/${repository}/pulls?state=closed&per_page=100" \
    "${dir}/pulls.json"
merged="$(python3 "${tool}" pulls --since "${since}" --until "${until_day}" \
    <"${dir}/pulls.json")"
for number in ${merged}; do
    mkdir "${dir}/pulls/${number}"
    fetch "repos/${repository}/pulls/${number}/commits?per_page=100" \
        "${dir}/pulls/${number}/commits.json"
    fetch "repos/${repository}/issues/${number}/timeline?per_page=100" \
        "${dir}/pulls/${number}/timeline.json"
done

day="$(python3 "${tool}" first-day --since "${since}" \
    --until "${until_day}" <"${dir}/pulls.json")"
fetch "repos/${repository}/actions/workflows/ci.yml/runs?created=${day}..${until_day}&per_page=100" \
    "${dir}/runs.json"
runs="$(python3 "${tool}" runs --since "${since}" --until "${until_day}" \
    <"${dir}/runs.json")"
for id in ${runs}; do
    fetch "repos/${repository}/actions/runs/${id}/jobs?filter=latest&per_page=100" \
        "${dir}/jobs/${id}.json"
done

fetch "repos/${repository}/issues?state=all&labels=bug&since=${since}T00:00:00Z&per_page=100" \
    "${dir}/issues.json"
fetch "repos/${repository}/releases?per_page=100" "${dir}/releases.json"

python3 "${tool}" report --since "${since}" --until "${until_day}" \
    --repository "${repository}" "${dir}"
