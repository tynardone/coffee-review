# Flavour families: the tasting-note clustering analysis

A walkthrough of the M9c keyword analysis: what it asks, how it's built, and
how to open it. The findings themselves live in the notebook, where every
number is computed from the gold tables.

## The short version

```
data/gold/coffee.duckdb
  → coffee_review.analysis.flavour (tested: keywords, vectors, clusters, quality)
  → notebooks/flavour_clusters.py   (the story: charts, prose, reasoning)
```

Open it with:

```bash
uv run marimo edit notebooks/flavour_clusters.py
```

It reads gold from `data/gold/coffee.duckdb`, or from
`COFFEE_REVIEW_GOLD_PATH` if set, so run `coffee-review gold` first. A full
run takes a few minutes: the stability checks re-cluster the coffees
hundreds of times.

## The question

Do the tasting-note keywords fall into a small number of flavour families,
and which of those families would survive a fair test? Only the tasting-note
(`blind_assessment`) keywords define a family. Origin, process, roast,
rating and price are compared with the families afterwards, never used to
make them. Coffees sold green are left out.

## The methods

- **Vocabulary.** Keywords used in at least 20 reviews; reviews with fewer
  than 5 of them are set aside.
- **Vectors.** A binary review × keyword matrix, TF-IDF weighting,
  truncated SVD to 50 dimensions (latent semantic analysis), and unit-length
  rows.
- **Two clusterings.** k-means (20 restarts) and Ward's hierarchical
  clustering, on the same vectors and with the same k.
- **Choosing k.** Silhouette, Calinski–Harabasz and Davies–Bouldin for k
  from 2 to 20, plus bootstrap stability (20 resamples). The notebook takes
  the largest k at which every k-means family still comes back (stability
  ≥ 0.75).
- **Quality of each family.** Size, mean silhouette and the share of
  members with a negative one, bootstrap Jaccard stability (50 resamples),
  and coherence (the share of members using one of the family's top five
  keywords). Graded **trustworthy** (stability ≥ 0.75, silhouette > 0,
  coherence ≥ 0.8), **dissolving** (stability < 0.6) or **tentative**.
- **Naming.** Top keywords ranked by share × log(lift), counting only
  keywords used by at least 10% of the family and more common there than
  overall.
- **Agreement.** Adjusted Rand index and a cross-table between the methods.
- **Maps.** One t-SNE (perplexity 30) coloured five ways. Illustration
  only: t-SNE keeps neighbours, not distances or sizes.
- **What families go with.** Origin, process flags, roast, rating against
  its year's mean, and price, measured with bias-corrected Cramér's V.
- **Era check.** If family × decade has V ≥ 0.3, or a family has more than
  60% of its coffees in one decade, re-cluster using only keywords that
  appear in at least 1% of reviews in every decade, and compare.

## How it's built

| Piece | What it does |
|---|---|
| `analysis/flavour.py` | `load_tasting_keywords`, `load_context`, `keyword_matrix`, `era_vocabulary`, `reduce`, `cluster` (k-means or Ward), `k_scores`, `stability_scan`, `cluster_stability`, `top_keywords`, `cluster_quality`, `grade`, `cramers_v`. |
| `analysis/lookups/structure_words.csv` | The hand-kept list of structure words (acidity, body, mouthfeel, finish, balance terms) used to mark keywords as structure or flavour. Every other keyword counts as flavour. |
| `notebooks/flavour_clusters.py` | Twelve sections, each written as why we're looking → method → the evidence → what it shows → what that justifies next. |

The module is tested on planted data: three groups of made-up reviews
that both methods must recover exactly, and that must grade trustworthy,
while splitting them into six must come out unstable
(`tests/analysis/test_flavour.py`). The loaders are tested against the
fixture gold. The notebook isn't linted or typed; its check is that it runs
top to bottom against real gold.

To change what counts as structure, edit `structure_words.csv`; every
entry should be a keyword in the vocabulary.

## Privacy

The notebook shows keywords, aggregates, titles and roaster names only,
never review text. marimo keeps its computed outputs in
`notebooks/__marimo__/`, which git ignores, so the committed notebook is
code and prose.

## Next

Done: the same pipeline on sentence embeddings of the notes, compared with
this keyword version. See [the embedding analysis](flavour-embeddings.md).

## Findings

What this analysis and its companion found, read together:
[flavour families](../findings/flavour-families.md).
