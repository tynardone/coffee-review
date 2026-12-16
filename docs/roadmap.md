# Roadmap

Built one stage at a time. A stage is finished when its **Done when** line is
true, and only then does the next one start. Ideas that come up along the way go
in the [Backlog](#backlog), not into the current stage.

Why things are the way they are: [decisions/](decisions/).

## M0. Foundations

- [x] Settings load with an empty environment; real base URLs; `COFFEE_REVIEW_` prefix
- [x] FX client sends its key in the `Authorization` header, never in the URL
- [x] Typer CLI entry point (`coffee-review --help`, `--version`)
- [x] pytest harness; tests for the HTTP client
- [x] Strict mypy, pre-commit hooks, GitHub Actions workflow
- [x] Roadmap, conventions, decision records, README
- [x] CI green on GitHub (after the remote is created)

**Done when:** `uv run coffee-review --help` works, pre-commit and the full
check suite pass locally, `http.py` is tested, the CI workflow is written, and
the docs exist.

## M1. Scraper

- [x] Fetch and parse the sitemap index and child sitemaps into (URL, lastmod)
- [x] Fetch review pages politely; failures returned per page, never ending the run
- [x] Raw store: gzipped HTML + SQLite manifest, behind the `RawStore` Protocol
- [x] Incremental logic (new, failed, never fetched, changed, 24-hour lookback; gone pages skipped)
- [x] Stop on pushback (429, 403, challenge page, 5 failures in a row)
- [x] Delisted reviews kept and marked; guard against a broken sitemap (over 25 and 5%; `--allow-delisting` to override)
- [x] `coffee-review scrape [--full] [--limit N] [--rate R] [--concurrency C]`
- [x] Run measurement: requests, elapsed, achieved rate, mean response time
- [x] First real run with `--limit 20` (2026-11-21: 2 runs, 40 pages, 0 failures, avg response ~0.5s)
- [x] First full scrape (2026-11-22: 9,440 reviews, 261 MB; 4 encoded-slug pages fixed and refetched)

**Done when:** a full scrape and a no-op incremental rerun both work, failures
are logged and retried on the next run, and the incremental rules are covered
by tests.

## M2. Parser

- [x] Survey HTML variants across the site's history; 10 trimmed fixtures (prose replaced with placeholders)
- [x] Parsed-record contract: `RoastedReview` and `GreenReview`, one Parquet dataset each
- [x] One alias table for every name a field has had; unknown labels kept in `extra`
- [x] Pure page parser; missing fields are `None`; problems recorded as issues
- [x] Parse report: coverage, unknowns, issues, value shapes
- [x] `coffee-review parse` (always a full re-parse; about 6 seconds)
- [x] First real parse (2026-11-22): 9,440 pages → 9,330 roasted (42 sold green), 110 green; 0 unknown labels; 1 issue, explained below

Explained, not bugs (from the first report):

- `peaberry-green` has no rating: the site's score element is empty.
- `aged-sumatra-2` (no blind assessment or notes) and `kenya-karagoto` (no notes): the site has empty paragraphs under those headings.
- `chocolate-espresso-blend` and `golden-geisha-blend` have no Roaster Location row.

**Done when:** every fixture variant parses correctly, a full parse over the raw
layer completes, and the parse-failure rate is reported and understood.

## M3. Clean

Starting input: the value shapes in `data/parsed/report.md`. For example, every
review date is `a 9999` ("Month Year"); prices come in `$…/12 ounces`,
`NT $…/200 grams`, `NA` and more; Agtron uses `0/0`, `/` and `NA/NA` for
unknown, and some second values exceed 100; 1997–1999 scores use decimals.

- [x] Clean-table contract: pandera models for roasted, green and the cleaning log
- [x] Dates (`review_month`), rating and scores, roast level, Agtron (2002–03 swap, typo patterns), text sections
- [x] Places: origin country and region, roaster city, region and country; complete ISO country list, close spellings flagged
- [x] Price: amount, currency (ISO codes; `$` and `¥` read from the roaster's country), quantity, unit, grams; green lot sizes in kg
- [x] Cleaning log, report with a *To review* list marked new since the last run, and a warning when anything is new
- [x] `coffee-review clean` (always a full clean; under a second)
- [x] First real clean (2026-11-22): 9,440 reviews; contract passes; 0 values lost without a rule; 0 of 8,239 disclosed origins unplaced; 1 of 7,315 real prices unparsed; Agtron 71 swapped, 6 typos corrected

Left as they are, listed in the report (guessing would be wrong):

- 30 multipack prices (`six 8-ounce cans`, `12 9.5-ounce cans`) keep amount and currency, no quantity. A follow-up could multiply them out.
- `.8 ounces`, `.12 ounces`, `$70/00/4 ounces`, `$19..75/12 ounces`: typos with more than one reading.
- `#23.00` (probably `$`) and one price with no symbol: currency unknown.
- 7 roaster locations that aren't places, or are a city alone (`Swiss Water Process`, `Grower`, `$12.75/12 ounces`, `Los Angeles`).
- Lot sizes in boxes or bags (`6 boxes of 76 lbs each`).

**Done when:** the clean table validates against its schema and the transforms
have property tests.

## M4. Economic data

Why: [ADR 0009](decisions/0009-keep-raw-economic-responses.md).

- [x] Every response saved as received under `data/raw/`; tidy tables rebuilt from them on every run
- [x] FX: the 1st of every month from 2010 (first non-USD price 2010-03), USD base, once each UTC day is over
- [x] CPI-U `CUUR0000SA0` from 1997, keyless BLS v1 (10 years a request), M13 dropped; months the source marks unavailable not asked again
- [x] `coffee-review fx`, `coffee-review cpi` (exit 3 when the source refuses or is down)
- [x] Simplified (2026-11-23): with only two fixed sources, the source registry, Protocols, fakes and gap tables went
- [x] First real runs (2026-11-23): CPI took 3 requests for 357 months, 1997-01 to 2026-10, with October 2025 missing (the BLS collected no data during the 2025 government shutdown); FX took 203 requests for 33,925 rows; both reruns took none

**Done when:** both are up to date and a rerun costs zero requests.

Notes for M6: the one priced review from before the FX table (2009-02) is in
USD, so it needs no rate; reviews dated October 2025 have no CPI month.

## M5. Roaster names

Why: one roaster is often written several ways (`JBC Coffee Roasters` and
`JBC`, `El Gran Cafe` and `El Gran Café`), which splits it in two for the
dashboard and the models. The first clean has 1,621 roaster spellings across
9,350 roasted reviews. In scope: the same name written differently. Out of
scope: renamed, merged or sold roasters.

Part of the clean stage. How it works: [explainers/roaster-names.md](explainers/roaster-names.md).

- [x] Design written and approved (2026-11-23)
- [x] Spellings that differ only in case, accents, punctuation or words like *Coffee Roasters* become one name, unless their roasters are in different countries (then they're listed for review)
- [x] Close spellings (rapidfuzz) merge at a score of 0.90 or more; from 0.85, or 0.80 in the same city, they're listed for review
- [x] Roasters in different countries are never merged automatically, even through a chain of merges
- [x] A person's decisions are kept in `roasters.csv` (same roaster) and `distinct_roasters.csv` (different roasters), and never asked again
- [x] The most common spelling is kept, the original stays in the cleaning log, and the thresholds are settings
- [x] First real clean (2026-11-25): 1,696 spellings became 1,550 roasters; the 17 pairs listed for review were decided (6 the same roaster, 11 different) and one kept name fixed, leaving 1,544 roasters
- [x] Review sheet (2026-11-25): pairs are decided in `data/clean/roaster_review.csv` and written by `coffee-review roasters apply`

**Done when:** every merge is a shared key, a close spelling above the
threshold with no location conflict, or a row in `roasters.csv`; the review
list is worked through; and the rules have tests.

## Origin growing regions

Why: the region text below the country is the page's own (1,357 different
values), too scattered to compare reviews or use in the models. Part of the
clean stage. How it works: `transforms/growing_regions.py`.

- [x] Design written and approved (2026-11-26)
- [x] `origin_growing_region` in both clean tables: one standard region from
  `origin_regions.csv`, for the 15 countries with 100+ reviews, one level per
  country (Ethiopia's trade regions, Colombia's departments, Brazil's states,
  Guatemala's and Costa Rica's official coffee regions…)
- [x] Two regions in one text are `Multiple`; region text naming nothing
  known is listed in the report to review
- [x] First real clean (2026-11-26): 5,762 of 9,464 reviews got a region (113
  regions, plus 128 `Multiple`); in every covered country 90–100% of the
  reviews with region text. 83 reviews are left to review: farm and village
  names, text that isn't a place, and places whose region isn't certain
  (San Martín Jilotepeque, Kersa, Tobosi)
- [x] A broader name beside a word the table doesn't know (`Djimmah, Oromia`)
  is listed for review, so new spellings aren't hidden

**Done when:** every covered country with 150+ reviews names a region for at
least 85% of its reviews with region text, and the rules have tests.

## M6. Enrich: comparable prices

Why: prices are in the roaster's currency and the review month's money, so
`NT$700/200 g` in 2014 and `$22/12 oz` in 2024 can't be compared. Enrich puts
every price in US dollars of one reference year, per 100 g. dbt moved to M8
([ADR 0010](decisions/0010-enrich-in-polars.md)).

- [x] Design written and approved (2026-11-27)
- [x] `coffee-review enrich`: `price_usd`, `price_usd_<year>` and `price_per_100g_usd_<year>` on every priced review; the reference year is `COFFEE_REVIEW_ENRICH__BASE_YEAR` (default 2025) and names the columns
- [x] Every unconverted price says why (`price_conversion`); a single unpublished CPI month is estimated from its neighbours and flagged
- [x] The contract is built from the reference year; the report's first line names the scale
- [x] First real run (2026-11-29): 7,261 of 7,335 priced reviews converted. The other 74 are from November 2026, whose CPI isn't out yet. 63 used the estimated October 2025 CPI. The median price per 100 g in USD is about $7 in 2025 dollars, steady across years; the dearest are $400 Geisha lots sold in 20 g samples.

**Done when:** a run from the clean and economic layers writes both enriched
tables and the report, every unconverted price has a reason, and the
conversion has hand-worked tests.

## M8. Gold layer and dashboard

Why: the data ends in Parquet that nobody outside the project can see. M8
builds tables for reading with dbt on DuckDB, and a public dashboard of plain
descriptive statistics over them
([ADR 0012](decisions/0012-gold-in-dbt-and-a-quarto-dashboard.md)).

- [x] Design written and approved (2026-12-10). One wide table, not a star
  schema: thin dimensions, one fact and about 9,000 rows mean joins add
  nothing. Move to a star schema when a second fact table or source shares
  dimensions with reviews, and record that in an ADR.
- [x] `coffee-review gold`: dbt (Core v1, dbt-duckdb) builds `reviews`,
  `roasters` and `green_reviews` in `data/gold/coffee.duckdb`, with stable
  price names, no review text, enforced contracts and dbt tests
- [x] A Quarto dashboard: Overview, Origins, Roasters, Prices, Scores, Price
  vs scores; its numbers come from tested queries
- [x] CI builds gold from synthetic data and renders the dashboard
- [x] First real run (2026-12-10): 9,354 reviews, 1,473 roasters, 110 green
  reviews, 23 dbt tests passed. Price per 100 g rises with every score; the
  strongest is the overall rating (Spearman 0.43).
- [x] Published on GitHub Pages (2026-12-12):
  <https://tynardone.github.io/coffee-review/>
- Not in M8: flavour notes (text-mining work of its own, from the review
  text) and splitting blends into their origins (`review_origins`).

**Done when:** `coffee-review gold` builds the three tables with every dbt
test passing, the dashboard renders from them, and it's live on GitHub
Pages.

## M9a. Keywords

Why: the review text says what each coffee tastes like and how it was made,
but nothing downstream can use it. M9a finds keywords in it and shows them,
as the base for price prediction, clustering and statistics
([ADR 0013](decisions/0013-keywords-with-spacy.md)).

- [x] Design written and approved (2026-12-12): keywords discovered with
  spaCy, no vocabulary yet; one row per review, field and keyword;
  keywords may be published, the text may not; people's names left out
- [x] `coffee-review keywords`: noun phrases, head nouns and describing
  words from the three text fields; negated mentions, stopwords, names and
  rare keywords dropped; a report to tune the two hand-kept lists
- [x] `review_keywords` in gold, tested against `reviews`
- [x] A Keywords dashboard page: commonest keywords per field, the top five
  by year, keywords found together, rating and price with and without each
- [x] First real run (2026-12-12): 2,488 keywords over all 9,354 reviews
  (350,676 rows). "Rich" is in about a third of tasting notes before 2015
  and 16% after. Roasted, espresso and acidity are stopwords: they say how
  a coffee was reviewed (roasted, brewed as espresso, acidity scored), not
  what it tastes like. About 100 more stopwords (2026-12-13) drop the
  review's own vocabulary (the with-milk test, "straight shot"), the
  roaster's retail text, the paragraphs explaining processing methods, and
  generic praise.
- [x] Published on GitHub Pages (2026-12-13):
  <https://tynardone.github.io/coffee-review/#keywords>

**Done when:** `coffee-review keywords` and `gold` build `review_keywords`
with every test passing, and the Keywords page is live.

## M10. Dashboard additions

Why: the dashboard described the data but answered few of the questions a
reader brings to it: has scoring changed, where are good cheap coffees, do
light roasts score higher, which roasters stand out, and "find me a coffee".
All from the gold tables as they are; no pipeline change.

- [x] Design written and approved (2026-12-13). Roasters and keywords are
  compared on points above their review year's average, because ratings
  rose over the years; every threshold is a named constant the captions read
- [x] Score trend: average rating and share rated 93+ by year
- [x] Find a coffee: every roasted review in one table, filtered in the
  browser (Observable JS); names, scores and prices only
- [x] Best value (rated 93+, latest five years, cheapest per 100 g) and the
  median price at each rating
- [x] Rating and ground Agtron by roast level
- [x] Roasters that beat their year, and where roasters are, by year
- [x] Origins map (`countries.csv` gains ISO-3 codes); Hawaii and Saint
  Helena have no code and are named in the caption
- [x] Keywords that go with higher or lower ratings (tasting note, notes)
- [x] Small fixes: build date, thresholds in captions, lift to one place,
  caption wording, a test with a keyword in every review
- [x] First real render (2026-12-13): the average rating rose from 79.9
  (1997) to 94.0 (2026), and the share rated 93+ from 1% to 87%. Medium-Light
  roasts have the highest median rating (94), Very Dark the lowest (86).
  Terroir Coffee stands out most (+3.0 points over 66 reviews). The
  tasting-note keywords with the highest ratings are passionfruit,
  frankincense and star jasmine; the lowest are pod and capsule words
  (keurig, device, ounce). The page is 10.6 MB (2.4 MB compressed); the
  finder's rows are 3.0 MB of it (0.3 MB compressed).
- [x] Published on GitHub Pages (2026-12-13):
  <https://tynardone.github.io/coffee-review/#find-a-coffee>
- [x] A Findings page (2026-12-16): the price analysis results, refitted at
  every render by `coffee_review.analysis.findings`: four computed
  takeaways, the price index raw against like for like, origin premiums raw
  against like for like, what sets the price, and links to the write-ups.
  The Prices page's median chart points to it. Published 2026-12-16:
  <https://tynardone.github.io/coffee-review/#findings>

**Done when:** every addition is on the live site with the tests passing.

## Later

Designed when reached, each from the keywords and the gold tables.

- **M9b.** Predict price from the keywords and the other metrics.
  - [x] Why did prices rise? A narrative notebook,
    `notebooks/price_over_time.py`, with the tested pieces in
    `src/coffee_review/analysis/` (see
    [the explainer](explainers/price-over-time.md)). Findings written up:
    [why prices rose](findings/price-over-time.md).
- **M9c.** Cluster the coffees by keywords and possibly other metrics; try
  text embeddings alongside, to compare.
  - [x] Flavour families from tasting-note keywords: a narrative notebook,
    `notebooks/flavour_clusters.py`, with the tested pieces in
    `src/coffee_review/analysis/flavour.py` (see
    [the explainer](explainers/flavour-clusters.md)).
  - [x] The same with text embeddings, compared with the keyword families:
    `notebooks/flavour_embeddings.py`, with the embedding step in
    `src/coffee_review/analysis/embeddings.py` (see
    [the explainer](explainers/flavour-embeddings.md)).
  - [x] Findings from both readings written up:
    [flavour families](findings/flavour-families.md).
- **M9d.** Statistics: has price risen over time, does it differ between
  origin countries, which metrics or keywords go with higher prices.
  - [x] Which origins, features and tasting-note words carry a price
    premium, like for like: `notebooks/price_statistics.py`, with the tested
    pieces in `src/coffee_review/analysis/price_stats.py` (see
    [the explainer](explainers/price-statistics.md)). Findings written up:
    [price premiums](findings/price-premiums.md).
  - [x] Robustness checks (2026-12-16): `notebooks/price_robustness.py`,
    with the refits in `src/coffee_review/analysis/price_robustness.py`.
    The like-for-like index shows no clear rise under any check; Geisha's
    premium holds (+50% to +60%); Hawaii's falls to +53% within roasters;
    pack size is a curve; the tasting words add nothing even by ridge.
    Added to both price findings pages.
- **M9e.** Analyses suggested by the robustness review (2026-12-16).
  - [ ] Did ratings inflate, or did coffee improve? Compare the same
    roasters' ratings over time, and repeat reviews of the same farm or
    lot. If ratings rose within the same coffees, reviewers grew more
    generous, and the like-for-like price index shouldn't hold rating
    fixed (it moves the 2026 index from 91 to 98).
  - [ ] A value map: who sells above or below their quality? Each
    roaster's typical leftover price after the model, given rating, finds
    consistently cheap or dear roasters. Quantile regression gives a "best
    value at each score" line, which would suit the dashboard.
  - [ ] How much of a coffee's price is the roaster? A mixed model splits
    price variation into roaster, origin and coffee levels: does "who
    roasted it" matter more than "where it's from"?
  - [ ] The Geisha premium over time. As Geisha spread to more origins and
    roasters, did its premium shrink? A Geisha × year interaction tests
    this; the same test for anaerobic and experimental processes asks
    whether a novelty premium fades.
  - [ ] Do specialty prices follow the commodity market? The 2021–22 jump
    in the commodity coffee price is a natural test of how strongly
    reviewed coffees respond. Needs commodity price data from an outside
    source: ask before fetching it.
  - [ ] When tasting words caught on. Trace when words like "cocoa nib"
    and "juicy" appear, and whether they spread gradually or jump at a
    point in time. Bears on whether the writing changed or the coffees
    did.

Designed when reached.

- **M7.** Orchestration with Dagster: tried, not adopted (2026-12-10). Built
  in full on the `m7-dagster` branch, which stays on GitHub unmerged; the CLI
  stays the way the pipeline is run. See
  [ADR 0011](decisions/0011-not-adopting-dagster.md).

## Backlog

- Measure the right `--rate` from real runs and record it (ADR 0005 allows up to 10/s).
- Prices in review text: before 2009 the price field is `NA`, but 78 of 1,738 older pages give a dollar price in the review itself (`Twelve-ounce can $3.29, or $4.39 per pound`). Extracting them is parse/clean work, often with two prices per page. CPI already covers 1997 onwards.
- Revisit how origin regions are cleaned. Today `origin_growing_region` comes from a hand-kept table (`origin_regions.csv`, ~550 rows), and many of its rows rest on trade knowledge of which place lies in which region rather than on the text. Wanted: cleaning that groups region names from the text alone, without a large lookup table, with any trade-knowledge mapping left to a later enrichment step. Set aside so far (2026-11-29): grouping by each country's commonest names, and taking the most specific name that's common enough.
