# Why did coffee prices rise? The price-over-time analysis

A walkthrough of the M9b analysis: what it asks, how it's built, and how to
open it. Every number is computed in the notebook from the gold tables; what
they add up to is written up in [the findings](../findings/price-over-time.md).

## The short version

```
data/gold/coffee.duckdb
  → coffee_review.analysis      (tested: which reviews, features, models)
  → notebooks/price_over_time.py (the story: charts, prose, reasoning)
```

Open it with:

```bash
uv run marimo edit notebooks/price_over_time.py
```

It reads gold from `data/gold/coffee.duckdb`, or from
`COFFEE_REVIEW_GOLD_PATH` if set, so run `coffee-review gold` first.

## The question

After inflation, the median price per 100 g of reviewed coffee rose
substantially between 2010 and today. Over the same years the coffees being
reviewed changed: more Taiwanese roasters, more Geisha and experimental
processing, smaller bags, higher ratings. The analysis asks whether
like-for-like coffee got dearer, or whether the mix changed, and how much
each part explains.

## The methods

- **Log price.** Prices are heavily skewed; their logs are close to
  symmetric, and effects on price are proportional.
- **A hedonic price index.** A regression of log price on year dummies plus
  features; each year's effect, turned back with `exp`, is the price of a
  fixed mix, indexed to 2010 = 100. Standard errors are clustered by
  roaster.
- **Roaster fixed effects.** The same index with a dummy per roaster, so
  prices are compared only within each roaster.
- **Oaxaca–Blinder decomposition.** Splits the change in mean log price
  between 2010–13 and 2023–26 into "the mix changed" (per group of
  features) and "the same mix got dearer". Reference coefficients come from a
  pooled regression with a period dummy (the Jann / Fortin variant).
- **Checks.** The index on US-dollar prices only (currency), and the 10th,
  50th and 90th percentiles by year (is the spread widening?).
- **Outliers.** Tukey's fences on log price flag the very dear end (tiny
  packs of auction lots); the median and mean are compared with and
  without them.
- **Median regression.** The like-for-like index for the median itself
  (quantile regression at the 50th percentile), with intervals from a
  roaster cluster bootstrap.

## How it's built

| Piece | What it does |
|---|---|
| `analysis/flags.py` | Variety and process flags (Geisha, natural, anaerobic, …) from titles and notes-field keywords, using the terms in `analysis/lookups/price_flags.csv`. Tasting notes are never used: there "honey" and "natural" describe flavour. |
| `analysis/price_trend.py` | `load_priced` (priced reviews from 2010, with notes keywords), `model_table` (log price, pooled origins and roaster countries, pack features, flags), `year_index`, `quantile_index` (median regression), and `oaxaca`. |
| `notebooks/price_over_time.py` | Eleven sections, each written as why we're looking → method → the evidence → what it shows → what that justifies next. |

The module is tested on small hand-made tables whose answers are worked out
by hand (`tests/analysis/`). The notebook isn't linted or typed; its check is
that it runs top to bottom against real gold.

To add a term to a flag, add a row to `price_flags.csv` (`flag, term,
exclude`); the notebook's flag check shows a few matching titles per flag,
so a term that over-matches is easy to spot.

## Privacy

The notebook shows aggregates, titles and roaster names only, never review
text. marimo keeps its computed outputs in `notebooks/__marimo__/`, which git
ignores, so the committed notebook is code and prose.
