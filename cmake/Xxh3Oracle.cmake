# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# The test oracle: xxHash built from pinned sources.
#
# The differential test (test/reference_main.c) and the generator of the
# golden vectors compare libxxh3 with xxHash, which shares no code with it.
# The oracle is built from source rather than taken from the system, so
# that every run, on every host, compares with the same code:
#   - by default, the xxHash release tarball pinned below. Configure
#     downloads it into the build tree, unless XXH3_ORACLE_ARCHIVE names a
#     local copy, and checks its SHA-256 before using it;
#   - with XXH3_ORACLE_SOURCE_DIR, another xxHash source tree, such as a
#     clone of its dev branch for the upstream lane. XXH3_ORACLE_LABEL
#     then names it in the test output.
# The oracle is built in its scalar mode (XXH_VECTOR=0), so that no SIMD
# kernel of libxxh3 is judged by SIMD code. The programs that use it get
# XXH3_ORACLE_IDENTITY, a string that names the oracle, and
# XXH3_ORACLE_VERSION, the XXH_versionNumber() it must report (0 when the
# sources are not pinned).

include_guard(GLOBAL)

# The pinned release: a tag, the commit that it names, and the SHA-256 of
# the tarball that GitHub serves for it.
set(XXH3_ORACLE_RELEASE 0.8.3)
set(XXH3_ORACLE_RELEASE_NUMBER 803)
set(XXH3_ORACLE_COMMIT e626a72bc2321cd320e953a0ccf1584cad60f363)
set(XXH3_ORACLE_SHA256
    aae608dfe8213dfd05d909a57718ef82f30722c392344583d3f39050c7f29a80
)
set(XXH3_ORACLE_URL
    "https://github.com/Cyan4973/xxHash/archive/refs/tags/v${XXH3_ORACLE_RELEASE}.tar.gz"
)

set(XXH3_ORACLE_ARCHIVE
    ""
    CACHE FILEPATH
    "Local copy of the pinned xxHash tarball (checked by its SHA-256)"
)
set(XXH3_ORACLE_SOURCE_DIR
    ""
    CACHE PATH
    "xxHash source tree to use instead of the pinned release"
)
set(XXH3_ORACLE_LABEL
    ""
    CACHE STRING
    "Name of XXH3_ORACLE_SOURCE_DIR in the test output"
)

# Fail unless the file $1 has the pinned SHA-256.
function(xxh3_oracle_check_archive archive)
    file(SHA256 "${archive}" xxh3_actual)
    if(NOT xxh3_actual STREQUAL XXH3_ORACLE_SHA256)
        message(
            FATAL_ERROR
            "${archive}: SHA-256 ${xxh3_actual}, expected ${XXH3_ORACLE_SHA256}"
        )
    endif()
endfunction()

# Return in the variable $2 the source tree of the pinned release, unpacked
# under the directory $1 from XXH3_ORACLE_ARCHIVE or a download.
function(xxh3_oracle_pinned_sources directory result)
    set(xxh3_archive "${XXH3_ORACLE_ARCHIVE}")
    if(NOT xxh3_archive)
        set(xxh3_archive "${directory}/xxHash-${XXH3_ORACLE_RELEASE}.tar.gz")
        if(EXISTS "${xxh3_archive}")
            file(SHA256 "${xxh3_archive}" xxh3_actual)
        endif()
        if(NOT xxh3_actual STREQUAL XXH3_ORACLE_SHA256)
            message(STATUS "Downloading the oracle: ${XXH3_ORACLE_URL}")
            file(
                DOWNLOAD "${XXH3_ORACLE_URL}"
                "${xxh3_archive}.part"
                TLS_VERIFY ON
                STATUS xxh3_status
            )
            list(GET xxh3_status 0 xxh3_code)
            if(NOT xxh3_code EQUAL 0)
                list(GET xxh3_status 1 xxh3_reason)
                message(
                    FATAL_ERROR
                    "cannot download the oracle (${xxh3_reason}): set "
                    "XXH3_ORACLE_ARCHIVE to a copy of ${XXH3_ORACLE_URL}"
                )
            endif()
            xxh3_oracle_check_archive("${xxh3_archive}.part")
            file(RENAME "${xxh3_archive}.part" "${xxh3_archive}")
        endif()
    endif()
    xxh3_oracle_check_archive("${xxh3_archive}")

    # The tree is keyed by the digest, so a stale tree is never reused.
    set(xxh3_tree "${directory}/${XXH3_ORACLE_SHA256}")
    set(xxh3_sources "${xxh3_tree}/xxHash-${XXH3_ORACLE_RELEASE}")
    if(NOT EXISTS "${xxh3_sources}/xxhash.c")
        file(REMOVE_RECURSE "${xxh3_tree}")
        file(ARCHIVE_EXTRACT INPUT "${xxh3_archive}" DESTINATION "${xxh3_tree}")
    endif()
    set(${result} "${xxh3_sources}" PARENT_SCOPE)
endfunction()

# Create the static library xxh3_xxhash, the oracle, and set
# XXH3_ORACLE_IDENTITY in the caller's scope.
function(xxh3_add_oracle)
    if(XXH3_ORACLE_SOURCE_DIR)
        if(NOT XXH3_ORACLE_LABEL)
            message(
                FATAL_ERROR
                "XXH3_ORACLE_LABEL must name XXH3_ORACLE_SOURCE_DIR, such "
                "as 'xxHash dev 1a2b3c4'"
            )
        endif()
        set(xxh3_sources "${XXH3_ORACLE_SOURCE_DIR}")
        set(xxh3_identity "${XXH3_ORACLE_LABEL}, not pinned")
        set(xxh3_version 0)
    else()
        xxh3_oracle_pinned_sources("${CMAKE_BINARY_DIR}/_oracle" xxh3_sources)
        set(xxh3_identity
            "xxHash ${XXH3_ORACLE_RELEASE}, commit ${XXH3_ORACLE_COMMIT}, tarball SHA-256 ${XXH3_ORACLE_SHA256}"
        )
        set(xxh3_version ${XXH3_ORACLE_RELEASE_NUMBER})
    endif()
    foreach(xxh3_file IN ITEMS xxhash.h xxhash.c)
        if(NOT EXISTS "${xxh3_sources}/${xxh3_file}")
            message(FATAL_ERROR "${xxh3_sources}: no ${xxh3_file}")
        endif()
    endforeach()

    # Third-party code: built as it is, without the project's diagnostics.
    add_library(xxh3_xxhash STATIC "${xxh3_sources}/xxhash.c")
    target_include_directories(xxh3_xxhash SYSTEM PUBLIC "${xxh3_sources}")
    target_compile_definitions(
        xxh3_xxhash
        PRIVATE XXH_VECTOR=0
        INTERFACE
            "XXH3_ORACLE_IDENTITY=\"${xxh3_identity}\""
            "XXH3_ORACLE_VERSION=${xxh3_version}U"
    )
    set(XXH3_ORACLE_IDENTITY "${xxh3_identity}" PARENT_SCOPE)
    message(STATUS "Oracle: ${xxh3_identity}")
endfunction()
