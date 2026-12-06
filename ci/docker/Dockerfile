# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Local development image with the same tools as the CI jobs: the same
# base image, pinned by digest as in .github/workflows/*.yml, and the same
# Ubuntu archive snapshot (ci/apt-snapshot.txt). ci/run_local.sh builds it
# as libxxh3-ci:HASH, HASH being derived from the files it is built from.
# See doc/local_testing.md for usage.
FROM ubuntu:26.04@sha256:a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd

COPY install_deps.sh install_sde.sh apt-snapshot.txt /tmp/ci/
RUN sh /tmp/ci/install_deps.sh --snapshot all \
    && sh /tmp/ci/install_sde.sh /opt/sde \
    && rm -rf /tmp/ci /var/lib/apt/lists/*

ENV PATH="/opt/sde:${PATH}"
WORKDIR /src
