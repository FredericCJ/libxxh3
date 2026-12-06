# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Cross compilation for 64-bit Arm Linux with GCC 15 (Ubuntu packages
# gcc-15-aarch64-linux-gnu, g++-15-aarch64-linux-gnu, libc6-dev-arm64-cross
# and qemu-user).
#
# The emulated processor is chosen at test time by the QEMU_CPU
# environment variable, for example:
#   QEMU_CPU=max,sve=off                       NEON only
#   QEMU_CPU=max,sve-default-vector-length=32  SVE2 with 256-bit vectors

set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR aarch64)
set(CMAKE_C_COMPILER aarch64-linux-gnu-gcc-15)
set(CMAKE_CXX_COMPILER aarch64-linux-gnu-g++-15)

# Libraries and headers come from the multiarch cross sysroot only.
set(CMAKE_FIND_ROOT_PATH /usr/aarch64-linux-gnu)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)

# Test programs run under QEMU user-mode emulation with the same sysroot.
set(CMAKE_CROSSCOMPILING_EMULATOR qemu-aarch64 -L /usr/aarch64-linux-gnu)
