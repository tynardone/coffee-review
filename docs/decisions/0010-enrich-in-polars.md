# 0010. Enrich is Polars; dbt waits for the dashboard tables

Date: 2026-11-29 · Status: accepted (amends [ADR 0008](0008-clean-in-polars.md))

## Context

ADR 0008 kept the clean stage in Polars and said dbt would come in at the
enrich stage, where the work turns relational. When enrich was designed (M6),
its whole job was one join to the exchange rates, one to CPI, and two
multiplications, so every price can be compared on one scale: US dollars of a
reference year.

The reference year is a setting (`COFFEE_REVIEW_ENRICH__BASE_YEAR`, default
2025), and it had to be clear to anyone looking at the data which year's
dollars a number is in.

## Decision

- **Enrich is a Polars stage**, shaped like clean:
  - a pure transform (`transforms/price_in_usd.py`);
  - a contract (`models/enriched.py`);
  - a store (`storage/enriched_store.py`);
  - a report.
- **The reference year is in the column names**: `price_usd_2025`,
  `price_per_100g_usd_2025`. The contract is built from the setting, and the
  report's first line names the scale.
- **dbt comes in at M8**, for the dashboard tables: one review table,
  roasters, a calendar, and stable published schemas.

## Why

- **The work is small and fits the existing stage.** It needs one codebase and
  one test style (pytest with fakes), and the hand-worked conversion figures
  test directly.
- **A column name built from a setting doesn't suit dbt.** dbt's enforced
  contracts list column names in YAML, while Polars builds the name in one
  line.
- **The year in the name can't be missed** in a Parquet file, a notebook or a
  dashboard. A fixed name such as `price_real` would rely on readers finding
  a companion column or the docs.

## Consequences

- Changing the reference year renames two columns, so anything reading them
  (the M8 dbt models, notebooks) follows the setting.
- A reference year whose 12 CPI months aren't all published stops the run.
  Today that's 2026, which is missing November and December.
- dbt still has its natural home in M8, where the work is modelling several
  related tables.
