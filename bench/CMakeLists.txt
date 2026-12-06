# SPDX-License-Identifier: MPL-2.0
# Copyright (c) 2026 FredericCJF
#
# This Source Code Form is subject to the terms of the Mozilla Public
# License, v. 2.0. If a copy of the MPL was not distributed with this
# file, You can obtain one at https://mozilla.org/MPL/2.0/.

# Throughput benchmarks: xxh3_bench uses the normal selection policy and
# xxh3_bench_<backend> forces one backend (or the scalar kernel when the
# processor lacks it; the CSV rows name the backend that actually ran).
# The run_benchmarks target runs them all with --quick.

add_executable(xxh3_bench bench_main.c)
target_link_libraries(xxh3_bench PRIVATE xxh3_internal)
xxh3_target_warnings(xxh3_bench)

set(xxh3_bench_commands COMMAND xxh3_bench --quick)

foreach(xxh3_backend IN ITEMS SCALAR ${XXH3_BACKENDS})
    string(TOLOWER "${xxh3_backend}" xxh3_lower)
    add_executable(xxh3_bench_${xxh3_lower} bench_main.c)
    target_link_libraries(
        xxh3_bench_${xxh3_lower}
        PRIVATE xxh3_forced_${xxh3_lower}
    )
    xxh3_target_warnings(xxh3_bench_${xxh3_lower})
    # A target name as command gets the cross-compiling emulator, if any.
    list(APPEND xxh3_bench_commands COMMAND xxh3_bench_${xxh3_lower} --quick)
endforeach()

add_custom_target(
    run_benchmarks
    ${xxh3_bench_commands}
    COMMENT "Running the quick benchmarks"
    VERBATIM
    USES_TERMINAL
)
