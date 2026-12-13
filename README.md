# coffee-review

A data pipeline that scrapes every review on [coffeereview.com](https://www.coffeereview.com),
parses and cleans it, and converts prices to inflation-adjusted US dollars.
It's a learning and portfolio project: the pipeline's structure and testing are
as much the point as the dataset.

## Pipeline

1. **Scrape**: find reviews through the site's sitemap; download only what's new
   or changed.
2. **Parse**: pull review fields out of the saved HTML.
3. **Clean**: normalize dates, scores, origins, prices and roaster names into a typed table.
4. **Economic data**: monthly exchange rates (OpenExchangeRates) and US
   CPI-U (BLS), fetched once and kept.
5. **Enrich**: convert prices to US dollars of one reference year, and per 100 g.
6. **Keywords**: find keywords in the review text with spaCy.
7. **Gold and dashboard**: dbt builds tables for reading; a Quarto dashboard
   shows them.

Each stage reads one data layer under `data/` and writes the next, so any stage
can be rerun on its own. Status: see the [roadmap](docs/roadmap.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env   # add an OpenExchangeRates key (only the FX stage needs it)
uv run pre-commit install
uv run coffee-review --help
```

## Running the scraper

Start small, then go full:

```bash
uv run coffee-review scrape --limit 20   # try it: fetch 20 pages
uv run coffee-review scrape              # everything new or changed
```

The first full run fetches about 9,400 pages, about 31 minutes at the default
5 requests per second. It's resumable: if it stops for any reason, run it
again and it continues where it left off. Later runs fetch only new and
changed reviews, in seconds.

**Speed.** `--rate R` sets requests per second (at most 10); concurrency is
worked out from it. For experiments, `--rate R --concurrency C` sets both,
within sensible bounds. See [ADR 0005](docs/decisions/0005-scrape-speed.md).

**Reading the result.** Every run ends with two lines, e.g.

```
scrape finished: 12 fetched (3 new, 9 changed), 9,388 unchanged, 0 failed, 0 gone, 1 delisted
  in 14s · 24 requests · avg 1.7/s · avg response 0.48s · rate 5.0/s, concurrency 5
```

If the achieved rate is well below the setting and responses are slow, the
site is struggling: lower `--rate`.

**A broken-looking sitemap.** If more than 25 reviews (and more than 5% of
those saved) seem to have left the sitemap at once, the run refuses to mark
them and exits 1. If you know it's real, rerun with `--allow-delisting`.

**Exit codes.** 0 finished · 1 error · 2 bad options · 3 stopped because the
site pushed back (a 429, 403, challenge page, or 5 failures in a row).

**Logs.** The terminal shows progress; the full DEBUG log of each run is in
`data/logs/scrape-<UTC time>.log`. The manifest can be inspected while a run is
going:

```bash
sqlite3 data/raw/manifest.sqlite "select status, count(*) from reviews group by 1"
```

## Parsing

```bash
uv run coffee-review parse
```

Reads every saved page and writes the parsed layer in about 6 seconds:

- `data/parsed/roasted/` and `data/parsed/green/`: a `reviews.parquet` each
  (one row per review, values as text as they appear on the page) and an
  `extra_fields.parquet` (labels and headings the parser didn't recognise);
- `data/parsed/parse_issues.parquet`: pages worth a look;
- `data/parsed/report.md`: the report.

**Reading the report.** *Coverage* shows how often each field was found.
*Unknown labels and headings* should be empty; anything listed there is a new
name for a field (add it to `parsers/field_aliases.py`) or a new field.
*Value shapes* show the formats each field comes in, with digits as `9` and
words as `a`: the starting point for the clean stage. *Issues* lists pages with
no review template, a missing title/date/rating, or a parser error.

Every run replaces the previous output. See
[ADR 0007](docs/decisions/0007-parse-text-type-later.md) for why values stay
text until the clean stage.

## Cleaning

```bash
uv run coffee-review clean
```

Reads the parsed layer and writes the clean (silver) layer in about a second:

- `data/clean/roasted/` and `data/clean/green/`: a typed `reviews.parquet`
  each: `review_month` (always the 1st), numeric scores, Agtron as whole-bean
  and ground readings, price as amount, currency, quantity, unit and grams,
  origin as country and growing region (with a standard region name for the
  15 biggest origins), roaster as city, region and country,
  and one name per roaster (spellings merged; see `transforms/roasters.py`);
- `data/clean/cleaning_log.parquet`: one row for every rule applied to a value,
  with the original text;
- `data/clean/report.md`: the report;
- `data/clean/roaster_review.csv`: roaster pairs for a person to decide. Type
  `same` or `different` in its `decision` column, then
  `uv run coffee-review roasters apply` and clean again
  ([how it works](docs/explainers/roaster-names.md#settling-an-item)).

Every run checks both tables against their contract (`models/clean.py`) and
stops without writing anything if one breaks it, or if a value became empty
with no rule saying why.

**Reading the report.** *Rules applied* shows what was changed and how often.
*To review* lists values the lookup tables don't know (an unplaced origin, an
unknown unit or currency) and misspellings matched by close spelling
(`Calfornia → California`), each marked **new** when the last run didn't have
it; the run also logs a warning when anything is new. To fix one, add its
spelling to a table in `src/coffee_review/transforms/lookups/` and run `clean`
again (no rescrape or reparse needed). *Coverage* and *Distributions* are a
quick check that the results look right.

The complete country and currency lists are generated from ISO standards:
`uv run python scripts/generate_lookup_tables.py`. See
[ADR 0008](docs/decisions/0008-clean-in-polars.md) for why the clean stage is
Polars and how it fits the later dbt layers.

## Economic data

```bash
uv run coffee-review cpi   # US CPI-U from the BLS; no key needed
uv run coffee-review fx    # exchange rates; needs COFFEE_REVIEW_OPENEXCHANGERATES__API_KEY
```

The two tables the enrich stage needs to convert prices to US dollars
and adjust them for inflation:

- `data/economic/fx.parquet`: units of each currency per US dollar on the
  1st of every month since 2010 (UTC);
- `data/economic/cpi.parquet`: US CPI-U (all items, not seasonally adjusted),
  monthly since 1997. October 2025 is missing: the BLS never collected it.

Each run asks only for what isn't saved yet: the first `fx` run is about 200
requests (of the free plan's 1,000 a month), the first `cpi` run 3, and a
rerun none. Every response is kept as received under `data/raw/fx/` and
`data/raw/cpi/`, and the tables are rebuilt from those files, so a parser fix
needs no new requests. Exit codes: 0 finished · 1 error · 3 stopped because the
source refused or didn't answer (rerun later; it carries on). See
[ADR 0009](docs/decisions/0009-keep-raw-economic-responses.md).

## Enriching

```bash
uv run coffee-review enrich
```

Puts every price on one scale: US dollars of a reference year, per 100 g.
Needs `clean`, `fx` and `cpi` to have run, and makes no requests. It writes
`data/enriched/roasted/` and `data/enriched/green/` (each a `reviews.parquet`
with every clean column plus `price_usd`, `price_usd_2025`,
`price_per_100g_usd_2025`, `price_cpi_estimated` and `price_conversion`), and
`data/enriched/report.md`.

The reference year is `COFFEE_REVIEW_ENRICH__BASE_YEAR` (default 2025). It
names the columns, so a number's year is always in sight, and the report's
first line says what the scale is. A year whose 12 CPI months aren't all
published stops the run. Every price that isn't converted says why in
`price_conversion` (no price, no exchange rate, or no CPI yet for its month).
Exit codes: 0 finished · 1 error. See
[ADR 0010](docs/decisions/0010-enrich-in-polars.md).

## Keywords

```bash
uv run coffee-review keywords
```

Finds keywords in each roasted review's three text fields (the tasting note,
the notes, the bottom line) with [spaCy](https://spacy.io/): noun phrases
("dark chocolate"), nouns ("cedar") and describing words ("juicy"), in
dictionary form. Needs `clean` to have run, makes no requests, and takes
about a minute. It writes `data/keywords/review_keywords.parquet` (one row per
review, field and keyword) and `data/keywords/report.md`.

Words said only in the negative ("no bitterness") don't count, nor do
people's names or keywords in fewer than `COFFEE_REVIEW_KEYWORDS__MIN_REVIEWS`
reviews (default 20). The report lists what was dropped, to tune two
hand-kept lists in `transforms/lookups/`: `keyword_stopwords.csv` (words that
say nothing) and `keyword_allowed_names.csv` (varieties and places the name
recogniser mistakes for people). The review text itself is never stored.
Exit codes: 0 finished · 1 error. See
[ADR 0013](docs/decisions/0013-keywords-with-spacy.md).

## Gold layer and dashboard

```bash
uv run coffee-review gold           # dbt builds data/gold/coffee.duckdb (~3 s)
uv run quarto preview dashboard     # the dashboard, locally
```

`gold` reads the enriched and keyword tables (run `enrich` and `keywords`
first), makes no requests,
and runs every dbt model and test in `dbt/`. It writes four tables to
`data/gold/coffee.duckdb`: `reviews` (one row per roasted review), `roasters`,
`green_reviews` and `review_keywords`. Prices there have stable names (`price_usd_real`,
`price_per_100g_real`) with the year in `price_reference_year`. The review
text never reaches gold. Exit codes: 0 finished · 1 error (no enriched data,
a reference year that doesn't match it, or a failed dbt test).

The dashboard in `dashboard/` is a [Quarto](https://quarto.org/) document
(install once with `brew install --cask quarto`) that reads the gold file.
To publish it on GitHub Pages:

```bash
PRE_COMMIT_ALLOW_NO_CONFIG=1 uv run quarto publish gh-pages dashboard
```

This renders it and pushes the site to the `gh-pages` branch, live at
<https://tynardone.github.io/coffee-review/>. The variable lets the commit
to `gh-pages` through: that branch has no pre-commit config, and the hook
would refuse it. Unset `COFFEE_REVIEW_GOLD_PATH` first, or the site is built
from whatever gold file it names. Only
scores, prices, names and keywords are published. CI renders the dashboard from
synthetic data and never publishes. See
[how the dashboard is built and published](docs/explainers/dashboard.md) and
[ADR 0012](docs/decisions/0012-gold-in-dbt-and-a-quarto-dashboard.md).

## Checks

```bash
uv run pytest            # tests (add --cov for coverage)
uv run ruff check        # lint
uv run ruff format       # format
uv run mypy              # types
uv run lint-imports      # the dependency rule (import-linter)
uv run pre-commit run --all-files
```

## Docs

- [Architecture](docs/architecture.md): the pipeline, the dependency tree and
  the data flow inside each stage, as diagrams
- [Data dictionary](docs/data-dictionary.md): every column of every table,
  generated from the models (`uv run python scripts/generate_data_dictionary.py`)
- [Roadmap](docs/roadmap.md): milestones and progress
- [Conventions](docs/conventions.md): structure, naming and test rules
- [Decisions](docs/decisions/): why things are the way they are
- Explainers: [how a scrape run works](docs/explainers/scrape-pipeline.md),
  [how roaster names are grouped](docs/explainers/roaster-names.md),
  [how the tests are built](docs/explainers/testing.md) and
  [how the dashboard is built and published](docs/explainers/dashboard.md)
- [Reading a review](docs/reading-a-review.md): what the scores and Agtron
  readings mean
