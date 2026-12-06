# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Cross compilation for 32-bit x86 Linux with GCC 15 (Ubuntu packages
# gcc-15-i686-linux-gnu, g++-15-i686-linux-gnu, libc6-dev-i386-cross and
# qemu-user). Only the
# scalar kernel exists for this target: it proves the 32-bit code paths,
# and with XXH3_FORCE_LIMB_MULTIPLICATION the 32-bit limb products.

set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR i686)
set(CMAKE_C_COMPILER i686-linux-gnu-gcc-15)
set(CMAKE_CXX_COMPILER i686-linux-gnu-g++-15)

# Libraries and headers come from the multiarch cross sysroot only.
set(CMAKE_FIND_ROOT_PATH /usr/i686-linux-gnu)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)

# Test programs run under QEMU user-mode emulation with the same sysroot.
set(CMAKE_CROSSCOMPILING_EMULATOR qemu-i386 -L /usr/i686-linux-gnu)
