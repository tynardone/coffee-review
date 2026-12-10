# 0011. Not adopting Dagster

Date: 2026-12-10 · Status: accepted (amends [ADR 0004](0004-tooling.md))

## Context

ADR 0004 listed Dagster for orchestration "after the plain pipeline works",
and ADR 0003 planned it as a later stage, once there was a plain pipeline for
it to replace. After M6 that pipeline existed: six stages (scrape, parse,
clean, fx, cpi, enrich), each a CLI command with its own report and table
contract.

M7 built the Dagster layer in full on the `m7-dagster` branch (pushed to
GitHub, not merged), to learn the tool and judge whether it earns its place:

- the six stages as assets in two groups, each a thin call to its existing
  stage function, recording the stage's numbers and Markdown report;
- blocking contract checks that stop the assets downstream of a broken table,
  and a warning check for values the clean stage hasn't seen before;
- a `refresh_everything` job, scrape options in the UI, and run history under
  `data/dagster/`.

It worked: a real run of parse, clean and enrich passed every check, and CI
was green. It added about 900 lines of code and tests and 58 packages to the
lock file.

## Decision

Dagster is not adopted. The CLI stays the way the pipeline is run, and the
`m7-dagster` branch stays on GitHub as a working reference, unmerged.

## Why

- **The pipeline is too small to need it.** One person runs six stages in a
  fixed order on one machine. Dagster earns its keep with many pipelines,
  schedules, several people, or work spread across machines; none of those
  apply.
- **The CLI already has what mattered.** Each stage writes a report, checks
  its tables against a contract, and stops before writing if one breaks. What
  Dagster added on top (a lineage graph, run history, checks shown in a UI)
  was pleasant but not needed.
- **The cost is real.** 58 packages, a second way to run every stage, its own
  configuration and home folder, and its own quirks (dev processes that
  ignored shutdown signals, `.env` handling that needed working around).

## Alternatives considered

- **Merge the thin layer anyway.** It would show the tool in the portfolio,
  but the branch already does that, and keeping two ways to run every stage
  in step costs effort on every change.
- **A lighter orchestrator (Prefect, a Makefile).** Not needed either; the
  missing piece is only one command that runs the stages in order, which the
  CLI can provide.
- **Revisit later.** If the project gains schedules, more sources or more
  pipelines, the branch is a starting point. That would be a new ADR.
