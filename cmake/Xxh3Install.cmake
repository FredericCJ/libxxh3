# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Installation, CMake package, pkg-config file and binary package.
#
# Installed layout, relative to the prefix:
#   include/libxxh3/            public headers
#   <libdir>/libxxh3.a          static library
#   <libdir>/libxxh3.so*        shared library (SONAME libxxh3.so.<major>)
#   <libdir>/cmake/libxxh3/     find_package(libxxh3) files
#   <libdir>/pkgconfig/         libxxh3.pc
#   share/doc/libxxh3/          license, read-me and change log
#
# Every path is relative, so the binary package can be unpacked anywhere.

include_guard(GLOBAL)
include(CMakePackageConfigHelpers)

set(xxh3_install_targets "")
foreach(xxh3_target IN ITEMS xxh3_static xxh3_shared)
    if(TARGET ${xxh3_target})
        list(APPEND xxh3_install_targets ${xxh3_target})
    endif()
endforeach()

install(
    TARGETS ${xxh3_install_targets}
    EXPORT libxxh3Targets
    ARCHIVE DESTINATION "${CMAKE_INSTALL_LIBDIR}"
    LIBRARY DESTINATION "${CMAKE_INSTALL_LIBDIR}"
    RUNTIME DESTINATION "${CMAKE_INSTALL_BINDIR}"
    INCLUDES DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}"
)
install(
    DIRECTORY "${libxxh3_SOURCE_DIR}/inc/libxxh3"
    DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}"
    FILES_MATCHING
    PATTERN "*.h"
)
install(
    FILES "${XXH3_VERSION_HEADER}"
    DESTINATION "${CMAKE_INSTALL_INCLUDEDIR}/libxxh3"
)

set(xxh3_cmake_dir "${CMAKE_INSTALL_LIBDIR}/cmake/libxxh3")
install(
    EXPORT libxxh3Targets
    NAMESPACE libxxh3::
    DESTINATION "${xxh3_cmake_dir}"
)
configure_package_config_file(
    "${libxxh3_SOURCE_DIR}/cmake/libxxh3Config.cmake.in"
    "${CMAKE_CURRENT_BINARY_DIR}/libxxh3Config.cmake"
    INSTALL_DESTINATION "${xxh3_cmake_dir}"
)
write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/libxxh3ConfigVersion.cmake"
    VERSION "${PROJECT_VERSION}"
    COMPATIBILITY SameMajorVersion
)
install(
    FILES
        "${CMAKE_CURRENT_BINARY_DIR}/libxxh3Config.cmake"
        "${CMAKE_CURRENT_BINARY_DIR}/libxxh3ConfigVersion.cmake"
    DESTINATION "${xxh3_cmake_dir}"
)

# The pkg-config file locates the prefix from its own directory.
set(xxh3_pc_dir "${CMAKE_INSTALL_LIBDIR}/pkgconfig")
file(RELATIVE_PATH XXH3_PC_PREFIX_FROM_PCFILEDIR "/root/${xxh3_pc_dir}" "/root")
configure_file(
    "${libxxh3_SOURCE_DIR}/cmake/libxxh3.pc.in"
    "${CMAKE_CURRENT_BINARY_DIR}/libxxh3.pc"
    @ONLY
)
install(
    FILES "${CMAKE_CURRENT_BINARY_DIR}/libxxh3.pc"
    DESTINATION "${xxh3_pc_dir}"
)

install(
    FILES
        "${libxxh3_SOURCE_DIR}/LICENSE"
        "${libxxh3_SOURCE_DIR}/README.md"
        "${libxxh3_SOURCE_DIR}/CHANGELOG.md"
    DESTINATION "${CMAKE_INSTALL_DOCDIR}"
)

# Binary package: libxxh3-<version>-<system>-<processor>.tar.gz, whose root
# directory has the same name. <version> is the full version, such as
# 1.1.0-rc.1, as in the release tag; the CMake package version file and
# pkg-config keep the numeric MAJOR.MINOR.PATCH, which they can compare.
string(TOLOWER "${CMAKE_SYSTEM_NAME}" xxh3_system)
string(TOLOWER "${CMAKE_SYSTEM_PROCESSOR}" xxh3_processor)
set(CPACK_GENERATOR TGZ)
set(CPACK_PACKAGE_NAME libxxh3)
set(CPACK_PACKAGE_VENDOR FredericCJF)
set(CPACK_PACKAGE_VERSION "${XXH3_VERSION}")
set(CPACK_PACKAGE_DESCRIPTION_SUMMARY "${PROJECT_DESCRIPTION}")
set(CPACK_PACKAGE_HOMEPAGE_URL "${PROJECT_HOMEPAGE_URL}")
set(CPACK_RESOURCE_FILE_LICENSE "${libxxh3_SOURCE_DIR}/LICENSE")
set(CPACK_PACKAGE_FILE_NAME
    "libxxh3-${XXH3_VERSION}-${xxh3_system}-${xxh3_processor}"
)
set(CPACK_ARCHIVE_THREADS 0)
set(CPACK_SOURCE_GENERATOR "")
include(CPack)
