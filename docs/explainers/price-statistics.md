# What carries a price premium? The price-statistics analysis

A walkthrough of the price-statistics analysis: what it asks, how it's built, and how to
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

The parts whose mistakes would become findings (the fits, the premiums, the
corrections) are in `src/coffee_review/analysis/price_stats.py`; the
notebook calls them, draws the charts and writes the prose.
`tests/analysis/test_price_stats.py` checks them on planted data whose
premiums are known: a +20% origin, a +3% rating slope, a word that adds 15%,
a word that only marks an origin, a duplicated word.

## Robustness checks

`notebooks/price_robustness.py` changes one choice of M at a time and reports
the headline numbers again (the last year's index, Geisha's premium, the
dearest origins):

- rating not held fixed; within roaster; US-dollar prices only; sample packs
  dropped; without each of the biggest roasters;
- a squared term, to test whether pack size and rating are straight lines,
  and pack size as a dummy per size band, so it can take any shape;
- an origin's premium without each of its biggest sellers in turn;
- the held-out keyword test by ridge regression, so many columns can't lose
  by overfitting alone;
- median regression beside OLS.

The refits are in `price_robustness.py`, tested on planted data in
`tests/analysis/test_price_robustness.py`.

## Value map

`notebooks/value_map.py` asks which coffees cost more, or less, than typical
([findings](../findings/value-map.md)). It isn't model M: "typical" is a
median regression of log real price per 100 g on rating and its square and a
dummy per pack-size band (with sample vials under 30 g apart from small
bags), plus origin dummies in the second view. No year terms: prices are
already real. A coffee's distance from typical is `price / typical − 1`.
The fits are in `value_map.py`, tested in `tests/analysis/test_value_map.py`
on coffees priced exactly by origin, rating and pack.

## Geisha premium over time

`notebooks/geisha_premium.py` asks what the Geisha name still buys, in price
and in the cup ([findings](../findings/geisha-premium.md)). It is model M
with the Geisha flag taken out of the controls and one indicator per
*cell* added: a kind of Geisha (Panama; grown elsewhere and roasted in
Taiwan; grown elsewhere and roasted elsewhere) in a period (2010–15,
2016–19, 2020–22, 2023–26; later years join the last). A cell with fewer
than 15 Geishas merges with the next period.

- **Mix or fading:** each period's pooled premium is
  `exp(Σ share × b) − 1` over the kinds; holding fixed shares gives the
  fixed-mix premium. The change since 2010–15 splits exactly into *within
  kinds* (how the fixed-mix premium moved) and *mix* (the rest). The split
  isn't unique, so it is reported holding the first period's shares, the
  last period's, and their mean. Intervals come from 500 resamples of whole
  roasters.
- **The cup:** the rating's percentile within its year, on year, origin,
  roaster country, roast and the other flags, plus the cells. Percentiles,
  because the rating scale drifted.
- **Specifications:** without rating, rating curve and pack bands, within
  roaster, median regression, Panama against Central America, without the
  Ethiopian "Gesha" coffees.
- **Other novelties:** the same pooled model for the anaerobic and
  experimental flags.

The fits are in `geisha.py`, tested in `tests/analysis/test_geisha.py` on
planted coffees whose premiums, mixes and score gaps are known: a pure mix
shift must come out as all mix, a pure fade as all within.

## Privacy

The notebook and the findings show keywords, aggregates, titles and roaster
names only. Review text is read to find keywords upstream, and it never
appears here.
