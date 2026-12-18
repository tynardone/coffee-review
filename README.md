# coffee-review

A data pipeline that scrapes every review on [coffeereview.com](https://www.coffeereview.com),
cleans it, puts prices in inflation-adjusted US dollars, and publishes a
dashboard: <https://tynardone.github.io/coffee-review/>. It's a learning and
portfolio project: the pipeline's structure and testing are as much the point
as the dataset.

## Pipeline

Each stage reads one data layer under `data/` and writes the next, so any stage
can be rerun on its own.

| Stage | Command | Writes |
|---|---|---|
| Scrape: new and changed pages, via the sitemap | `coffee-review scrape` | `data/bronze/raw/` |
| Parse: fields out of the HTML, as text | `coffee-review parse` | `data/bronze/parsed/` |
| Clean: typed dates, scores, places, prices, roaster names | `coffee-review clean` | `data/silver/clean/` |
| Economic data: exchange rates and US CPI | `coffee-review fx`, `coffee-review cpi` | `data/silver/economic/` |
| Enrich: prices in real US dollars per 100 g | `coffee-review enrich` | `data/silver/enriched/` |
| Keywords: from the review text, with spaCy | `coffee-review keywords` | `data/silver/keywords/` |
| Gold: dbt tables for reading | `coffee-review gold` | `data/gold/coffee.duckdb` |
| Dashboard: Quarto, from gold | `quarto preview dashboard` | `dashboard/_site/` |

Prefix each with `uv run`. What each stage writes, how to read its report and
its exit codes: [running the pipeline](docs/running.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/) (and [Quarto](https://quarto.org/)
for the dashboard).

```bash
uv sync
cp .env.example .env   # add an OpenExchangeRates key (only the fx stage needs it)
uv run pre-commit install
uv run coffee-review scrape --limit 20   # try it on 20 pages
```

## Checks

```bash
uv run pytest
uv run pre-commit run --all-files   # ruff, mypy, import-linter
```

## Docs

- [Running the pipeline](docs/running.md): each stage's outputs, reports and exit codes
- [Architecture](docs/architecture.md): the pipeline, the dependency rule and each stage's data flow
- [Data dictionary](docs/data-dictionary.md): every column of every table (generated)
- [Conventions](docs/conventions.md): naming, docstrings and tests
- [Decisions](docs/decisions/): why things are the way they are
- [Roadmap](docs/roadmap.md): what's done and what's next
- [Findings](docs/findings/): what the analyses found
- Explainers ([docs/explainers/](docs/explainers/)): how the scraper, roaster
  names, tests, dashboard and analyses work
- [Reading a review](docs/reading-a-review.md): what the scores and Agtron readings mean
