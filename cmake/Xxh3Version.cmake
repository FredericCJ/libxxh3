# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# The version of libxxh3, written here and nowhere else. The project, the
# generated header libxxh3/xxh3_version.h, the shared library, the packages,
# the documentation and the release checks all derive their version fields
# from it. tools/release.py rewrites the next line; tools/version_source.py
# reads it.
set(XXH3_VERSION "1.1.0-rc.1")

# SemVer 2.0.0 without leading zeros. The only pre-release is rc.N, N >= 1.
# MINOR and PATCH stay below 100 and MAJOR below 1000, so that
# XXH3_VERSION_NUMBER (MAJOR * 10000 + MINOR * 100 + PATCH) is unambiguous
# and fits in 32 bits. tools/version_source.py applies the same grammar.
# This file must also work in script mode (cmake -P).
string(
    CONCAT xxh3_version_pattern
    "^(0|[1-9][0-9]?[0-9]?)" # MAJOR
    "\\.(0|[1-9][0-9]?)" # MINOR
    "\\.(0|[1-9][0-9]?)" # PATCH
    "(-rc\\.[1-9][0-9]*)?$" # pre-release
)
if(NOT XXH3_VERSION MATCHES "${xxh3_version_pattern}")
    message(
        FATAL_ERROR
        "libxxh3: invalid version '${XXH3_VERSION}' in Xxh3Version.cmake: "
        "expected MAJOR.MINOR.PATCH or MAJOR.MINOR.PATCH-rc.N"
    )
endif()
set(XXH3_VERSION_MAJOR "${CMAKE_MATCH_1}")
set(XXH3_VERSION_MINOR "${CMAKE_MATCH_2}")
set(XXH3_VERSION_PATCH "${CMAKE_MATCH_3}")
set(XXH3_VERSION_CORE
    "${XXH3_VERSION_MAJOR}.${XXH3_VERSION_MINOR}.${XXH3_VERSION_PATCH}"
)
