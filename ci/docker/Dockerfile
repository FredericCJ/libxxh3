# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# Local development image with the same tools as the CI jobs.
# Build from the repository root:
#   docker build -t libxxh3-ci -f ci/docker/Dockerfile ci
# See doc/local_testing.md for usage.
FROM ubuntu:26.04

COPY install_deps.sh install_sde.sh /tmp/ci/
RUN sh /tmp/ci/install_deps.sh all \
    && sh /tmp/ci/install_sde.sh /opt/sde \
    && rm -rf /tmp/ci /var/lib/apt/lists/*

ENV PATH="/opt/sde:${PATH}"
WORKDIR /src
