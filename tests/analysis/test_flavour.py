"""Tests for the flavour-family analysis, on small hand-made keyword data."""

from __future__ import annotations

import polars as pl

from coffee_review.analysis.flavour import (
    era_vocabulary,
    keyword_matrix,
    load_structure_words,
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
