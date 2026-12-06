# Delivery metrics

These measures show how the delivery process behaves: how long work stays
on a branch, how soon a change ready for review gets a verdict from CI,
where CI fails, and which defects escape into a release. They follow the
trunk-based development capability of DORA, which links short-lived
branches and fast feedback with delivery performance.

The measures describe the process, never a person, and they gate nothing.

## How they are produced

`.github/workflows/metrics.yml` runs on the first day of each month, for
the previous calendar month, or by hand for any window. It only reads the
repository. It writes the report into the job summary, and keeps the report
and the data that it comes from as the `delivery-metrics` artifact for 90
days. To measure a window locally, with an authenticated GitHub CLI:

```sh
ci/delivery_metrics.sh --repository FredericCJ/libxxh3 \
    --since 2026-11-01 --until 2026-12-01 /tmp/metrics
```

`ci/delivery_metrics.sh` collects the data with the pinned GitHub CLI, and
`tools/delivery_metrics.py` computes the measures from it, offline.

## Reporting rules

- **Window.** From 00:00 UTC on its first day up to, but not including,
  00:00 UTC on the day after its last day.
- **Context.** Every figure states the number of values that it summarizes,
  the population that they come from and the window.
- **Median** of the values, for one value or more.
- **90th percentile** by the nearest-rank method: the value of rank
  ⌈0.9 n⌉ in increasing order. It is reported for at least 10 values only:
  with fewer, it would just be the maximum.
- **Rankings.** Jobs are ranked by failures only when the window has at
  least 10 failures. Otherwise they are listed by name, because the order
  of a few failures says nothing.
- **Completeness.** GitHub lists at most 1,000 runs for a search by date.
  When it holds back runs, the tool stops rather than report on part of
  them.

## Definitions

Each measure is documented in the format of ISO/IEC 25023:2016, clause 7:
an identifier, a name, a description and a measurement function over
named elements of measure. ISO/IEC 25023 itself measures product quality,
not the delivery process: only its format is borrowed.

### Elements of measure

| Element | Meaning | Source |
| --- | --- | --- |
| T_merge | When a pull request was merged | `merged_at` of the pull request |
| T_ready | When it was last made ready for review, or else opened | Last `ready_for_review` event of its timeline, else `created_at` |
| T_first | When its oldest commit was written | Earliest committer date of its commits |
| Runs of a pull request | The CI runs that tested it | Runs of `ci.yml` for a `pull_request` event, on the same branch of the same repository, created between its opening and its merge |
| T_end | When a run ended | `updated_at` of the run, at the end of its last attempt |
| T_start | When a run started | `run_started_at` of its last attempt |
| Job result | Whether a job passed or failed | `conclusion` of each job of the run's last attempt |
| Bug report | A report of a defect | An issue labelled `bug`, which the bug report form sets |

### Measures

| ID | Name | Description | Measurement function | Population |
| --- | --- | --- | --- | --- |
| BR-1 | Branch age | How long work stays apart from `main` | X = T_merge − T_first | Pull requests merged in the window |
| FB-1 | Ready to first CI result | How soon a change ready for review gets its first verdict | X = T_end − T_ready, for the first run of the pull request to end among those created at T_ready or later. A pull request without such a run gives no value | As BR-1 |
| FB-2 | Ready to passing final gate | How soon the commit that was merged passed CI | X = max(0, T_end − T_ready), for the first successful run of the merged head. It is 0 when that run passed while the pull request was a draft | As BR-1 |
| CI-1 | CI run duration | How long CI takes | X = T_end − T_start, for each run that passed or failed | CI runs created in the window |
| CI-2 | Passed runs | How often CI passes | X = A / B; A = runs that passed, B = runs that passed or failed | As CI-1 |
| CI-3 | Job failures | Where CI fails | For each job, X = A / B; A = runs in which the job failed, B = runs in which it passed or failed. The `CI result` job, which sums up the others, is left out | As CI-1 |
| ES-1 | Fixed defects found in a release | How many defects escaped into a release | X = A / B; A = bug reports that were fixed and whose version is a published release, B = bug reports that were fixed | Bug reports opened in the window |
| ES-2 | Compatibility failures | How many of them broke a program or package that had worked | X = A / B; A = those of ES-1 labelled `compatibility`, B = those of ES-1 | As ES-1 |

The report also lists, by number, the pull requests merged without a
successful run of their final head. The rulesets require one, so the list
should stay empty; an entry means that a pull request bypassed the rules,
or that GitHub no longer lists the run.

A bug report is **fixed** when it was closed as completed, **dismissed**
when it was closed as not planned or labelled `duplicate`, `invalid` or
`wontfix`, and **open** otherwise. Its version is the one given in the
*Version* field of the form. Maintainers add the `compatibility` label when
they confirm that a change broke a program or a package that worked with
an earlier release.

## What is not measured

- **Misunderstandings raised in review.** Every change has one author and no
  second reviewer, so a sample of review comments would be empty. The
  measure becomes meaningful once a second person reviews changes.
- **Rework.** The process amends commits only before they are pushed, so
  the number of commits of a pull request says nothing about rework.

## Limits

- Committers choose commit dates, and amending, rebasing or cherry-picking a
  commit resets its committer date: BR-1 measures from the last time the
  oldest commit was written.
- A re-run moves T_start and T_end to its last attempt.
- GitHub stops scheduled workflows of a public repository after 60 days
  without activity. The workflow can still run by hand.

## Baseline

The ten pull requests of the 1.1.0 iteration before this measure existed
(#1 to #10, merged up to 2026-12-06), measured on 2026-12-06 over the
window 2026-11-01 to 2026-12-06:

| Measure | Values | Median | 90th percentile |
| --- | --- | --- | --- |
| BR-1 Branch age | 10 of 10 pull requests | 29.9 min | 51.9 min |
| FB-1 Ready to first CI result | 10 of 10 pull requests | 3.3 min | 4.8 min |
| FB-2 Ready to passing final gate | 10 of 10 pull requests | 4.6 min | 6.5 min |
| CI-1 CI run duration | 24 of 24 runs | 3.0 min | 4.8 min |

- **Gate.** No pull request was merged without a successful run of its final head.
- **CI.** 22 of the 24 runs passed (CI-2). Both failures were in the Tooling job, which failed in 2 of the 22 runs in which it ran (CI-3); too few failures to rank.
- **Escaped errors.** No bug report was opened (ES-1, ES-2).
