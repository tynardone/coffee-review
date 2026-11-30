# 0011. Dagster runs the pipeline as a thin layer over the stages

Date: 2026-11-29 · Status: accepted (on the `m7-dagster` branch)

## Context

M7 brings in Dagster for three reasons:

- to see the pipeline and its history: which layers depend on which, and
  when each was last rebuilt, with what result;
- to learn the tool on a real pipeline;
- to leave room for scheduling later, for example from GitHub Actions.

Speed isn't one of them: the whole pipeline runs in seconds.

The stages already have the right shape. Each reads one data layer and writes
the next, takes its stores as arguments, and checks its tables before writing.

## Decision

- **Each stage is one asset**: `raw_reviews`, `parsed_reviews`,
  `clean_reviews`, `fx_rates`, `cpi` and `enriched_reviews`.
  - Each asset calls the function its CLI command calls.
  - Each records what the stage returned (counts, the summary line, the
    Markdown report) as metadata.
  - The stages keep reading and writing their own files. Dagster orders the
    runs and keeps their history, with no IO managers and no DataFrames
    passed between assets.
- **Each table's contract is a blocking asset check.** A failure stops the
  assets downstream of it in the same run. A WARN check on `clean_reviews`
  flags new values to review.
- **No retries, schedules, sensors or automation.** A stopped scrape or fx
  run fails the Dagster run with its reason and keeps what it saved.
  Retrying after pushback is exactly what the scraper must never do.
- **Dagster 1.13's documented layout:** `orchestration/definitions.py` loads
  `orchestration/defs/`, run with the `dg` CLI. The package sits at the top
  of the dependency rule, beside `cli`.
- **The CLI stays.** `coffee-review <stage>` and `dg` run the same code.

## Why

- **The goals are visibility and learning, which a thin layer gives.** You get
  the asset graph, run history, metadata and checks, without rewriting
  storage or splitting the pipeline.
- **The raw layer doesn't suit IO managers.** It's incremental: it adds and
  refreshes pages in a SQLite manifest, rather than writing one value per
  run.
- **Keeping the CLI** means main's tests and commands are untouched, so the
  branch can be tried and dropped without risk.

## Alternatives considered

- **Dagster-native assets with IO managers.** These would replace `storage/`.
  It means more of Dagster's model, but a rewrite of storage and pipeline,
  and the raw layer fits it badly.
- **Assets that run the CLI as a subprocess.** Least code, but Dagster would
  see only exit codes.

## Consequences

- **Two ways to run one stage.** Under Dagster, each run's log is in the UI
  rather than `data/logs/`.
- **Python annotation quirks.** Dagster reads asset parameter types when it
  loads the code, so:
  - imports used in those annotations are real imports, not
    `TYPE_CHECKING`-only (ruff's `runtime-evaluated-decorators`);
  - `reviews.py` doesn't use `from __future__ import annotations`, because a
    `dg.Config` can't be read from postponed annotations;
  - `MaterializeResult` is written bare, with mypy's `type-arg` check
    switched off for the package.
- **Scheduling later** needs a way to keep `data/` between runs, since it
  isn't in git. That's the main open problem for a GitHub Actions run.
