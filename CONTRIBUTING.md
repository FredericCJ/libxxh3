# Contributing to libxxh3

Thank you for your interest. This page explains how to propose a change.

## Before you start

- For a bug, open an issue with the bug report form. For a security problem,
  follow the [security policy](SECURITY.md) instead of opening an issue.
- For a new feature or an interface change, open an issue first. That lets us
  agree on the design before you write code.

## Set up

```sh
git clone git@github.com:FredericCJ/libxxh3.git
cd libxxh3
git config core.hooksPath .githooks        # commit-msg and pre-commit checks
```

The tools are GCC 15 or Clang 21, CMake 3.30+ (3.25+ without the
presets), Ninja, Python 3, clang-format 21 and, for the analysis jobs,
clang-tidy 21 and cppcheck. The development
container provides all of them, together with the emulators; see
[local testing](doc/local_testing.md).

## Make the change

1. Create a branch from `main` named `<type>/<topic>`, such as
   `fix/stream-copy`.
2. Follow the [coding standard](doc/coding_standard.md). In short:
   - ISO C23;
   - the layout of `.clang-format`;
   - the BARR-C:2018 naming rules;
   - a Doxygen comment on everything;
   - status codes instead of assertions;
   - no new extension outside the kernels.
3. Add or update tests. A fix comes with a test that fails without it.
4. Add a line to `[Unreleased]` in `CHANGELOG.md` for any change visible to
   users.
5. Run the checks locally:

   ```sh
   ci/run_local.sh style tooling lint gcc-release asan-clang
   ```

   Run the emulated jobs too when you change a kernel or the CPU query, for
   example `ci/run_local.sh aarch64-gcc riscv64-clang x86-avx512-skx`.

A change to the configuration of a check (compiler warnings, `.clang-tidy`,
`.clang-format`, the cppcheck suppressions, `doc/Doxyfile.in` or a checker in
`tools/`) must keep the gate tests of `test/gates/` passing. The `lint` and
`docs` jobs run them; locally, `ctest --preset lint-gates` and
`ctest --preset docs-gates` do. Change a fixture's `.expect` file only when the
check is meant to report something different.

If a change cannot follow a guideline, do not suppress the warning silently.
Propose a deviation in `doc/compliance/deviations.md`, stating the reason,
the risks and the mitigation. Name its identifier wherever the suppression
appears.

## Commit

Commits follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
and must be signed. [Branching and releases](doc/branching_and_release.md)
lists the types and scopes. To sign with an SSH key:

```sh
git config gpg.format ssh
git config user.signingkey ~/.ssh/<your signing key>.pub
git config commit.gpgsign true
```

Each commit should be one logical change that builds and passes the tests.
Write the summary in the imperative mood: "fix(stream): reject a NULL digest
pointer".

## Open a pull request

- Fill in the pull-request template, including the compliance checklist.
- CI must pass. The single required check is `CI result`.
- The maintainer reviews the change against the coding standard and the
  compliance records.
- Pull requests are merged by fast-forward, to keep the history linear and
  the signatures intact. The maintainer may ask you to rebase on `main`.

Commit signatures are verified against `.github/allowed_signers`, and the keys
of `.github/revoked_signers` are refused. A maintainer adds a new
contributor's public signing key when merging their first pull request;
[signing keys](doc/signing_keys.md) explains how keys are added, rotated and
revoked.

## License

By contributing, you agree that your contribution is licensed under the
[Mozilla Public License 2.0](LICENSE), like the rest of the project. New files
start with the SPDX header that the templates in `doc/templates/` show.
