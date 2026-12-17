# What carries a price premium? The price-statistics analysis

A walkthrough of the M9d analysis: what it asks, how it's built, and how to
open it. The numbers live in the notebook, where every one is computed from
the gold tables. What they add up to is written up in
[the findings](../findings/price-premiums.md).

## The short version

```
data/gold/coffee.duckdb
  → coffee_review.analysis.price_stats (tested: premiums, tests, corrections)
  → notebooks/price_statistics.py       (the story: charts, prose, reasoning)
```

Open it with:

```bash
uv run marimo edit notebooks/price_statistics.py
```

It reads gold from `data/gold/coffee.duckdb`, or from
`COFFEE_REVIEW_GOLD_PATH` if set, so run `coffee-review gold` first.

## The question

[The price notebook](price-over-time.md) asked whether coffee got dearer.
This one asks which origins, measurable features and tasting-note words go
with a higher price, once everything else is held fixed, and by how much.
It is inference, not prediction: every premium comes with a margin of
error, and only premiums that survive a correction for testing many at once
are called findings.

## The methods

**One model throughout.** Call it M:

- **What it predicts:** the log of the inflation-adjusted price per 100 g.
- **What it holds fixed:** the review year (as dummies), origin, roaster
  country, pack size (log grams) and the sample flag, the variety and
  process flags, roast level and the rating. These are the price notebook's
  controls, built by its `model_table` and `design_matrix`.
- **How it's fitted:** OLS, with standard errors clustered by roaster.
  Coffees from one roaster are priced alike, so they don't count as
  independent evidence.

A coefficient b is reported as a premium of exp(b) − 1. Pack size is the
exception: it is reported as the premium for doubling the pack, 2^b − 1.

**Origins against the average origin.** A regression compares each origin
with one reference country, which is an arbitrary choice. Instead, each
origin is compared with the plain average of the named countries' effects.
`Other` (countries with fewer than 30 priced reviews) and
`Blend or unknown` are left out of that average, because they are pools,
not countries.

- **Margin of error:** each premium is a linear combination of
  coefficients, so its standard error comes from the clustered covariance
  (c′Vc).
- **Does origin matter at all?** A Wald test asks whether all origin
  coefficients are zero together.
- **Within-roaster check:** the same premiums with a dummy for each
  roaster. Only roasters that sell more than one origin can tell origins
  apart that way.
- **What's behind each premium:** the same premiums refitted with the
  controls added one group at a time (rating, then pack size, then roaster
  country and roast, then variety and process). How far a premium moves at
  each step shows which features explain it. The origin with the largest
  drop at the variety step is also refitted without its Geishas.

**Correcting for many tests.** About 26 origins, 18 features and 319
keywords are tested. At p < 0.05, about one test in twenty looks real by
chance alone. Each family is corrected with the Benjamini–Hochberg method,
which keeps the expected share of false findings at 5%. An origin also
needs the Wald test to reject.

**Keywords, three ways.** A keyword is tested if at least 50 priced reviews
have it and at least 50 don't.

1. **One at a time:** M plus that keyword, for each keyword, then the
   correction. The same fits with only year held fixed show how much of a
   word's price signal the controls already carry.
2. **All at once:** M plus every keyword, as a check. A keyword is *solid*
   if it survives the correction one at a time, keeps its sign here, and
   has a 95% interval here that excludes zero. Columns that earlier ones
   already explain are dropped, and reported as not estimable.
3. **Held out:** the roasters are split into five groups. Each group in
   turn is held out, M is fitted on the rest with and without the
   keywords, and R² is measured on the held-out roasters. The test needs
   no p-values.

## How it's built

`src/coffee_review/analysis/price_stats.py` holds the parts whose mistakes
would become findings:

- `fit_base`: M, with optional roaster dummies, extra columns or fewer
  controls;
- `origin_premiums` and `origin_test`;
- `metric_premiums`;
- `keyword_indicators`, `keyword_premiums`, `joint_keyword_premiums` and
  `solid_keywords`;
- `heldout_r2` and `roaster_folds`;
- `benjamini_hochberg`.

`tests/analysis/test_price_stats.py` checks each one on planted data whose
premiums are known: a +20% origin, a +3% rating slope, a word that adds
15%, a word that only marks an origin, a duplicated word, and so on.

The notebook calls these, draws the charts and writes the prose from the
results.

## Robustness checks

`notebooks/price_robustness.py` changes one choice of M at a time and
reports the headline numbers again. The refits live in
`src/coffee_review/analysis/price_robustness.py`:

- `robustness_table`: the last year's index, Geisha's premium and the
  dearest origins' premiums under each check: rating not held fixed, within
  roaster, US-dollar prices only, sample packs dropped, and without each of
  the biggest roasters.
- `curvature` and `slope_at`: a squared term added to M, to test whether
  pack size or rating is a straight line, and the slope at chosen points.
- `pack_bins`: the pack controls replaced by a dummy per size band, so the
  pack effect can take any shape.
- `origin_seller_jackknife`: an origin's premium without each of its
  biggest sellers in turn.
- `heldout_r2_ridge`: the held-out test refitted by ridge regression, which
  chooses its penalty on the training folds, so many keyword columns can't
  lose by overfitting alone.
- `median_regression_check`: M's coefficients by OLS and by median
  regression, side by side.

`tests/analysis/test_price_robustness.py` checks each one on planted data:
a rating drift that only shows when rating isn't held fixed, a planted
squared term, a straight-line slope that's the same everywhere, and noise
keywords that ridge doesn't reward.

## Value map

`notebooks/value_map.py` asks which coffees cost more, or less, than
typical ([findings](../findings/value-map.md)). It isn't model M: "typical"
is a median regression (QuantReg, q = 0.5) of log real price per 100 g on
rating and its square (centred) and a dummy per pack-size band, plus origin
dummies in the second view. No year terms: prices are already real. The
fits live in `src/coffee_review/analysis/value_map.py`:

- `value_map` / `value_from_table`: each coffee's typical price and its
  distance from it (`vs_rating`, `vs_origin`, as `price / typical − 1`),
  and the typical line for the commonest band. `None` when there are fewer
  than 500 priced reviews, too few distinct ratings, or a fit fails.
- `extremes`: the coffees furthest above and below typical.
- `origin_label`: "Other" reads "Other (pooled)".
- `pack_bands` (in `price_robustness`): the band labels and each pack's
  band, shared with `pack_bins`. The value map uses `BAND_EDGES`, which
  splits sample vials (under 30 g) from small bags.

`tests/analysis/test_value_map.py` plants coffees whose price is exactly
origin + rating + pack: a +50% mark-up is found in both views, pack size is
held fixed, an origin premium shows against rating but not against origin,
and a rare band gets its own typical price.

## Privacy

The notebook and the findings show keywords, aggregates, titles and roaster
names only. Review text is read to find keywords upstream, and it never
appears here.
