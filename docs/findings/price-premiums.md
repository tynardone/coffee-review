# Findings: what carries a price premium

What the price-statistics analysis (M9d) found. Written 2026-12-15 from the
notebook run on that day's data: 7,024 priced reviews from 983 roasters,
2010 to 2026. Every number here comes from the notebook, which recomputes
them on each run. If the data changes, the notebook is the authority, not
this page.

- Notebook: `notebooks/price_statistics.py`
  ([how it works](../explainers/price-statistics.md))

All premiums are like for like. They hold fixed the year, origin, roaster
country, pack size, sample packs, variety and process flags, roast level
and rating, unless a feature is the one being measured. Prices are real
(inflation-adjusted) prices per 100 g. Ranges are 95% intervals with
roaster-clustered errors.

## The bottom line

**Price follows what can be measured: origin, variety, process, pack size
and rating. The tasting words add nothing on top.** Four origins (Hawaii,
Taiwan, Yemen, Panama) and the Geisha variety carry premiums of +50% or
more; Panama's is really a premium for its Geishas. Raw price gaps
between origins are about twice the like-for-like ones, mostly because the
dear origins come in small bags. Each rating point is worth about +5%.
Once those are held fixed, no
tasting-note keyword carries a premium that survives the correction.
Adding all the keywords makes price predictions for unseen roasters worse,
not better.

## What we found

### 1. Like for like, prices haven't clearly risen

The median real price per 100 g rose 44% from 2010 to 2026. With all of
M's features held fixed, the 2026 index is −9% (−17.4% to +0.1%). The
rise comes from which coffees were reviewed, not from the same coffee
costing more. This agrees with
[the price-over-time findings](price-over-time.md).

### 2. Origin matters, and four origins are far dearer

A Wald test that origin doesn't matter is rejected: 272 on 25 degrees of
freedom, p < 0.001. Against the average named origin:

| Origin | Premium | 95% interval | Reviews |
|---|---|---|---|
| Hawaii | +87% | +54% to +126% | 297 |
| Taiwan | +80% | +42% to +127% | 69 |
| Yemen | +59% | +37% to +84% | 44 |
| Panama | +53% | +37% to +71% | 289 |
| Ecuador | +17% | +3% to +34% | 74 |
| Colombia | −3% | −7% to +2% | 824 |
| Kenya | −10% | −14% to −6% | 605 |
| Ethiopia | −12% | −16% to −8% | 1,500 |
| Indonesia | −13% | −17% to −9% | 271 |
| Papua New Guinea | −16% | −20% to −11% | 49 |
| Brazil | −16% | −22% to −9% | 109 |

Five named origins carry a premium that survives the correction, and 13
carry a discount. Colombia, Thailand, Tanzania, Bolivia, Mexico and
Nicaragua are not distinguishable from the average.

Most countries sit below "average", because the four dear origins pull the
plain average up. Read the table as an order: Kenya, Ethiopia and most
of Central America sit within about 10% of each other and of Colombia.

**It isn't just which roasters sell them.** Compare origins within the same
roaster: all 26 origin levels keep their sign. The four dear origins stay
+50% to +70%. Only 453 of the 983 roasters sell more than one origin, so
only they inform that comparison.

One finding doesn't survive it: Ecuador falls from +17% to +9%, and no
longer clears the correction. Its premium may be more about which roasters
sell it than about the coffee.

### 3. What's behind the origin premiums

Refit the origin premiums with the controls added one group at a time, and
the raw gaps shrink a lot. Against the average origin:

| Origin | Year only | + rating | + pack size | + roaster country, roast | + variety, process |
|---|---|---|---|---|---|
| Panama | +197% | +164% | +97% | +93% | +53% |
| Taiwan | +171% | +170% | +77% | +91% | +80% |
| Hawaii | +158% | +146% | +94% | +84% | +87% |
| Yemen | +109% | +96% | +52% | +45% | +59% |
| Colombia | +6% | +5% | +5% | +2% | −3% |
| Kenya | −12% | −18% | −13% | −11% | −10% |
| Ethiopia | −16% | −19% | −16% | −15% | −12% |

- **Pack size is the biggest confounder.** The dear origins are sold in
  small bags (median 115 g for Taiwan and 227 g for Hawaii, Panama and
  Yemen, against 340 g overall), and small bags cost more per gram.
  Holding pack size fixed roughly halves each dear origin's raw premium.
- **Variety and process matter for Panama only.** 73% of Panama's reviews
  are Geishas, and its premium falls from +93% to +53% when variety and
  process are held fixed. The other origins barely move at that step.
- **Panama's premium is really a premium for its Geishas.** Panama stays
  +53% even with the Geisha flag held fixed, so Panamanian Geishas cost
  more than Geishas from elsewhere (Panama has a third of the 629 Geisha
  reviews). Leave Geishas out, and its 79 other coffees are +11% (−9% to
  +36%), not clearly different from average.
- **Hawaii, Taiwan and Yemen are dear in their own right.** Their premiums
  don't come from variety or process. For Taiwan, 93% of the coffees are
  also roasted in Taiwan, so origin and roaster country can't be told
  apart.
- **The cheaper origins hardly move.** Kenya, Ethiopia and Central America
  stay 10–15% below average whatever is held fixed.

### 4. What the measurable features are worth

