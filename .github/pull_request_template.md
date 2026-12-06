<!--
Title: a Conventional Commits header, such as
fix(stream): reject a NULL digest pointer
-->

## What and why

<!-- What the change does and why it is needed. Link the issue: Closes #123. -->

## How it was tested

<!-- Jobs run locally (ci/run_local.sh ...), new or changed tests. -->

## Checklist

- [ ] Commits follow Conventional Commits and are signed.
- [ ] `CHANGELOG.md` has an `[Unreleased]` entry for any change that users can see.
- [ ] New or changed code has tests, and Doxygen comments for every entity.
- [ ] `ci/run_local.sh style tooling lint` passes, as do the test jobs that
      the change affects.
- [ ] No new analyzer suppression, or each new one names a deviation in
      `doc/compliance/deviations.md` or an analysis-scope reason.
- [ ] Compliance records updated if the change affects a guideline
      (`doc/compliance/`).
- [ ] Interface changes respect Semantic Versioning: API, ABI, `src/libxxh3.map`.
