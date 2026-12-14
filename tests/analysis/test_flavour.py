"""Tests for the flavour-family analysis, on small hand-made keyword data."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from sklearn.metrics import adjusted_rand_score

from coffee_review.analysis.flavour import (
    KeywordMatrix,
    Method,
    cluster,
    cluster_ward,
    era_vocabulary,
    k_scores,
    keyword_matrix,
    load_structure_words,
    reduce,
)


def _pairs(rows: dict[str, list[str]]) -> pl.DataFrame:
    return pl.DataFrame(
        [(slug, keyword) for slug, keywords in rows.items() for keyword in keywords],
        schema=["slug", "keyword"],
        orient="row",
    )


def test_matrix_keeps_common_keywords_and_full_reviews() -> None:
    pairs = _pairs({"a": ["x", "y", "rare"], "b": ["x", "y"], "c": ["x"]})
    matrix = keyword_matrix(pairs, min_reviews=2, min_keywords=2)
    assert matrix.keywords == ("x", "y")
    assert matrix.slugs == ("a", "b")
    assert matrix.dropped == ("c",)
    assert matrix.matrix.toarray().tolist() == [[1.0, 1.0], [1.0, 1.0]]


def test_review_with_only_rare_keywords_is_dropped_not_lost() -> None:
    pairs = _pairs({"a": ["x"], "b": ["x"], "z": ["rare"]})
    matrix = keyword_matrix(pairs, min_reviews=2, min_keywords=1)
    assert matrix.dropped == ("z",)


def test_vocabulary_restricts_columns() -> None:
    pairs = _pairs({"a": ["x", "y"], "b": ["x", "y"]})
    matrix = keyword_matrix(
        pairs, min_reviews=1, min_keywords=1, vocabulary=frozenset({"x"})
    )
    assert matrix.keywords == ("x",)


def test_era_vocabulary_needs_every_decade() -> None:
    pairs = _pairs({"a": ["x", "y"], "b": ["x"], "c": ["x", "z"]})
    years = pl.DataFrame({"slug": ["a", "b", "c"], "review_year": [1998, 2005, 2015]})
    assert era_vocabulary(pairs, years, min_share=0.5) == frozenset({"x"})


def test_structure_words_load() -> None:
    assert {"crisp", "smooth", "balanced"} <= load_structure_words()


# Three planted flavour groups of 30 reviews. Group g has eight keywords
# g{g}_0..g{g}_7; each review takes a random four of its group's eight, one
# random "noise" keyword n0..n9 shared by all groups, and "sweet", which
# every review has. (Fewer group keywords give too few distinct reviews:
# the scores then split groups into duplicate profiles.)
GROUPS, PER_GROUP, COMPONENTS = 3, 30, 10


def _planted_matrix(
    seed: int = 0, extra: dict[str, list[str]] | None = None
) -> KeywordMatrix:
    rng = np.random.default_rng(seed)
    rows: dict[str, list[str]] = {}
    for group in range(GROUPS):
        for i in range(PER_GROUP):
            chosen = rng.choice(8, size=4, replace=False)
            rows[f"g{group}_r{i:02d}"] = [
                *(f"g{group}_{j}" for j in sorted(chosen)),
                f"n{rng.integers(10)}",
                "sweet",
            ]
    for slug, keywords in (extra or {}).items():
        rows[slug] = rows[slug] + keywords
    return keyword_matrix(_pairs(rows), min_reviews=1, min_keywords=1)


def _truth() -> np.ndarray:
    return np.repeat(np.arange(GROUPS), PER_GROUP)


def test_reduce_gives_unit_rows() -> None:
    reduced = reduce(_planted_matrix(), components=COMPONENTS)
    assert reduced.vectors.shape == (GROUPS * PER_GROUP, COMPONENTS)
    assert np.allclose(np.linalg.norm(reduced.vectors, axis=1), 1.0)
    assert reduced.explained_variance_ratio.sum() <= 1.0


@pytest.mark.parametrize("method", ["kmeans", "ward"])
def test_both_methods_recover_planted_groups(method: Method) -> None:
    labels = cluster(
        reduce(_planted_matrix(), components=COMPONENTS).vectors, 3, method=method
    )
    assert adjusted_rand_score(_truth(), labels) == 1.0


def test_ward_labels_run_from_zero() -> None:
    labels = cluster_ward(reduce(_planted_matrix(), components=COMPONENTS).vectors, 3)
    assert sorted(set(labels.tolist())) == [0, 1, 2]


def test_k_scores_prefer_the_planted_k() -> None:
    vectors = reduce(_planted_matrix(), components=COMPONENTS).vectors
    scores = k_scores(vectors, [2, 3, 4, 5], method="kmeans")
    assert scores.columns == ["k", "silhouette", "calinski_harabasz", "davies_bouldin"]
    assert scores.sort("silhouette", descending=True)["k"][0] == 3