| Feature | Premium | 95% interval |
|---|---|---|
| One rating point | +5.0% | +3.5% to +6.5% |
| Doubling the pack size (per 100 g) | −40% | −45% to −34% |
| Sample-size pack | +90% | +43% to +153% |
| Geisha | +53% | +42% to +65% |
| Experimental process | +14% | +4% to +23% |
| Anaerobic process | +12% | +6% to +19% |
| Another rare variety | +10% | +6% to +14% |

Each of these survives the correction across the 18 features. Natural,
washed and honey process, roast level and roaster country do not. A
Taiwanese roaster's coffee is not dearer once its origins, varieties and
pack sizes are held fixed (−14%, −27% to +1%).

### 5. No tasting-note word carries a premium of its own

Of the 319 keywords tested (each in 50 or more priced reviews), none
survives the correction. Before the correction, 29 reach p < 0.05, where
chance alone would give about 16. That is a little more than chance, but
no single word stands out. The nearest misses are *spice* (+7%) and
*lychee* (+10%), both at a corrected p of 0.10.

The words do follow price. Hold only the year fixed, and 132 keywords carry
a premium or discount that survives the correction (65 premiums, 67
discounts). That signal is carried by origin,
variety and rating: a word that marks a Panama Geisha or a high score is
priced as the origin, the variety or the score.

All at once, 27 of the 319 keywords have an interval that excludes zero,
where chance would give about 16. None is *solid* (significant one at a
time and in the joint model).

### 6. The words make predictions worse

Held out by roaster, M explains 58% of the variation in price. With all
319 keywords it explains 55%, worse in each of the five folds. The extra
columns fit the training roasters' quirks, and the quirks don't carry over.

## What it means for further analysis

- **Price models should use origin, variety, process, pack size and rating,
  and leave out the keywords.** Keyword columns cost accuracy on unseen
  roasters.
- **The flavour families' price gap is not about flavour.** The cocoa nib ·
  juicy · bright family is priced highest
  ([flavour findings](flavour-families.md)), but the family's words carry no
  premium of their own. Its price comes from the origins, varieties and
  scores it goes with.
- **Quote Panama's premium as a Geisha premium.** Without its Geishas,
  Panama is an ordinary origin. Hawaii, Taiwan and Yemen are the origins
  that are dear on their own.
- **Compare origins at the same pack size.** Raw price gaps between
  origins are about twice the like-for-like ones, mostly because of bag
  size.
- **Origin premiums can be quoted with their intervals.** The large ones
  hold up within roasters; Ecuador's doesn't.

## How robust these are

Written 2026-12-16 from `notebooks/price_robustness.py`, which refits the
base model with one choice changed at a time. The notebook recomputes every
number; if the data changes, it is the authority.

| Check | Geisha | Hawaii | Taiwan | Yemen | Panama |
|---|---|---|---|---|---|
| As published | +53% | +87% | +80% | +59% | +53% |
| Rating not held fixed | +60% | +91% | +74% | +68% | +60% |
| Within roaster | +50% | +53% | +70% | +51% | +52% |
| US-dollar prices only | +54% | +78% | (4 reviews) | +49% | +46% |
| Sample packs dropped | +54% | +89% | +87% | +60% | +51% |
| Without the biggest roaster (JBC) | +55% | +85% | +80% | +63% | +50% |

- **Geisha's premium is robust:** +50% to +60% under every check.
- **Hawaii's size is not.** Within roasters it falls from +87% to +53%.
  29 of the 49 roasters that sell Hawaiian coffee sell almost nothing else,
  with 182 of its 297 reviews, so its premium is partly its specialist
  roasters' prices. Dropping any one of its four biggest sellers moves it
  between +70% and +94%. Hawaii is clearly dear; how dear depends on that
  choice.
- **Holding rating fixed is a choice that matters.** Geishas rate higher,
  so part of their premium runs through the rating: +60% without it.
- **Pack size is a curve, not a straight line.** Against the commonest bag
  (300–400 g), the price per 100 g is +108% for 100–200 g, +31% for
  200–300 g, −4% for 400–600 g (not clear) and −30% for 600 g and over
  (46 reviews). The published "doubling the pack: −40%" fits the small
  bags and overstates the saving on big ones. The sample-pack premium rests
  on 41 reviews.
- **Rating is a gentle curve.** One more point is worth +5.1% at 88 and
  +7.3% at 96; the intervals overlap, so "+5% per point" is a fair summary.
- **The extremes don't drive the findings.** Median regression gives close
  effects (Geisha 0.42 against 0.43 on the log scale; rating 0.041 against
  0.049). Premiums apply to the typical (geometric-mean) price.
- **The tasting words still add nothing** when fitted by ridge regression,
  which can't lose by overfitting: held-out R² 57.7% without them, 56.3%
  with them (55.4% by least squares).

## Limits

- These are associations, not causes. A premium says what goes with a
  higher price, not what makes one.
- The notes are written alongside the score, so every keyword premium is
  measured on top of rating, not instead of it. Some of what a word says
  may already be in the score.
- Prices are list prices in the roaster's currency, converted and adjusted
  for inflation, so exchange rates add noise. Prices from 2010 on only.
- The keywords inherit the extraction's choices: a phrase split differently
  would count differently. Only keywords in at least 50 priced reviews are
  tested, so rare words with large premiums would be missed.
- The average origin is the plain average of named countries, so each
  premium's size depends on which countries pass the 30-review bar.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/price_statistics.py
uv run marimo edit notebooks/price_robustness.py
```
