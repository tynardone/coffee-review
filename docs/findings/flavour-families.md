# Findings: flavour families in tasting notes

What the two flavour-family analyses (M9c) found, read together. Written
2026-12-14 from the notebooks run on that day's data: 9,255 roasted
coffees reviewed from 1997 to 2026. Every number here comes from
the notebooks, which recompute them on each run. If the data changes,
the notebooks are the authority, not this page.

- Keyword reading: `notebooks/flavour_clusters.py`
  ([how it works](../explainers/flavour-clusters.md))
- Embedding reading: `notebooks/flavour_embeddings.py`
  ([how it works](../explainers/flavour-embeddings.md))

## The bottom line

**Coffee Review's tasting notes don't sort into flavour types.** They form
a continuum. Two very different ways of reading the notes agree only
weakly on how to divide it up. What they share is mostly *when* a coffee
was reviewed and *how good* it was judged to be. One modern style stands
out in both readings: notes built on cocoa nib, juicy and bright. It is
rated and priced highest.

## What we found

### 1. A continuum, not types

Both readings group the coffees into regions, but the regions overlap
heavily. Silhouette measures how much closer a coffee sits to its own
group than to the next one (1 means fully separate, 0 means no
difference). It stays at or below 0.05 for keywords and 0.08 for
embeddings, at every number of groups from 2 to 20. A flavour family is
a region someone can draw, not a category the coffees belong to.

The number of groups the data supports depends on the reading. The rule
is that every group must reliably come back when the coffees are
resampled. By that rule, keywords support 4 groups and embeddings
support 7. Ward's hierarchical method, a second clustering method, is
unstable at every number of groups in both readings.

### 2. One style is robust: cocoa nib, juicy, bright

| | Keywords | Embeddings |
|---|---|---|
| Family | K2: cocoa nib · juicy · bright | E1: dark chocolate · juicy · raspberry, E3: cocoa nib · cocoa · roasted cacao nib |
| Grade | trustworthy | both trustworthy |
| Rating against its year | +0.96 points (K2) | +0.94 points (E1) |
| Median price per 100 g, inflation-adjusted | $8.00 (K2) | $7.65 (E1) |

It is the only keyword family that the embedding reading finds again.
Cut to the same 4 groups, 86% of its coffees land in one embedding
group. With 7 groups, the embedding reading splits the style in two:
a bright, fruity side (E1) and a cocoa-nib side (E3). The cocoa-nib side
has 67% of its coffees reviewed in the 2020s, the largest single-decade
share of any embedding group.

### 3. A plain, lower-rated style at the other end

Both readings also find a group of plainer notes. The keywords call it
K4: sweetness · chocolate · simple (trustworthy), and the embeddings E2:
sweetness · dry · simple (tentative). It rates about a point below its
year: −0.93 for keywords, −1.31 for embeddings. It is the cheapest
group: a median of $5.52 per 100 g for keywords and $5.87 for
embeddings. The two readings don't draw this group with the same
borders, so it is a direction in the notes more than a family.

### 4. Era is the strongest pattern

Of everything the families were compared with (origin, roast, process
and decade), decade goes with them most strongly in both readings.
Cramér's V, on a scale where 0.3 is strong, is 0.55 for keywords and
0.46 for embeddings (0.42 at the same 4 groups). In the keyword reading,
one family has 80% of its coffees in a single decade.

Re-clustering on only the 41 keywords used in every decade weakens the
family-decade link from V = 0.51 to 0.29 on the same coffees. So the link
is carried by words that some decades didn't use. That fits a change in
*how notes were written*. It fits just as well a change in *the coffees*,
if the coffees described with cocoa nib and juicy acidity are mostly
recent ones. These analyses can't tell the two apart.

### 5. Families say a little about rating

How much of the spread in ratings (each against its year's average) the
families account for:

- the 4 keyword families: 9.8%;
- the embedding families cut to 4 groups: 5.4%.

The families track quality, but weakly.

The notes are written alongside the score, so this partly shows how
reviewers describe coffees they rate highly. It is not evidence that a
style *causes* a higher rating.

Prices aren't adjusted for year beyond inflation. Prices rose faster than
inflation over the period (see the price analysis), so part of the price
gap between the modern and the plain style is era.

### 6. The families are sensitive to how keywords are built

Changing the keyword extraction so that phrases like "dark chocolate"
count once moved the keyword reading from 5 groups to 4. It also changed
which families grade trustworthy. Any family other than the cocoa-nib
style should be quoted with that caveat.

## What it means for further analysis

- **Don't use family labels as features.** They are unstable and coarse.
  Use continuous measures: the keyword vectors or the embedding
  components. A single readable alternative is a score for how close a
  note sits to the cocoa-nib/juicy/bright style.
- **Always control for year.** Text features largely stand in for decade.
  Without a year control, a text feature partly measures time.
- **Don't predict rating from the notes.** Notes and score are written
  together, so it would mostly recover the score. For price the text is
  fair game, but it overlaps with rating. Include both, and read the text
  effect as what remains once rating is accounted for.
- **"Coffees like this one" is a natural use of the embeddings.** Nearest
  neighbours by embedding would publish only which coffees are similar,
  never text. Not built; it would need a decision before going public.
- **Structure words are a feature in their own right.** Acidity, body,
  mouthfeel and finish words make up 16 of the 30 commonest tasting-note
  keywords. Separating structure from flavour should make text features
  easier to read.

## Limits

- One general-purpose embedding model (`BAAI/bge-small-en-v1.5`), not
  trained on coffee writing. Another model could divide the notes
  differently.
- Tasting notes only: the producer notes and bottom lines weren't used.
- Family names come from keywords. A group that the embedding finds but
  keywords can't describe would look incoherent.
- Change in writing and change in coffees are confounded throughout.

## Reproduce

```bash
uv run coffee-review gold
uv run marimo edit notebooks/flavour_clusters.py
uv run marimo edit notebooks/flavour_embeddings.py
```

The embedding notebook downloads its model the first time (about 64 MB)
and caches the vectors in `data/embeddings/`. Neither notebook shows
review text.
