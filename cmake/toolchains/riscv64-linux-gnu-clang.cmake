# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Cross compilation for 64-bit RISC-V Linux with Clang 21, using the GNU
# cross binutils, C and C++ libraries and run-time objects (Ubuntu packages
# clang-21, gcc-16-riscv64-linux-gnu, g++-16-riscv64-linux-gnu,
# libc6-dev-riscv64-cross and qemu-user). Clang uses the newest GCC
# installation of the target, which the riscv64 profile makes GCC 16.
#
# The emulated processor is chosen at test time by the QEMU_CPU
# environment variable, for example:
#   QEMU_CPU=max,v=false   no vector extension (scalar kernel)
#   QEMU_CPU=max,vlen=256  V extension with 256-bit vector registers

set(CMAKE_SYSTEM_NAME Linux)
set(CMAKE_SYSTEM_PROCESSOR riscv64)
set(CMAKE_C_COMPILER clang)
set(CMAKE_C_COMPILER_TARGET riscv64-linux-gnu)
set(CMAKE_CXX_COMPILER clang++)
set(CMAKE_CXX_COMPILER_TARGET riscv64-linux-gnu)

# Libraries and headers come from the multiarch cross sysroot only.
set(CMAKE_FIND_ROOT_PATH /usr/riscv64-linux-gnu)
set(CMAKE_FIND_ROOT_PATH_MODE_PROGRAM NEVER)
set(CMAKE_FIND_ROOT_PATH_MODE_LIBRARY ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_INCLUDE ONLY)
set(CMAKE_FIND_ROOT_PATH_MODE_PACKAGE ONLY)

# Test programs run under QEMU user-mode emulation with the same sysroot.
set(CMAKE_CROSSCOMPILING_EMULATOR qemu-riscv64 -L /usr/riscv64-linux-gnu)
