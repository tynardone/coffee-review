# Findings: what does the Geisha name still buy?

What the Geisha-premium analysis (M9e) found, from the notebook run on
2026-12-19: 7,024 priced reviews, 2010 to 2026, of which 629 are Geishas.
The notebook recomputes every number; if the data changes, it is the
authority, not this page.

- Notebook: `notebooks/geisha_premium.py`
  ([how it works](../explainers/price-statistics.md#geisha-premium-over-time))

A Geisha is a coffee whose title or notes name the variety ("Geisha" or
"Gesha"), wherever it grew. Premiums are against a like-for-like
non-Geisha: the same year, origin, roaster country, bag size, process,
roast and rating (the price analysis' model M). "+50%" means 50% dearer.
Ranges are 95% intervals.

## The bottom line

**The Geisha premium shrank mostly because the label spread, and the one
kind that faded is the kind the market moved to.** Built from its kinds,
the average Geisha premium halved between 2010–15 and 2023–26 (+100% to
+49%). Most of that is a change in *which* Geishas get sold: Panama's share
fell from 73% to 15%, and Geishas from other origins roasted in Taiwan rose
from 2% to 43%. Panama's own Geishas cost +207% over a like-for-like Panama
today, against +131% in 2010–15 (the intervals overlap, so call it no fade,
not a rise). The Geishas from elsewhere roasted in Taiwan did fade: +129% in
2010–19, +12% now. How much of the fall is "mix" depends on which period's
mix is held fixed, because that fading kind barely existed in 2010–15
(see *Mix or fading?*).

Geishas also score higher, and that cup premium held once the rating
scale's drift is taken out. Most of the price premium is beyond what the
score explains: the name has a price of its own.

## The headline, pooled

With one Geisha term for every kind, the premium was +63% (+39% to +91%) in
2010–15, +76% in 2016–19, +61% in 2020–22 and +43% (+29% to +58%) in
2023–26. As a straight line the Geisha price ratio shrinks 15% a decade,
but the interval (−29% to +3%) reaches zero.

## Who sells Geishas

| Period | Panama | Elsewhere, Taiwan-roasted | Elsewhere, other roasters |
|---|---|---|---|
| 2010–15 | 73% | 2% | 24% |
| 2016–19 | 56% | 15% | 29% |
| 2020–22 | 32% | 20% | 48% |
| 2023–26 | 15% | 43% | 42% |

The commonest origins of 2023–26's Geishas: Colombia (75), Ethiopia (49),
Panama (44), Guatemala (25).

## The premium by kind

| Kind | Period | Geishas | Premium | 95% interval |
|---|---|---|---|---|
| Panama | 2010–15 | 66 | +131% | +83% to +191% |
| Panama | 2016–19 | 56 | +109% | +48% to +196% |
| Panama | 2020–22 | 44 | +143% | +84% to +221% |
| Panama | 2023–26 | 44 | +207% | +123% to +323% |
| Elsewhere, Taiwan-roasted | 2010–19 | 17 | +129% | +66% to +217% |
| Elsewhere, Taiwan-roasted | 2020–22 | 27 | +52% | +25% to +85% |
| Elsewhere, Taiwan-roasted | 2023–26 | 131 | +12% | −5% to +32% |
| Elsewhere, other roasters | 2010–15 | 22 | +28% | +5% to +57% |
| Elsewhere, other roasters | 2016–19 | 29 | +99% | +55% to +154% |
| Elsewhere, other roasters | 2020–22 | 65 | +52% | +36% to +70% |
| Elsewhere, other roasters | 2023–26 | 128 | +55% | +35% to +78% |

A kind's period with fewer than 15 Geishas merges with the next, so the
two Taiwan-roasted Geishas of 2010–15 join 2016–19's.

## Mix or fading?

Built from the kinds (each kind's premium weighted by its share of the
period's Geishas), the pooled premium went from +100% in 2010–15 to +49% in
2023–26: a change of −51 points (−97 to −11). Holding a mix fixed splits
that change in two, and which mix is held matters:

| Mix held fixed | From the mix | Within kinds |
|---|---|---|
| 2010–15's | −106 points (−168 to −55) | +54 (−12 to +115) |
| 2023–26's | −20 (−59 to +32) | −31 (−76 to +4) |
| The mean of the two | −56 (−90 to −21) | +5 (−35 to +38) |

On the average mix the fall is the mix. Holding 2023–26's mix makes the
fading within kinds the larger part, because the kind that faded (Geishas
from elsewhere roasted in Taiwan) was 2% of 2010–15's Geishas and 43% of
2023–26's: the early mix barely sees its fade, the late mix counts it in
full.

**Why +100% and not +63%.** The pooled model of the headline lets Panama's
origin term absorb part of its Geishas' premium (most Panamas are
Geishas). Built from the kinds, Panama's baseline is its non-Geishas only.

## Within roaster

Comparing a Geisha only with the same roaster's other coffees (36 to 72
roasters sell both, depending on the period), 7 of 11 premiums are lower
than in the base model. The roasters that sell Geishas are somewhat dear
for everything, but the pattern by kind doesn't change.

## Price beside the cup

| Kind | Period | Cup gap (points) | Cup gap (percentile) | Price premium, total | Beyond the score |
|---|---|---|---|---|---|
| Panama | 2010–15 | +1.8 | +24 | +151% | +131% |
| Panama | 2023–26 | +1.5 | +25 | +227% | +207% |
| Elsewhere, Taiwan-roasted | 2010–19 | +0.6 | +9 | +134% | +129% |
| Elsewhere, Taiwan-roasted | 2023–26 | +0.7 | +15 | +15% | +12% |
| Elsewhere, other roasters | 2010–15 | +2.0 | +21 | +40% | +28% |
| Elsewhere, other roasters | 2023–26 | +1.3 | +23 | +64% | +55% |

In rating points, Panama's and the other roasters' lead over like-for-like
coffees shrank (the Taiwan-roasted kind's rose slightly). But the scale
bunched up (the middle 80% of ratings ran 89–94 in 2010–15 and 91–95
in 2023–26), and as a percentile within the year the lead held. The cup
premium is fitted on year, origin, roaster country, roast and the other
variety and process flags. Holding the score fixed keeps 81% to 95% of each
kind's latest price premium, measured on the log scale.

## How sure

Each kind's latest premium under seven specifications (base; without
rating; rating as a curve and bag size in bands; within roaster; median
regression; Panama against all of Central America's other coffees; without
the 73 Ethiopian "Gesha" coffees):

| Kind, 2023–26 | Lowest | Highest |
|---|---|---|
| Panama | +199% | +272% |
| Elsewhere, Taiwan-roasted | +9% | +24% |
| Elsewhere, other roasters | +38% | +64% |

In every specification Panama's premium is the largest and the
Taiwan-roasted Geishas from elsewhere have the smallest. Leaving out the
Taiwanese roasters, the pooled premium still falls (+69% to +48%), because
there too Panama's share of the Geishas fell (73% to 12%).

## Other novelties

| Process | Period | Premium | 95% interval |
|---|---|---|---|
| Anaerobic | 2016–22 | +16% | +4% to +28% |
| Anaerobic | 2023–26 | +9% | +2% to +17% |
| Experimental | 2010–22 | +0% | −13% to +16% |
| Experimental | 2023–26 | +18% | +8% to +29% |

Both are small next to Geisha's, and neither changes clearly between
periods.

## Limits

- **Coffee Review's selection,** at the prices roasters reported, not the
  market.
- **The label as marketed.** A coffee counts as Geisha when its title or
  notes say so.
- **Not causal.** A premium is a difference between like-for-like coffees.
- **Taiwanese prices** are home-market prices converted to US dollars.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/geisha_premium.py
```
