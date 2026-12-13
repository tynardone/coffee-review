"""Tests for coffee_review.models.enriched: the enriched tables' contract."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl
import pytest

from coffee_review.models.enriched import (
    EnrichContractError,
    PriceConversion,
    enriched_schema,
    validate_enriched,
    year_columns,
)
from tests.models.test_clean_contract import GREEN_ROW, ROASTED_ROW

if TYPE_CHECKING:
    from coffee_review.models.enriched import EnrichedTable

NEW_COLUMNS = [
    "price_usd",
    "price_usd_2025",
    "price_per_100g_usd_2025",
    "price_cpi_estimated",
    "price_conversion",
]
CONVERTED: dict[str, object] = {
    "price_usd": 20.0,
    "price_usd_2025": 25.0,
    "price_per_100g_usd_2025": 7.35,
    "price_cpi_estimated": False,
    "price_conversion": "converted",
}
ROWS: dict[str, dict[str, object]] = {"roasted": ROASTED_ROW, "green": GREEN_ROW}


def enriched(
    table: EnrichedTable, base_year: int = 2025, **fields: object
) -> pl.DataFrame:
    schema = enriched_schema(table, base_year)
    polars_schema = {name: column.dtype.type for name, column in schema.columns.items()}
    return pl.DataFrame([ROWS[table] | CONVERTED | fields], schema=polars_schema)


def test_year_columns_follow_the_base_year() -> None:
    assert year_columns(2019) == ("price_usd_2019", "price_per_100g_usd_2019")


@pytest.mark.parametrize("table", ["roasted", "green"])
def test_valid_rows_pass(table: EnrichedTable) -> None:
    frame = enriched(table)

    assert validate_enriched(frame, table, 2025).equals(frame)


def test_new_columns_come_last_in_order() -> None:
    assert list(enriched_schema("roasted", 2025).columns)[-5:] == NEW_COLUMNS


def test_conversion_is_an_enum() -> None:
    assert enriched_schema("green", 2025).columns["price_conversion"].dtype.type == (
        PriceConversion
    )


def test_converted_needs_a_year_price() -> None:
    with pytest.raises(EnrichContractError, match="price_conversion"):
        validate_enriched(enriched("roasted", price_usd_2025=None), "roasted", 2025)


def test_estimated_only_when_converted() -> None:
    frame = enriched(
        "roasted",
        price_usd=None,
        price_usd_2025=None,
        price_per_100g_usd_2025=None,
        price_cpi_estimated=True,
        price_conversion="no_fx_rate",
    )

    with pytest.raises(EnrichContractError, match="price_cpi_estimated"):
        validate_enriched(frame, "roasted", 2025)


def test_wrong_year_column_rejected() -> None:
    with pytest.raises(EnrichContractError):
        validate_enriched(enriched("roasted"), "roasted", 2019)
