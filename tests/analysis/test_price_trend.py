"""Tests for the price analysis: the model table, year index and decomposition."""

from __future__ import annotations

import math

import polars as pl
import pytest

from coffee_review.analysis.price_trend import model_table

PRICED_SCHEMA: dict[str, pl.DataType] = {
    "slug": pl.String(),
    "title": pl.String(),
    "roaster": pl.String(),
    "roaster_country": pl.String(),
    "origin_country": pl.String(),
    "roast_level": pl.String(),
    "review_year": pl.Int32(),
    "rating": pl.Int16(),
    "price_grams": pl.Float64(),
    "price_per_100g_real": pl.Float64(),
    "price_currency": pl.String(),
    "notes_keywords": pl.List(pl.String()),
}
PRICED_ROW: dict[str, object] = {
    "title": "A Coffee",
    "roaster": "R1",
    "roaster_country": "United States",
    "origin_country": "Kenya",
    "roast_level": "Medium",
    "review_year": 2010,
    "rating": 92,
    "price_grams": 340.0,
    "price_per_100g_real": 7.0,
    "price_currency": "USD",
    "notes_keywords": [],
}


def _priced(rows: list[dict[str, object]]) -> pl.DataFrame:
    """Rows shaped like ``load_priced`` output, each overriding ``PRICED_ROW``."""
    return pl.DataFrame(
        [PRICED_ROW | {"slug": str(i)} | row for i, row in enumerate(rows)],
        schema=PRICED_SCHEMA,
    )


def test_log_price_and_pack_features() -> None:
    table = model_table(
        _priced([{"price_per_100g_real": math.e, "price_grams": 50.0}]),
        min_country_reviews=1,
    )
    row = table.row(0, named=True)
    assert row["log_price"] == pytest.approx(1.0)
    assert row["log_grams"] == pytest.approx(math.log(50.0))
    assert row["sample"] == 1.0
    assert row["year"] == 2010


def test_origin_pooling() -> None:
    kenya: dict[str, object] = {"origin_country": "Kenya"}
    rows: list[dict[str, object]] = [
        kenya,
        kenya,
        kenya,
        {"origin_country": "Peru"},
        {"origin_country": None},
        {"origin_country": "Multiple"},
    ]
    origins = model_table(_priced(rows), min_country_reviews=3)["origin"].to_list()
    assert origins == ["Kenya"] * 3 + ["Other", "Blend or unknown", "Blend or unknown"]


def test_roaster_country_and_roast_groups() -> None:
    rows: list[dict[str, object]] = [
        {"roaster_country": "Taiwan"},
        {"roaster_country": "Canada"},
        {"roaster_country": None, "roast_level": None},
    ]
    table = model_table(_priced(rows), min_country_reviews=1)
    assert table["roaster_country"].to_list() == ["Taiwan", "Other", "Other"]
    assert table["roast"].to_list() == ["Medium", "Medium", "Unknown"]


def test_flags_become_numbers() -> None:
    table = model_table(
        _priced([{"title": "Panama Geisha"}, {"title": "A Coffee"}]),
        min_country_reviews=1,
    )
    assert table["geisha"].to_list() == [1.0, 0.0]


def test_review_without_keywords_stays_in_the_table() -> None:
    table = model_table(
        _priced([{"notes_keywords": None, "title": "Ethiopia Natural"}]),
        min_country_reviews=1,
    )
    assert table.height == 1
    assert table["natural"].to_list() == [1.0]
