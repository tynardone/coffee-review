"""Tests for the keyword layer's contract."""

from __future__ import annotations

import polars as pl
import pytest

from coffee_review.models.keywords import (
    KeywordsContractError,
    keyword_frame,
    validate_keywords,
)


def rows(**changes: list[str]) -> pl.DataFrame:
    data = {
        "slug": ["a", "a", "b"],
        "field": ["blind_assessment", "notes", "blind_assessment"],
        "keyword": ["cherry", "cherry", "blood orange"],
        "kind": ["noun", "noun", "phrase"],
    }
    return pl.DataFrame({**data, **changes})


def test_valid_rows_pass() -> None:
    frame = keyword_frame(rows())

    assert validate_keywords(frame).equals(frame)
    assert frame.schema["kind"] == pl.Enum(["phrase", "noun", "adjective"])


@pytest.mark.parametrize(
    ("changes", "named"),
    [
        ({"keyword": ["cherry", "cherry", ""]}, "keyword"),
        (
            {
                "slug": ["a", "a", "a"],
                "field": ["notes"] * 3,
                "keyword": ["x", "x", "y"],
            },
            "uniqueness",
        ),
    ],
)
def test_broken_rows_rejected(changes: dict[str, list[str]], named: str) -> None:
    with pytest.raises(KeywordsContractError, match=named):
        validate_keywords(keyword_frame(rows(**changes)))


@pytest.mark.parametrize("column", ["field", "kind"])
def test_unknown_enum_value_rejected(column: str) -> None:
    with pytest.raises(KeywordsContractError, match=column):
        keyword_frame(rows(**{column: ["nope", "noun", "noun"]}))
