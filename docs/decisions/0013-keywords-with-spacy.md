# 0013. Keywords found with spaCy, stored one per row, published without the text

Date: 2026-12-12 · Status: accepted

## Context

M9 adds analysis on top of the gold tables: keywords from the review text, a
dashboard page about them, then price prediction, clustering and statistics
(each designed when reached). Everything after the keywords depends on what a
keyword is, so it comes first.

Each review has three text fields: the tasting note (`blind_assessment`), the
notes on the coffee's origin, processing and roaster (`notes`), and a
one-sentence summary (`bottom_line`). ADR 0012 keeps that text out of gold and
off the public site: it is coffeereview.com's writing.

## Decision

- **Discover keywords from the text, without a vocabulary for now.** A new
  stage, `coffee-review keywords`, parses the three fields of every roasted
  review with spaCy (`en_core_web_sm` 3.8.0, pinned). A keyword is a noun
  phrase (leading words like "a", "no", "some" trimmed), or a noun or
  describing word standing on its own, as a lower-case lemma: "Blood
  Oranges" gives `blood orange`.
- **A phrase counts once, as itself** (changed 2026-12-14). "Dark
  chocolate" gives `dark chocolate`, not also `dark` and `chocolate`.
  Adverbs are left out of a phrase ("lightly syrupy mouthfeel" →
  `syrupy mouthfeel`), and filler nouns are dropped from its end (`note`,
  `tone`, `hint`, `cup`…, from `keyword_filler_heads.csv`: "floral notes"
  → `floral`). A phrase with "and" or a comma inside is a list, and its
  words count separately. A phrase found in fewer reviews than the
  threshold is split back into its words, so its mentions still count.
  Before this change each mention counted two or three times, which
  skewed keyword counts and the flavour clusters (M9c).
- **Not counted:** words said only in the negative ("no bitterness"), a
  hand-kept list of words that say nothing (`keyword_stopwords.csv`), people's
  names, and keywords in fewer than 20 reviews
  (`COFFEE_REVIEW_KEYWORDS__MIN_REVIEWS`). URLs and e-mail addresses are
  removed first.
- **People's names are judged across all reviews.** spaCy's name recogniser
  tags some flavours as people now and then ("Raspberry" at the start of a
  sentence). A keyword tagged as a person in fewer reviews than it's counted
  in is a word; otherwise it's a name and is dropped everywhere. Varieties
  and places the recogniser gets wrong go on a hand-kept allow-list
  (`keyword_allowed_names.csv`).
- **One row per review, text field and keyword** (`slug, field, keyword,
  kind`), in `data/keywords/review_keywords.parquet` and in gold as
  `review_keywords`, joined to `reviews` by slug.
- **Keywords may be published; the text may not.** A keyword and how many
  reviews have it are facts about the reviews, not their writing. The
  dashboard's Keywords page shows only keywords and counts.

## Why

- **Discovery before a vocabulary.** A fixed list of flavour terms misses
  what nobody listed; it would mean guessing what matters before looking.
  Discovery shows what the reviews actually say, and a vocabulary with
  flavour families can be built from it later if it's needed.
- **spaCy over the alternatives.** Splitting the tasting note on its commas
  needs no library, but it leans on house style and can't read the `notes`
  prose. Meaning-based keyword tools (KeyBERT) pick different wording from
  review to review, which makes counting hard, and bring in PyTorch (about
  1 GB). spaCy handles lists and prose alike, runs over every review in about
  70 seconds, and its pinned model gives the same keywords every run.
- **One row per keyword.** Counts, pairs and dbt tests work on it directly.
  A list column would need unpacking for every count; a table with a column
  per keyword would have thousands of columns and change shape with the
  keywords. Models and clustering build that wide form when they need it.
- **Names dropped.** `notes` names farmers, producers and roaster owners;
  individuals shouldn't appear on a public page under a scraped source.

## Alternatives considered

- **A curated vocabulary with flavour families** (fruit › stone fruit ›
  apricot): clean and explainable. Set aside until the discovered keywords
  have been looked at.
- **Text embeddings** (numbers that stand for a review's meaning): better
  for clustering by how reviews read, harder to explain. Left for the
  clustering step, to compare with keyword clusters.
- **Keeping people's names**: producer names might matter for price, but
  not enough to publish individuals' names.
