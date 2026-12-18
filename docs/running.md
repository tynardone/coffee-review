# Running the pipeline

Each stage, in order: what it needs, what it writes, what to check, and its
exit codes. Prefix every command with `uv run`. Exit codes everywhere: 0
finished · 1 error · 2 bad options; 3 where noted.

## Scrape

```bash
coffee-review scrape --limit 20   # try it
coffee-review scrape              # everything new or changed
```

The first full run fetches about 9,400 pages (about 31 minutes at the default
5 requests a second); later runs take seconds. It's resumable: run it again
and it carries on.

- `--rate R` sets requests a second (at most 10); `--concurrency C` overrides
  the worked-out concurrency, for experiments ([ADR 0005](decisions/0005-scrape-speed.md)).
- The closing lines give what was fetched and the achieved rate. Well below
  the setting, with slow responses, means the site is struggling: lower `--rate`.
- If more than 25 reviews (and over 5% of those saved) seem to leave the
  sitemap at once, the run refuses to mark them and exits 1. Rerun with
  `--allow-delisting` if it's real.
- Exit 3: the site pushed back (a 429, 403, challenge page, or 5 failures in
  a row).
- Full DEBUG log: `data/logs/scrape-<UTC time>.log`. The manifest:
  `sqlite3 data/bronze/raw/manifest.sqlite "select status, count(*) from reviews group by 1"`.

## Parse

`coffee-review parse` (about 6 s) writes `data/bronze/parsed/{roasted,green}/`
(`reviews.parquet` with values as text, `extra_fields.parquet`),
`parse_issues.parquet` and `report.md`. In the report, *Unknown labels and
headings* should be empty: anything there is a new field name (add it to
`parsers/field_aliases.py`). *Value shapes* (digits as `9`, words as `a`) are
the clean stage's starting point. Why values stay text:
[ADR 0007](decisions/0007-parse-text-type-later.md).

## Clean

`coffee-review clean` (about 1 s) writes the typed tables to
`data/silver/clean/{roasted,green}/reviews.parquet`, every rule applied to a value
to `cleaning_log.parquet`, and `report.md`. It stops without writing if a
table breaks its contract (`models/clean.py`) or a value became empty with no
rule saying why.

- *To review* in the report lists values the lookup tables don't know and
  close-spelling matches, marked **new** since the last run (the run warns
  too). Fix one by adding its spelling to `src/coffee_review/transforms/lookups/`
  and cleaning again.
- `roaster_review.csv` holds roaster pairs for a person to decide: type
  `same` or `different` in `decision`, run `coffee-review roasters apply`,
  then clean again ([how](explainers/roaster-names.md#settling-an-item)).
- The country and currency lists are generated from ISO standards:
  `uv run python scripts/generate_lookup_tables.py`.

## Economic data

```bash
coffee-review cpi   # US CPI-U from the BLS; no key
coffee-review fx    # exchange rates; needs COFFEE_REVIEW_OPENEXCHANGERATES__API_KEY
```

These write `data/silver/economic/fx.parquet` (units per US dollar, the 1st of each
month since 2010) and `cpi.parquet` (monthly since 1997; October 2025 was never
collected). Each run asks only for what isn't saved: about 200 requests for
the first `fx` run (the free plan allows 1,000 a month), 3 for `cpi`, none
after. Responses are kept under `data/bronze/raw/`, and the tables are rebuilt from
them ([ADR 0009](decisions/0009-keep-raw-economic-responses.md)). Exit 3: the
source refused or didn't answer; rerun later.

## Enrich

`coffee-review enrich` needs `clean`, `fx` and `cpi`, and makes no requests.
It writes `data/silver/enriched/{roasted,green}/reviews.parquet` with prices in US
dollars of the reference year (`COFFEE_REVIEW_ENRICH__BASE_YEAR`, default
2025; columns carry the year) and per 100 g, and `report.md`. A year without
all 12 CPI months stops the run. Every unconverted price says why in
`price_conversion` ([ADR 0010](decisions/0010-enrich-in-polars.md)).

## Keywords

`coffee-review keywords` (about a minute) needs `clean`. It writes
`data/silver/keywords/review_keywords.parquet` (review, field, keyword) and
`report.md`. Negated words ("no bitterness"), people's names and keywords in
fewer than `COFFEE_REVIEW_KEYWORDS__MIN_REVIEWS` reviews (default 20) don't
count. The report lists what was dropped, to tune
`transforms/lookups/keyword_stopwords.csv` and `keyword_allowed_names.csv`.
Review text is never stored ([ADR 0013](decisions/0013-keywords-with-spacy.md)).

## Gold and the dashboard

```bash
coffee-review gold                 # dbt builds data/gold/coffee.duckdb (~3 s)
quarto preview dashboard           # the dashboard, locally
PRE_COMMIT_ALLOW_NO_CONFIG=1 uv run quarto publish gh-pages dashboard
```

`gold` needs `enrich` and `keywords`, runs every dbt model and test, and
writes `reviews`, `roasters`, `green_reviews` and `review_keywords`. Exit 1
also means a failed dbt test or a reference year that doesn't match.

Publishing renders the dashboard and pushes it to the `gh-pages` branch
(the variable lets that commit past pre-commit, which the branch doesn't
have). Unset `COFFEE_REVIEW_GOLD_PATH` first, or the site is built from
whatever gold file it names. CI renders from synthetic data and never
publishes ([how the dashboard works](explainers/dashboard.md)).
