"""Tests for the flavour-family analysis, on small hand-made keyword data."""

from __future__ import annotations

import numpy as np
import polars as pl
import pytest
from sklearn.metrics import adjusted_rand_score

from coffee_review.analysis.flavour import (
    KeywordMatrix,
    Method,
    ari_reading,
    cluster,
    cluster_quality,
    cluster_stability,
    cluster_ward,
    cramers_v,
    era_reading,
    era_vocabulary,
    grade,
    k_scores,
    keyword_matrix,
    load_structure_words,
    matched_vocabulary,
    reduce,
    stability_scan,
    top_keywords,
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


def _vectors() -> np.ndarray:
    return reduce(_planted_matrix(), components=COMPONENTS).vectors


def test_planted_clusters_are_stable_and_coherent() -> None:
    matrix = _planted_matrix()
    vectors = reduce(matrix, components=COMPONENTS).vectors
    labels = cluster(vectors, 3, method="kmeans")
    stability = cluster_stability(vectors, labels, method="kmeans", boots=20)
    quality = cluster_quality(vectors, labels, matrix, stability=stability)
    assert (quality["stability"] >= 0.95).all()
    assert (quality["coherence"] == 1.0).all()
    assert (quality["grade"] == "trustworthy").all()
    assert quality["size"].to_list() == [30, 30, 30]


def test_too_many_clusters_are_unstable() -> None:
    scan = stability_scan(_vectors(), [3, 6], method="ward", boots=20)
    rows = dict(scan.select("k", "min_stability").iter_rows())
    assert rows[3] > 0.9
    assert rows[6] < 0.75


def test_top_keywords_skip_rare_high_lift_words() -> None:
    # A keyword on 1 of 30 members of one group has a huge lift, but a
    # share under 10%, so it must not name the family.
    matrix = _planted_matrix(extra={"g0_r00": ["oddity"]})
    tops = top_keywords(matrix, _truth())
    assert "oddity" not in tops["keyword"].to_list()
    assert tops.filter(pl.col("cluster") == 0)["keyword"].str.starts_with("g0_").all()


def test_tiny_cluster_stability_is_finite() -> None:
    # A one-member cluster is often absent from a resample: it scores 0
    # there, never NaN.
    labels = _truth().copy()
    labels[0] = 3
    stability = cluster_stability(
        _vectors(), labels, method="kmeans", boots=30, n_init=5
    )
    assert stability["stability"].is_nan().sum() == 0
    assert stability["stability"].is_between(0.0, 1.0).all()


def test_cluster_without_common_keywords_still_reported() -> None:
    matrix = _planted_matrix()
    labels = _truth().copy()
    labels[:2] = 3  # a tiny cluster of two
    stability = pl.DataFrame(
        {"cluster": [0, 1, 2, 3], "stability": [1.0, 1.0, 1.0, 0.0]}
    )
    quality = cluster_quality(
        reduce(matrix, components=COMPONENTS).vectors,
        labels,
        matrix,
        stability=stability,
    )
    assert quality.height == 4


@pytest.mark.parametrize(
    ("stability", "silhouette", "coherence", "expected"),
    [
        (0.9, 0.1, 0.9, "trustworthy"),
        (0.9, -0.1, 0.9, "tentative"),
        (0.7, 0.1, 0.9, "tentative"),
        (0.5, 0.5, 1.0, "dissolving"),
        (0.9, 0.1, 0.5, "tentative"),
    ],
)
def test_grade(
    stability: float, silhouette: float, coherence: float, expected: str
) -> None:
    assert grade(stability, silhouette, coherence) == expected


def test_cramers_v_extremes() -> None:
    a = ["x", "y", "z"] * 40
    assert cramers_v(a, a) == pytest.approx(1.0, abs=0.02)
    rng = np.random.default_rng(0)
    noise = cramers_v(
        rng.integers(0, 3, 3000).tolist(), rng.integers(0, 3, 3000).tolist()
    )
    assert noise < 0.05
    assert cramers_v(a, ["one decade"] * len(a)) == 0.0


def test_cramers_v_values_named_like_internal_columns() -> None:
    assert cramers_v(["x", "y"] * 20, ["a", "b"] * 20) == pytest.approx(1.0, abs=0.05)


@pytest.mark.parametrize("bad", [[0, 2, 0, 2], [0, -1, 0, -1]])
def test_stability_rejects_labels_not_numbered_from_zero(bad: list[int]) -> None:
    vectors = _vectors()[:4]
    with pytest.raises(ValueError, match="0..k-1"):
        cluster_stability(vectors, np.array(bad), method="ward", boots=2)


def test_cluster_with_only_common_words_has_no_top_keywords() -> None:
    # Cluster 3's two members use only "sweet" and noise words, so no keyword
    # is more common there than overall with a 10% share: it still gets a
    # row, with no top keywords and coherence 0.
    rows = {
        f"g{g}_r{i:02d}": [f"g{g}_{j}" for j in range(4)] + ["sweet"]
        for g in range(3)
        for i in range(10)
    }
    rows["odd_1"] = ["sweet"]
    rows["odd_2"] = ["sweet"]
    matrix = keyword_matrix(_pairs(rows), min_reviews=1, min_keywords=1)
    labels = np.array(
        [
            0
            if s.startswith("g0")
            else 1
            if s.startswith("g1")
            else 2
            if s.startswith("g2")
            else 3
            for s in matrix.slugs
        ]
    )
    vectors = reduce(matrix, components=5).vectors
    stability = pl.DataFrame(
        {"cluster": [0, 1, 2, 3], "stability": [1.0, 1.0, 1.0, 1.0]}
    )
    quality = cluster_quality(vectors, labels, matrix, stability=stability)
    odd = quality.filter(pl.col("cluster") == 3).row(0, named=True)
    assert odd["top_keywords"] == ""
    assert odd["coherence"] == 0.0


@pytest.mark.parametrize(
    ("ari", "expected"),
    [(0.1, "weak"), (0.3, "partial"), (0.64, "partial"), (0.65, "close")],
)
def test_ari_reading(ari: float, expected: str) -> None:
    assert ari_reading(ari) == expected


@pytest.mark.parametrize(
    ("before", "after", "expected"),
    [
        (0.5, 0.2, "carried_by_era_words"),
        (0.5, 0.45, "persists"),
        (0.5, 0.65, "rises"),
    ],
)
def test_era_reading(before: float, after: float, expected: str) -> None:
    assert era_reading(before, after) == expected


def test_matched_vocabulary_is_disjoint_same_size_and_similar_frequency() -> None:
    # Keywords k00..k19 used by 20, 19, ..., 1 reviews.
    rows: dict[str, list[str]] = {f"r{i:02d}": [] for i in range(20)}
    for j in range(20):
        for i in range(20 - j):
            rows[f"r{i:02d}"].append(f"k{j:02d}")
    matrix = keyword_matrix(_pairs(rows), min_reviews=1, min_keywords=1)
    target = frozenset({"k00", "k02", "k04"})
    matched = matched_vocabulary(matrix, target, seed=1, pool=2)
    assert len(matched) == 3
    assert not matched & target
    counts = {f"k{j:02d}": 20 - j for j in range(20)}
    assert sum(counts[k] for k in matched) >= sum(counts[k] for k in target) - 3 * 3
