# Why did coffee prices rise? The price-over-time analysis

A walkthrough of the M9b analysis: what it asks, how it's built, and how to
open it. The findings themselves live in the notebook, where every number is
computed from the gold tables.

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

## How it's built

| Piece | What it does |
|---|---|
| `analysis/flags.py` | Variety and process flags (Geisha, natural, anaerobic, …) from titles and notes-field keywords, using the terms in `analysis/lookups/price_flags.csv`. Tasting notes are never used: there "honey" and "natural" describe flavour. |
| `analysis/price_trend.py` | `load_priced` (priced reviews from 2010, with notes keywords), `model_table` (log price, pooled origins and roaster countries, pack features, flags), `year_index`, and `oaxaca`. |
| `notebooks/price_over_time.py` | Nine sections, each written as why we're looking → method → the evidence → what it shows → what that justifies next. |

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
