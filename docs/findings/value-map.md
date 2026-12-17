# Findings: which coffees cost more, or less, than typical

What the value-map analysis (M9e) found. Written 2026-12-17 from the
notebook run on that day's data: 7,024 priced reviews, 2010 to 2026. Every
number here comes from the notebook, which recomputes them on each run. If
the data changes, the notebook is the authority, not this page.

- Notebook: `notebooks/value_map.py`
  ([how it works](../explainers/price-statistics.md#value-map))

Each coffee is judged on its own, not by its roaster, in two views:

1. **Against rating:** dearer or cheaper than typical for a coffee of its
   rating, in a bag of its size.
2. **Against origin:** dearer or cheaper than typical for a coffee from its
   country, at its rating and bag size.

Prices are real (inflation-adjusted) US dollars per 100 g. "Typical" is a
median regression of log price: half of comparable coffees cost more, half
less. Rating enters as a curve, bag size as bands (under 30 g for sample
vials, 30–100 g, 100–200 g, …, 600 g and over). "+45%" means 45% above typical.

## The bottom line

**Most coffees are priced close to typical; the extremes are rarities or
odd prices.** About three in five coffees are within 25% of typical for
their rating. The dearest are rare lots (Panama Geishas, civet coffees,
coffee from Pitcairn Island and South Africa) at 12 to 28 times typical
for their rating.
The cheapest are instant coffee, cold brew priced per can, and coffees from
Taiwanese roasters, whose prices as written are low for their rating.
Where a coffee comes from explains much of "dear for its rating": the
typical Panama costs +129% against typical for its rating, the typical
Hawaii +95%.

## Why bag size is held fixed

Small bags cost more per gram whatever is in them. Judged on rating
alone, 84% of the 100 dearest coffees came in bags under 150 g, against 8%
of all coffees; a third of the 100 cheapest came in bags of 450 g or more
(all coffees: 9%). So both views compare each coffee with coffees in the
same bag-size band.

## The typical price at each rating

For a 300–400 g bag (the commonest), the typical price is $4.93 per 100 g
at 88 points, $6.18 at 92 and $8.05 at 96: +64% from 88 to 96. The second
four points add more than the first (+30% against +26%).

## Dearest and cheapest for their rating

| Coffee | Roaster | Year | Origin | Rating | Bag (g) | $ per 100 g | Typical | vs typical |
|---|---|---|---|---|---|---|---|---|
| Panama Tierra Blanca C-5 Geisha Washed BOP-GW-05 | Euphora Coffee | 2024 | Panama | 97 | 113 | 630.31 | 22.29 | +2727% |
| Panama Carmen Geisha Washed Light Roast | GK Coffee | 2023 | Panama | 95 | 100 | 405.71 | 19.34 | +1997% |
| Civet Ethiopia Papilio Sidamo | Good Chance Biotechnology, Ltd. | 2018 | Ethiopia | 93 | 227 | 118.05 | 8.36 | +1313% |
| Civet Yirgacheffe Sisota | Good Chance Biotechnology, Ltd. | 2018 | Ethiopia | 93 | 227 | 118.05 | 8.36 | +1313% |
| Ethiopia Civet Sidama Papilio Natural | Good Chance Biotechnology, Ltd. | 2019 | Ethiopia | 93 | 227 | 114.05 | 8.36 | +1265% |
| … | | | | | | | | |
| 100% Colombia Instant Coffee | Trader Joe's | 2011 | Colombia | 73 | 99 | 4.34 | 29.46 | −85% |
| Single-Origin Nitro | Cadence Cold Brew Coffee | 2016 | Ethiopia | 95 | 340 | 1.37 | 7.51 | −82% |
| Espresso Blend | Moye Forest Coffee | 2023 | Blend or unknown | 90 | 200 | 2.92 | 14.13 | −79% |
| Tempo Nitro | Cadence Cold Brew Coffee | 2016 | Blend or unknown | 93 | 340 | 1.37 | 6.58 | −79% |
| Cate Natural G5 | Small Eyes Cafe | 2019 | Ethiopia | 95 | 200 | 4.11 | 19.34 | −79% |

Of the ten dearest, two are Geishas and five are civet coffees: prices
about scarcity more than the cup. The cheap end mixes three kinds of
coffee:

- **Instant coffee**, which really is cheap per gram.
- **Cold brew priced per can.** Three nitro cold brews cost $3.49 per 12 oz
  can, and the pipeline reads "12 ounces" as beans. They're on the backlog.
- **Coffees from Taiwanese roasters:** 70% of the 100 cheapest for their
  rating, against 22% of all coffees.

## Dearest and cheapest for their origin

| Coffee | Roaster | Year | Origin | Rating | Bag (g) | $ per 100 g | Typical | vs typical |
|---|---|---|---|---|---|---|---|---|
| Pitcairn Island Coffee | Sea Island Coffee | 2025 | Blend or unknown | 90 | 125 | 173.34 | 8.95 | +1838% |
| Civet Ethiopia Papilio Sidamo | Good Chance Biotechnology, Ltd. | 2018 | Ethiopia | 93 | 227 | 118.05 | 7.54 | +1466% |
| Panama Tierra Blanca C-5 Geisha Washed BOP-GW-05 | Euphora Coffee | 2024 | Panama | 97 | 113 | 630.31 | 42.61 | +1379% |
| South Africa Elephant Coast Estate Racemosa | Sea Island Coffee | 2025 | Other (pooled) | 89 | 125 | 171.39 | 11.71 | +1364% |
| Kenya AB Civet | Very Famous International | 2016 | Kenya | 92 | 227 | 86.14 | 7.49 | +1050% |
| … | | | | | | | | |
| Panama Clara Finca Auromar | Heat Coffee | 2024 | Panama | 94 | 227 | 4.32 | 23.03 | −81% |
| Single-Origin Nitro | Cadence Cold Brew Coffee | 2016 | Ethiopia | 95 | 340 | 1.37 | 7.18 | −81% |
| 100% Colombia Instant Coffee | Trader Joe's | 2011 | Colombia | 73 | 99 | 4.34 | 22.15 | −80% |
| Panama Mama Cata Typica | Small Eyes Cafe | 2022 | Panama | 92 | 200 | 6.40 | 31.70 | −80% |
| Panama Hacienda La Esmeralda Diamond Mountain Catuai Washed | Buon Caffe | 2023 | Panama | 93 | 227 | 4.85 | 21.76 | −78% |

Nine of the ten dearest are also among the ten dearest for their rating:
extreme prices are extreme either way. The origin view changes the cheap
end: six of its ten cheapest are Panamas, none of them Geishas. Against
other Panamas, 63% of which are Geishas by their title, a Panama that
isn't a Geisha looks cheap.

The notebook lists ten each way in both views.

## How far coffees stray

| | Within 25% of typical | Above 1.5 × typical | Below ⅔ of typical |
|---|---|---|---|
| Against rating | 61% | 14% | 11% |
| Against origin | 66% | 11% | 10% |

Knowing the origin narrows the spread.

## Which origins sit above their rating's typical price

The median distance from typical for its rating, for origins with at least
30 priced coffees: Panama +129%, Hawaii +95%, Taiwan +74%, Yemen +69%,
Ecuador +17%, Bolivia +13%, pooled small origins +10%, Colombia +8%. At the
other end: Ethiopia −5%, Brazil −6%, Tanzania −7%, Papua New Guinea −9%,
blends and unknown origins −12%, Thailand −25%. Twelve of the 26 sit within
±5%.
That's the gap the origin view takes out.

## Limits

- **One reviewer's selection,** not the market.
- **List price at review time,** converted to US dollars and adjusted for
  inflation. A Taiwanese roaster's price is what it charged at home.
- **Typical isn't fair.** A coffee far above typical may be rare, an
  auction lot or simply dear; the model only knows rating, bag size and
  origin.
- **Some prices are wrong.** Cold brew priced per can is the known case.
  Before this analysis, 20 bare-"$" prices from Hong Kong roasters were
  read as Hong Kong dollars; they are now read as US dollars.
- **Pooled origins** (under 30 priced reviews) are compared with each
  other, not with their own country.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/value_map.py
```
