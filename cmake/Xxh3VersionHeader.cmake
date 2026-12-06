# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Write the public header libxxh3/xxh3_version.h from its template and the
# version source:
#   cmake -DXXH3_VERSION_HEADER=<output> -P cmake/Xxh3VersionHeader.cmake
#
# The configuration includes this script, because the kernel probes compile
# the public headers before any build. The build runs it again, through a
# custom command, when the header is missing or older than one of its
# inputs. configure_file() rewrites the header only when its content
# changes, so a regeneration that changes nothing recompiles nothing.

if(NOT XXH3_VERSION_HEADER)
    message(FATAL_ERROR "libxxh3: set XXH3_VERSION_HEADER to the output path")
endif()

include("${CMAKE_CURRENT_LIST_DIR}/Xxh3Version.cmake")
configure_file(
    "${CMAKE_CURRENT_LIST_DIR}/../inc/libxxh3/xxh3_version.h.in"
    "${XXH3_VERSION_HEADER}"
    @ONLY
    NEWLINE_STYLE UNIX
)
