# 0012. Gold tables in dbt on DuckDB; a Quarto dashboard on GitHub Pages

Date: 2026-12-10 · Status: accepted

## Context

After M6 the pipeline ended at the enriched layer: two Parquet tables of
cleaned reviews with prices in US dollars of a reference year. Nobody outside
the project could see any of it. M8 adds the layer people look at: tables
shaped for reading, and a public dashboard of plain descriptive statistics
(reviews over time, top origins and roasters, the dearest coffees, how scores
are spread, how scores move with price).

ADR 0010 left dbt for this step, where the work is modelling tables for
reading. The roadmap note of 2026-11-29 chose one wide table over a star
schema.

## Decision

- **Gold is built by dbt Core (v1) with dbt-duckdb**, from the enriched
  Parquet read in place, into `data/gold/coffee.duckdb`. `coffee-review gold`
  runs `dbt build` (models and tests) in a child process.
- **Three tables:** `reviews` (one wide row per roasted review), `roasters`
  (a summary of `reviews`), `green_reviews`. Ephemeral staging models select
  the columns, rename the year-named price columns to stable names
  (`price_usd_real`, `price_per_100g_real`, plus `price_reference_year`) and
  drop the review text. Enforced contracts and dbt tests guard all three,
  including a test that no review-text column exists.
- **dbt reshapes and summarises; it doesn't clean.** Cleaning stays in the
  Polars clean stage (ADR 0008).
- **The dashboard is a Quarto document** (`dashboard/`, `format: dashboard`)
  with Plotly charts. Its numbers come from `coffee_review.dashboard.queries`,
  which is tested; the document only draws.
- **It is published by hand** to GitHub Pages with
  `quarto publish gh-pages dashboard`, after `coffee-review gold`. CI renders
  it from synthetic data and never publishes.
- **Only scores, prices and names are published.** The review text is
  coffeereview.com's writing and never reaches gold.

## Why

- **dbt suits this layer.** It's SQL over tables with tests and contracts
  beside the models, and it reads Parquet through DuckDB with no load step.
- **dbt Core v1 over the new "v2" engine.** v1 installs with uv as an
  Apache-2.0 Python package and works on Python 3.14; v2 is a separate Rust
  binary under its own licence agreement, with DuckDB "CLI only". dbt Labs
  says v1 "remains fully supported".
- **One wide table.** About 9,000 reviews, one fact and thin dimensions: joins
  would add nothing, and dashboards read one table most simply.
- **A child process for dbt.** In-process, dbt-duckdb keeps the gold file
  open, and dbt's global state leaks between runs; a child process avoids
  both and leaves nothing in the repo.
- **Quarto.** It renders a static, interactive dashboard from Python, so the
  project stays one language, and publishes to GitHub Pages for free. It is
  actively developed.

## Alternatives considered

- **Evidence.** The first pick: SQL and Markdown pages over DuckDB, built to a
  static site. Dropped because Evidence has become a hosted product
  (Evidence Studio) whose new CLI runs as a server; the static npm framework
  is now "legacy" (last release February 2026). It would also have brought
  npm into the project.
- **marimo, exported as a static page.** The notebook tool already in use,
  but it reads as a notebook, not a dashboard.
- **Streamlit.** Its free hosting runs the app from the repository, which
  would mean committing the data.
- **A star schema.** Worth it once a second fact table or source shares
  dimensions with reviews; that change would get its own ADR.
- **Publishing from CI.** CI has no real data, by design; publishing stays a
  deliberate step on the laptop.
