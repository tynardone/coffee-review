# Findings: what carries a price premium

What the price-statistics analysis (M9d) found, from the notebooks run on
2026-12-15 and 2026-12-16: 7,024 priced reviews from 983 roasters, 2010 to
2026. The notebooks recompute every number; if the data changes, they are the
authority, not this page.

- Notebooks: `notebooks/price_statistics.py`, `notebooks/price_robustness.py`
  ([how they work](../explainers/price-statistics.md))

Premiums are like for like: they hold fixed the year, origin, roaster
country, pack size, variety and process, roast and rating, except the one
being measured. Prices are real prices per 100 g; ranges are 95% intervals
with errors clustered by roaster.

## The bottom line

**Price follows what can be measured: origin, variety, process, pack size and
rating. The tasting words add nothing on top.**

- Four origins (Hawaii, Taiwan, Yemen, Panama) and the Geisha variety carry
  premiums of +50% or more. Panama's is really a premium for its Geishas.
- Raw price gaps between origins are about twice the like-for-like ones,
  mostly because the dear origins come in small bags.
- Each rating point is worth about +5%.
- No tasting-note keyword carries a premium that survives the correction,
  and adding them makes predictions for unseen roasters worse.

## Origins

Origin matters (Wald test: 272 on 25 degrees of freedom, p < 0.001). Against
the average named origin:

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
| Brazil | −16% | −22% to −9% | 109 |

Five origins carry a premium that survives the correction and 13 a discount.
Most sit below "average" because the four dear origins pull it up: read the
table as an order. Within roasters, every origin keeps its sign, but Ecuador
falls to +9% and no longer clears the correction.

**What's behind the premiums.** Adding the controls one group at a time:

| Origin | Year only | + rating | + pack size | + roaster country, roast | + variety, process |
|---|---|---|---|---|---|
| Panama | +197% | +164% | +97% | +93% | +53% |
| Taiwan | +171% | +170% | +77% | +91% | +80% |
| Hawaii | +158% | +146% | +94% | +84% | +87% |
| Yemen | +109% | +96% | +52% | +45% | +59% |
| Kenya | −12% | −18% | −13% | −11% | −10% |

- **Pack size is the biggest confounder.** The dear origins come in small
  bags (median 115 g for Taiwan, 227 g for the others, 340 g overall).
- **Variety matters for Panama only.** 73% of its reviews are Geishas.
  Without its Geishas, Panama's 79 other coffees are +11% (−9% to +36%): an
  ordinary origin.
- **Hawaii, Taiwan and Yemen are dear in their own right.** For Taiwan,
  origin and roaster country can't be told apart (93% are roasted there).

## Features

| Feature | Premium | 95% interval |
|---|---|---|
| One rating point | +5.0% | +3.5% to +6.5% |
| Doubling the pack size (per 100 g) | −40% | −45% to −34% |
| Sample-size pack | +90% | +43% to +153% |
| Geisha | +53% | +42% to +65% |
| Experimental process | +14% | +4% to +23% |
| Anaerobic process | +12% | +6% to +19% |
| Another rare variety | +10% | +6% to +14% |

Natural, washed and honey process, roast level and roaster country carry no
premium that survives the correction.

## Tasting words

Of 319 keywords (each in 50+ priced reviews), none survives the correction;
29 reach p < 0.05 where chance gives about 16. Holding only the year fixed,
132 do: the words follow price only because they mark origins, varieties and
high scores. Held out by roaster, the model explains 58% of price variation,
and 55% with all the keywords added (worse in every fold). So the cocoa nib ·
juicy · bright family's high price ([flavour findings](flavour-families.md))
comes from what it goes with, not the words.

## How robust these are

| Check | Geisha | Hawaii | Taiwan | Yemen | Panama |
|---|---|---|---|---|---|
| As published | +53% | +87% | +80% | +59% | +53% |
| Rating not held fixed | +60% | +91% | +74% | +68% | +60% |
| Within roaster | +50% | +53% | +70% | +51% | +52% |
| US-dollar prices only | +54% | +78% | (4 reviews) | +49% | +46% |
| Sample packs dropped | +54% | +89% | +87% | +60% | +51% |
| Without the biggest roaster (JBC) | +55% | +85% | +80% | +63% | +50% |

- **Geisha's premium is robust:** +50% to +60% under every check.
- **Hawaii's size is not.** Within roasters it falls to +53%: 29 of its 49
  sellers sell almost nothing else, so its premium is partly its specialists'
  prices.
- **Pack size is a curve.** Against 300–400 g bags: +108% for 100–200 g,
  +31% for 200–300 g, −4% for 400–600 g, −30% for 600 g and over. "Doubling:
  −40%" fits small bags and overstates the saving on big ones.
- **Rating is a gentle curve** (+5.1% a point at 88, +7.3% at 96), and median
  regression gives effects close to the published ones.
- **The words still add nothing** by ridge regression (held-out R² 57.7%
  without, 56.3% with).

## Limits

- Associations, not causes.
- Notes are written alongside the score, so keyword premiums are measured on
  top of rating.
- List prices in the roaster's currency, converted: exchange rates add
  noise. 2010 on only.
- Only keywords in 50+ priced reviews are tested; rare words would be missed.
- The average origin depends on which countries pass the 30-review bar.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/price_statistics.py
uv run marimo edit notebooks/price_robustness.py
```
