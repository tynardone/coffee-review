# Flavour families from embeddings: the second reading of the tasting notes

A walkthrough of the M9c embedding analysis: what it asks, how it's built,
and how to open it. The findings live in the notebook, where every number is
computed.

## The short version

```
data/silver/clean/roasted (tasting notes, local only)
  → coffee_review.analysis.embeddings (tested: load notes, embed, cache)
  → data/embeddings/tasting_notes.parquet (slug, model, vector; git-ignored)
  → notebooks/flavour_embeddings.py (the story, reusing analysis/flavour.py)
```

Open it with:

```bash
uv run marimo edit notebooks/flavour_embeddings.py
```

It needs gold (`coffee-review gold`) and the clean layer (`coffee-review
clean`). The first run downloads the model (about 64 MB) into fastembed's
cache, under the system's temporary folder, so macOS may clear it and a
later re-embed would download it again. Embedding every note takes a
minute or two; later runs read the vector cache, re-embedding only notes
that are new or whose text changed. A full run takes
about three minutes, mostly the stability checks.

## The question

The keyword families ([the keyword analysis](flavour-clusters.md)) depend
on how keywords are extracted. A sentence embedding reads each whole note
and turns it into a vector of what it means, so clustering those vectors
is an independent second reading. If it finds the same families, they're
in the descriptions; if not, they may come from the keyword extraction.

## The methods

- **Embedding.** `BAAI/bge-small-en-v1.5` (384 dimensions), run locally
  with `fastembed` (ONNX runtime, no torch). A general-purpose English
  model, not trained on coffee writing.
- **The same coffees** as the keyword analysis: roasted coffees, not sold
  green, whose tasting note has at least 5 common keywords. The notebook
  counts the reviews left out, by reason.
- **Vectors.** PCA to 50 dimensions (keeps the stability checks affordable,
  drops the smallest directions and the one every note shares), then
  unit-length rows.
- **Everything else is the keyword analysis's machinery, unchanged:** the
  k scan and stability rule, k-means and Ward, the per-family grades,
  t-SNE maps, Cramér's V against origin, roast, decade and process, and the
  era check's firing rule. There's no vocabulary to restrict, so the era
  check has no remedy here; the decade link is compared with the keyword
  families' instead.
- **Names and coherence from keywords.** Each embedding family is named
  by the keywords its coffees use most distinctively, so names mean the
  same thing in both notebooks.
- **The comparison.** The keyword families are rebuilt in the notebook
  exactly as the keyword analysis builds them. Agreement is the adjusted
  Rand index at each one's own k and at a shared k; a heat map shows where
  each keyword family's coffees go; a keyword family counts as *found
  again* if at least 75% of its coffees land in one embedding family. Each
  set's decade link, share of rating variation explained, and price spread
  are set side by side, all at the same k, since more families alone would
  raise each of them.

## How it's built

| Piece | What it does |
|---|---|
| `analysis/embeddings.py` | `load_tasting_notes` (slug and note from the clean layer, blanks dropped), `embed_notes` (unit vectors in the order asked for, embedding only what the cache lacks for that model and note text), `fastembed_embedder` (loads the real model when called; the notebook calls it only if something isn't cached). |
| `notebooks/flavour_embeddings.py` | Ten sections, each why we're looking → method → evidence → what it shows → what next. |

`embed_notes` is tested with a fake embedder: row order, unit length,
cache reuse and top-ups, a different model or changed text recomputing,
batches, and errors for missing, blank or duplicated notes (`tests/analysis/test_embeddings.py`).
The tests never need the model.

## Privacy

Review text stays on this machine. The model runs locally, nothing is sent
anywhere, and the cache holds only `slug, model, text_hash, vector` (a
SHA-256 hash, which can't be read back as the note). The notebook
shows keywords, aggregates, titles and roaster names, never text, and its
computed outputs (`notebooks/__marimo__/`) are git-ignored.

## Findings

What this analysis and its companion found, read together:
[flavour families](../findings/flavour-families.md).
