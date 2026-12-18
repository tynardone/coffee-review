# Findings: why coffee prices rose

What the price-over-time analysis (M9b) found, from the notebooks run on
2026-12-15 and 2026-12-16: 7,024 priced reviews from 983 roasters, 2010 to
2026. The notebooks recompute every number; if the data changes, they are the
authority, not this page.

- Notebooks: `notebooks/price_over_time.py`, `notebooks/price_robustness.py`
  ([how they work](../explainers/price-over-time.md))
- Follow-up on origins, features and words: [price premiums](price-premiums.md)

Prices are real prices per 100 g (US CPI). The index sets 2010 to 100; ranges
are 95% intervals with errors clustered by roaster.

## The bottom line

**The coffees Coffee Review tastes got dearer; coffee itself didn't.** The
median real price per 100 g rose 44% from 2010 to 2026 ($5.47 to $7.87). Hold
fixed what the coffee is (origin, roaster country, pack size, variety,
process, roast and rating) and the 2026 index is 91 (83 to 100): no clear
change. The rise is the mix: small bags of premium lots, higher-rated
coffees, Geishas and experimental processing.

## The mix changed

| Feature | 2010 | 2026 |
|---|---|---|
| Taiwanese roasters | 3% | 26% |
| Packs under 200 g | 0% | 18% |
| Geisha | 2% | 11% |
| Anaerobic process | 0% | 12% |
| Natural process | 14% | 32% |
| Mean rating | 90.9 | 94.0 |

The dear end rose furthest, and the tail is real: 9% of priced reviews are
above $20 per 100 g (competition and auction lots, often in 20 g packs),
up from 2% in 2010 to 12% in 2026. Without them the median still rose 38%.
That's why the analysis uses log prices and medians.

## Like for like, no clear rise

Adding the features one group at a time:

| Step | 2026 index |
|---|---|
| Year only | 161 |
| + origin | 142 |
| + roaster country | 138 |
| + pack size | 104 |
| + variety and process | 100 |
| + roast | 98 |
| + rating | 91 |

Pack size and origin take out the most. Splitting the 26% rise in the typical
price between 2010–13 and 2023–26, pack size accounts for most of it. For a
fixed mix, coffee got a little cheaper in real terms (−12%, or −7% without
rating). Pack size is partly a marker: roasters sell their rarest lots in
small bags. Taiwanese roasters' higher raw prices come from smaller bags too.

## How robust this is

| Check | 2026 index | 95% interval |
|---|---|---|
| As published | 91 | 83 to 100 |
| Rating not held fixed | 98 | 88 to 109 |
| Within roaster | 97 | 86 to 109 |
| US-dollar prices only | 96 | 88 to 105 |
| Median regression | 98 | 89 to 109 |
| Sample packs dropped | 92 | 84 to 101 |
| Without JBC Coffee Roasters | 89 | 81 to 97 |
| Without Kakalove Cafe | 90 | 82 to 99 |

- **No check shows a clear rise.** Flat or slightly cheaper depends on the
  choice.
- **Rating moves the index most.** Holding it fixed treats the rise in
  ratings as better coffee; if it's the reviewer's scale drifting, read the
  index without it (98).
- **The raw line and the index are different statistics:** the median
  price against the typical (geometric-mean) price.

## What it means

- Never compare raw prices across years or groups: pack size, origin and
  variety move price more than time does.
- Use log prices and medians.
- Pack size belongs in every price model, read as a marker of the lot as
  well as a per-gram cost.

## Limits

- One reviewer's selection, not the market; associations, not causes.
- The process flags only see what titles and notes state.
- Inflation is US CPI, applied after conversion for non-US roasters.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/price_over_time.py
uv run marimo edit notebooks/price_robustness.py
```
