# Findings: why coffee prices rose

What the price-over-time analysis (M9b) found. Written 2026-12-15 from the
notebook run on that day's data: 7,024 priced reviews from 983 roasters,
2010 to 2026. Every number here comes from the notebook, which recomputes
them on each run. If the data changes, the notebook is the authority, not
this page.

- Notebook: `notebooks/price_over_time.py`
  ([how it works](../explainers/price-over-time.md))
- Follow-up on origins, features and words:
  [price premiums](price-premiums.md)

Prices are real (inflation-adjusted to US CPI) prices per 100 g. Ranges
are 95% intervals with roaster-clustered errors. The index sets 2010 to
100.

## The bottom line

**The coffees Coffee Review tastes got dearer; coffee itself didn't.**
The median real price per 100 g rose 44% from 2010 to 2026. Hold fixed
what the coffee is (origin, roaster country, pack size, variety, process,
roast and rating) and the 2026 index is 91 (83 to 100): no clear change.
The rise is the mix. The reviews filled up with small bags of premium lots,
higher-rated coffees, Geishas and experimental processing.

## What we found

### 1. The median rose 44%, and the dear end rose furthest

The median price per 100 g went from $5.47 in 2010 to $7.87 in 2026. The
climb is fairly steady through the 2010s and flattens in the 2020s. By
2026 the 10th percentile is at 125, the median at 144 and the 90th
percentile at 237: the spread widened, and the top moved most.

### 2. Prices are heavily skewed, and the extremes are real coffees

Most coffees cost between a few dollars and $15 per 100 g, but the tail
runs to $2,028: competition and auction lots sold in 20 g packs. The mean
($11.65) sits far above the median ($6.85).

642 priced reviews (9%) are high outliers (above $20.06 per 100 g). They
are not data errors: 58% come in packs under 200 g, and 45% are Geishas.
They grew from 2% of priced reviews in 2010 to 12% in 2026. Without them
the median still rose 38%, so the rise isn't just a few extreme prices.
This is why the analysis works on log prices and medians, which extremes
can't drag around.

### 3. The mix changed a lot

From 2010 to 2026:

| Feature | 2010 | 2026 |
|---|---|---|
| Taiwanese roasters | 3% | 26% |
| Packs under 200 g | 0% | 18% |
| Geisha | 2% | 11% |
| Anaerobic process | 0% | 12% |
| Natural process | 14% | 32% |
| Mean rating | 90.9 | 94.0 |

Anaerobic fermentation first reaches 2% of priced reviews in 2019, and
"experimental" processing in 2020. That matches the specialty trade's
history, a sign the flags pick up the real thing.

### 4. Like for like, there is no clear rise

Adding the features one group at a time takes the 2026 index from 161
(year only, geometric mean) down to 91:

| Step | 2026 index | Change |
|---|---|---|
| Year only | 161 | |
| + origin | 142 | −20 |
| + roaster country | 138 | −4 |
| + pack size | 104 | −34 |
| + variety and process | 100 | −3 |
| + roast | 98 | −3 |
| + rating | 91 | −7 |

With every feature held fixed, the index is 91 (83 to 100), not
distinguishable from 2010. The two biggest drops come from pack size and
origin.

Three checks give the same answer:

- **Within roasters.** Compare each roaster only with itself (401 roasters
  reviewed in more than one year, 6,192 reviews): 97 (86 to 109). Roasters
  reviewed for years didn't raise their real prices for like-for-like
  coffee.
- **The median, not the mean.** Median regression with every feature held
  fixed gives 98 (89 to 109).
- **US-dollar prices only.** The index is 167 before controls and 96 with
  them, so currency conversion isn't behind the result.

### 5. Pack size explains most of the rise

Splitting the 26% rise in the typical (geometric-mean) price between
2010–13 and 2023–26, with rating in the model:

| Part | Share of the change |
|---|---|
| Pack size | 89% |
| Rating | 48% |
| Variety and process | 31% |
| Origin | 12% |
| Roast | 3% |
| Roaster country | −27% |
| Unexplained (same mix, different price) | −55% |

Shares add up to 100%; a negative share pulled the other way, so others
can pass 100%. The unexplained part is negative: for a fixed mix, coffee
got a little cheaper in real terms (−12%, or −7% without rating in the
model), and the mix more than accounts for the rise.

Pack size is partly a marker. Roasters sell their rarest lots in small
bags, so "explained by pack size" partly means "explained by premium lots
sold in small bags".

### 6. Taiwanese roasters aren't dearer once bag size is held fixed

Raw, Taiwanese roasters' coffee looks dearer per gram. Their median pack
is 227 g against 340 g for US roasters. With pack size and the rest held
fixed, the move toward Taiwanese roasters pulled the typical price *down*
(−6%). Their higher raw prices came from smaller bags.

## What it means for further analysis

- **Never compare raw prices across years or groups.** Pack size, origin
  and variety shift a lot, and they move price more than time does.
- **Use log prices and medians.** The tail of auction lots is real and
  growing, and it drags means around.
- **Pack size belongs in every price model,** read as a marker of the lot
  as well as a per-gram cost.
- The notebook's open questions are now answered in
  [the price premiums](price-premiums.md): a rating point is worth about
  +5%; no tasting-note keyword carries a premium once the features are
  held fixed; and Panama's premium without its Geishas is +11% (−9% to
  +36%), not clearly different from average.

## How robust this is

Written 2026-12-16 from `notebooks/price_robustness.py`, which refits the
like-for-like index with one choice changed at a time. The notebook
recomputes every number; if the data changes, it is the authority.

| Check | 2026 index (2010 = 100) | 95% interval |
|---|---|---|
| As published | 91 | 83 to 100 |
| Rating not held fixed | 98 | 88 to 109 |
| Within roaster | 97 | 86 to 109 |
| US-dollar prices only | 96 | 88 to 105 |
| Sample packs dropped | 92 | 84 to 101 |
| Without JBC Coffee Roasters | 89 | 81 to 97 |
| Without Kakalove Cafe | 90 | 82 to 99 |
| Without Paradise Roasters | 91 | 82 to 101 |

- **No check shows a clear rise.** "The rise is in which coffees were
  reviewed" holds whatever the choice.
- **Flat or slightly cheaper depends on the choice.** Six checks give no
  clear change; two (without JBC, without Kakalove) give a clear fall. The
  published interval ends at 100.1.
- **Rating moves the index most.** The average rating went from 90.9 in
  2010 to 94.0 in 2026. Holding rating fixed treats that rise as better
  coffee; if it is the reviewer's scale drifting, the index should be read
  without it (98). Which it is could be tested: are the same roasters' and
  farms' coffees rated higher over time?
- **Exchange rates don't drive it.** US-dollar prices alone give 96.
- **The raw line and the index are different statistics.** The raw line is
  the median price; the index is on the typical (geometric-mean) price.
  `quantile_index` gives a median-based index for a like-with-like
  comparison.

## Limits

- This is one reviewer's selection of coffees, not the market. It
  describes what Coffee Review tasted.
- Everything here is association, not cause. "Explained by pack size"
  means the change in pack sizes accounts for the change in price
  arithmetically, not that bags caused it.
- Rating is partly the reviewer's scale drifting upward. Without rating
  the unexplained part is −7% rather than −12%: the same sign, so the
  conclusion doesn't hang on rating.
- The process flags only see what titles and notes state, so they miss
  many coffees and understate process effects.
- Inflation is US CPI. For non-US roasters it is applied after conversion
  to dollars.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/price_over_time.py
uv run marimo edit notebooks/price_robustness.py
```
