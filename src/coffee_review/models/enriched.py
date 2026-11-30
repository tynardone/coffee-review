"""The enrich stage's contract: the enriched tables' columns and checks.

The enriched tables are the clean tables with five columns added at the end,
for comparing prices across currencies and years:

- ``price_usd``: the price in US dollars of the review month;
- ``price_usd_<year>``: in US dollars of the reference year, adjusted with
  US CPI-U;
- ``price_per_100g_usd_<year>``: the same per 100 grams, for prices by weight;
- ``price_cpi_estimated``: the review month's CPI was estimated (a gap the
  BLS never published, filled from its neighbours);
- ``price_conversion``: why a price was or wasn't converted.

The reference year is a setting (``COFFEE_REVIEW_ENRICH__BASE_YEAR``), and it
names two of the columns, so the schema is built from it rather than written
out as a class like ``models/clean.py``'s.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING, Literal

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaErrors

from coffee_review.models.clean import CleanGreenFrame, CleanRoastedFrame

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pandera.api.polars.types import PolarsData

type EnrichedTable = Literal["roasted", "green"]

# Why a price was or wasn't converted, checked in this order: the first that
# applies is the row's value.
PRICE_CONVERSIONS: tuple[str, ...] = (
    "no_price",
    "no_review_month",
    "no_fx_rate",
    "no_cpi_month",
    "converted",
)
PriceConversion = pl.Enum(PRICE_CONVERSIONS)

CONVERSION_DESCRIPTIONS: Mapping[str, str] = MappingProxyType(
    {
        "no_price": "No price, or no currency: nothing to convert.",
        "no_review_month": "Priced, but the review has no month to convert at.",
        "no_fx_rate": "Not in US dollars, and no exchange rate for that month.",
        "no_cpi_month": (
            "No CPI for the review month (not published yet); price_usd is set."
        ),
        "converted": "Converted to US dollars of the reference year.",
    }
)

_CLEAN_MODELS = {"roasted": CleanRoastedFrame, "green": CleanGreenFrame}


def year_columns(base_year: int) -> tuple[str, str]:
    """The two price columns named after the reference year."""
    return f"price_usd_{base_year}", f"price_per_100g_usd_{base_year}"


def enriched_descriptions(base_year: int) -> Mapping[str, str]:
    """What each added column means, for the data dictionary."""
    in_year, per_100g = year_columns(base_year)
    setting = "the year follows COFFEE_REVIEW_ENRICH__BASE_YEAR"
    return MappingProxyType(
        {
            "price_usd": "The price in US dollars of the review month.",
            in_year: (
                f"The price in {base_year} US dollars (CPI-U, US city average, "
                f"annual mean of {base_year}); {setting}."
            ),
            per_100g: (
                f"The price per 100 grams in {base_year} US dollars, for prices "
                f"by weight; {setting}."
            ),
            "price_cpi_estimated": (
                "The review month's CPI was estimated from the months either side "
                "(a month the BLS never published)."
            ),
            "price_conversion": (
                "Why the price was or wasn't converted: "
                + ", ".join(PRICE_CONVERSIONS)
                + "."
            ),
        }
    )


def enriched_schema(table: EnrichedTable, base_year: int) -> pa.DataFrameSchema:
    """The enriched table's contract: the clean columns, then the five added.

    Args:
        table: Which table.
        base_year: The reference year, which names two of the columns.

    Returns:
        A strict, ordered pandera schema.
    """
    in_year, per_100g = year_columns(base_year)
    about = enriched_descriptions(base_year)

    def price(name: str) -> pa.Column:
        return pa.Column(
            pl.Float64, nullable=True, checks=pa.Check.gt(0), description=about[name]
        )

    clean = _CLEAN_MODELS[table].to_schema()
    columns = {
        **clean.columns,
        "price_usd": price("price_usd"),
        in_year: price(in_year),
        per_100g: price(per_100g),
        "price_cpi_estimated": pa.Column(
            pl.Boolean, description=about["price_cpi_estimated"]
        ),
        "price_conversion": pa.Column(
            PriceConversion, description=about["price_conversion"]
        ),
    }

    def converted_has_a_year_price(data: PolarsData) -> pl.LazyFrame:
        converted = pl.col("price_conversion") == "converted"
        return data.lazyframe.select(converted == pl.col(in_year).is_not_null())

    def estimated_only_when_converted(data: PolarsData) -> pl.LazyFrame:
        return data.lazyframe.select(
            ~pl.col("price_cpi_estimated") | (pl.col("price_conversion") == "converted")
        )

    return pa.DataFrameSchema(
        columns,
        checks=[
            pa.Check(
                converted_has_a_year_price,
                name=f"price_conversion is converted exactly when {in_year} is set",
            ),
            pa.Check(
                estimated_only_when_converted,
                name="price_cpi_estimated only on converted rows",
            ),
        ],
        strict=True,
        ordered=True,
        name=f"enriched {table}",
    )


class EnrichContractError(Exception):
    """An enriched table broke its contract: a bug in the enrich transform."""


def validate_enriched(
    frame: pl.DataFrame, table: EnrichedTable, base_year: int
) -> pl.DataFrame:
    """Check an enriched table against its contract.

    Every check runs (pandera's lazy mode), so one error lists every failure.

    Returns:
        ``frame``, unchanged.

    Raises:
        EnrichContractError: If any check fails; the message lists each one.
    """
    try:
        enriched_schema(table, base_year).validate(frame, lazy=True)
    except SchemaErrors as errors:
        cases = errors.failure_cases.select("column", "check").unique(
            maintain_order=True
        )
        lines = [
            f"  {column or 'table'}: {check}" for column, check in cases.iter_rows()
        ]
        raise EnrichContractError(
            f"enriched {table} table broke its contract:\n" + "\n".join(lines)
        ) from None
    return frame
