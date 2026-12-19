# Roadmap

Built one stage at a time: a stage is finished when its "done when" is true,
and only then does the next start. Ideas that come up along the way go in the
[Backlog](#backlog). Why things are the way they are: [decisions/](decisions/).
The detail of each finished stage is in git history and its ADR.

## Done

| | Stage | Done when | Finished |
|---|---|---|---|
| M0 | Foundations: settings, CLI, tests, strict mypy, pre-commit, CI | `--help` works and every check passes locally and in CI | 2026-11-21 |
| M1 | Scraper ([ADR 0005](decisions/0005-scrape-speed.md), [0006](decisions/0006-sqlite-manifest-and-storage-boundary.md), [explainer](explainers/scrape-pipeline.md)) | A full scrape and a no-op rerun work; failures are retried next run | 2026-11-22: 9,440 reviews |
| M2 | Parser ([ADR 0007](decisions/0007-parse-text-type-later.md)) | Every fixture variant parses; the parse-failure rate is understood | 2026-11-22: 1 issue, explained |
| M3 | Clean ([ADR 0008](decisions/0008-clean-in-polars.md)) | The clean tables meet their contract; the transforms have property tests | 2026-11-22 |
| M4 | Economic data ([ADR 0009](decisions/0009-keep-raw-economic-responses.md)) | FX and CPI are up to date and a rerun costs no requests | 2026-11-23 |
| M5 | Roaster names ([explainer](explainers/roaster-names.md)) | Every merge has a reason; the review list is worked through | 2026-11-25: 1,696 spellings → 1,544 roasters |
| — | Origin growing regions (`transforms/clean/growing_regions.py`) | 85%+ of reviews with region text get a region, in every country with 150+ reviews | 2026-11-26 |
| M6 | Enrich: prices in real US dollars per 100 g ([ADR 0010](decisions/0010-enrich-in-polars.md)) | Every unconverted price has a reason; the conversion has hand-worked tests | 2026-11-29: 7,261 of 7,335 converted |
| M8 | Gold in dbt and a Quarto dashboard ([ADR 0012](decisions/0012-gold-in-dbt-and-a-quarto-dashboard.md), [explainer](explainers/dashboard.md)) | Gold builds with every dbt test passing; the dashboard is live | 2026-12-12 |
| M9a | Keywords with spaCy ([ADR 0013](decisions/0013-keywords-with-spacy.md)) | `review_keywords` is in gold and the Keywords page is live | 2026-12-13 |
| M10 | Dashboard additions: score trend, find a coffee, best value, roast, roasters, origins map, keywords and ratings, the Findings page | Every addition is live with tests passing | 2026-12-16 |
| M9b | Why did prices rise? ([findings](findings/price-over-time.md)) | Notebook and write-up | 2026-12-15 |
| M9c | Flavour families, by keywords and by embeddings ([findings](findings/flavour-families.md)) | Notebooks and write-up | 2026-12-14 |
| M9d | Price premiums and their robustness ([findings](findings/price-premiums.md)) | Notebooks and write-up | 2026-12-16 |

Tried, not adopted: **M7**, orchestration with Dagster (2026-12-10). It's on
the unmerged `m7-dagster` branch; the CLI stays the way the pipeline is run
([ADR 0011](decisions/0011-not-adopting-dagster.md)).

## Now: M9e, analyses suggested by the robustness review

Each one is a narrative notebook with its tested pieces in
`src/coffee_review/analysis/`, and a findings write-up.

- [x] A value map: which coffees cost more, or less, than typical for their
  rating and bag size, and for their origin ([findings](findings/value-map.md)).
  A rating-inflation analysis was on this list and was dropped (2026-12-16).
- [x] The Geisha premium over time: it shrank mostly because the label
  spread; the one kind that faded is the one the market moved to. The same
  check for anaerobic and experimental processes
  ([findings](findings/geisha-premium.md)).
- [ ] How much of a coffee's price is the roaster? A mixed model splits price
  variation into roaster, origin and coffee levels.
- [ ] When tasting words caught on: do words like "cocoa nib" and "juicy"
  spread gradually or jump? Bears on whether the writing changed or the
  coffees did.
- [ ] Do specialty prices follow the commodity market? The 2021–22 jump in the
  commodity price is a natural test. Needs outside price data: ask before
  fetching it.

## Backlog

- Measure the right `--rate` from real runs and record it (ADR 0005 allows up to 10/s).
- Cold brew priced per can: three nitro cold brews ("$3.49/12 ounces") are
  read as 12 oz of beans, so they show as the cheapest coffees for their
  rating in the value map. Read "ounces" on a cold-brew review as fluid
  ounces, or leave it unpriced.
- Prices the clean stage leaves alone, listed in its report: about 30
  multipack prices (`six 8-ounce cans`) that could be multiplied out, and
  typos with more than one reading (`$19..75/12 ounces`).
- Prices in review text: before 2009 the price field is `NA`, but 78 of 1,738
  older pages give a price in the review itself (`Twelve-ounce can $3.29, or
  $4.39 per pound`). Parse/clean work, often two prices a page.
- Revisit how origin regions are cleaned. `origin_growing_region` comes from a
  hand-kept table (`origin_regions.csv`, ~550 rows), many of whose rows rest
  on trade knowledge rather than the text. Wanted: grouping region names from
  the text alone, with any trade-knowledge mapping left to enrichment. Set
  aside so far (2026-11-29): each country's commonest names, and the most
  specific name that's common enough.
