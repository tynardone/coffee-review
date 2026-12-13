"""Tests for coffee_review.transforms.price_in_usd: prices in reference-year dollars."""

from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from coffee_review.models.clean import ROASTED_SCHEMA
from coffee_review.transforms.price_in_usd import (
    IncompleteBaseYearError,
    base_cpi,
    convert_prices,
    fill_cpi_gaps,
)
from tests.models.test_clean_contract import ROASTED_ROW

JUNE_2014 = date(2014, 6, 1)
FX = pl.DataFrame(
    {"day": [JUNE_2014], "currency": ["TWD"], "units_per_usd": [30.0]},
    schema={"day": pl.Date, "currency": pl.String, "units_per_usd": pl.Float64},
)


def cpi_table(values: dict[date, float]) -> pl.DataFrame:
    return pl.DataFrame(
        {"month": list(values), "index_value": list(values.values())},
        schema={"month": pl.Date, "index_value": pl.Float64},
    )


def months(year: int, value: float, *, skip: tuple[int, ...] = ()) -> dict[date, float]:
    return {date(year, m, 1): value for m in range(1, 13) if m not in skip}


# 2014 at 200, 2025 at 250 with October unpublished (filled to 250).
CPI = fill_cpi_gaps(cpi_table(months(2014, 200.0) | months(2025, 250.0, skip=(10,))))


def review(**fields: object) -> dict[str, object]:
    price = {
        "price_amount": 20.0,
        "price_currency": "USD",
        "price_grams": 340.0,
        "review_month": JUNE_2014,
    }
    return ROASTED_ROW | price | fields


def convert(
    *rows: dict[str, object], base_year: int = 2025, cpi: pl.DataFrame = CPI
) -> pl.DataFrame:
    frame = pl.DataFrame(list(rows), schema=ROASTED_SCHEMA).lazy()
    return convert_prices(frame, FX, cpi, base_year).collect()


def one(**fields: object) -> dict[str, object]:
    return convert(review(**fields)).row(0, named=True)


# --- Converting ------------------------------------------------------------------


def test_usd_needs_no_rate() -> None:
    row = one()

    assert row["price_usd"] == 20.0
    assert row["price_usd_2025"] == pytest.approx(25.0)
    assert row["price_per_100g_usd_2025"] == pytest.approx(25.0 / 340 * 100)
    assert row["price_conversion"] == "converted"
    assert row["price_cpi_estimated"] is False


def test_other_currency_uses_the_months_rate() -> None:
    row = one(price_amount=700.0, price_currency="TWD", price_grams=200.0)

    assert row["price_usd"] == pytest.approx(700 / 30)
    assert row["price_usd_2025"] == pytest.approx(700 / 30 * 1.25)
    assert row["price_per_100g_usd_2025"] == pytest.approx(700 / 30 * 1.25 / 2)


def test_no_grams_no_per_100g() -> None:
    row = one(price_grams=None)

    assert row["price_per_100g_usd_2025"] is None
    assert row["price_conversion"] == "converted"


@pytest.mark.parametrize(
    ("fields", "conversion", "price_usd"),
    [
        pytest.param({"price_amount": None}, "no_price", None, id="no-amount"),
        pytest.param({"price_currency": None}, "no_price", None, id="no-currency"),
        pytest.param({"review_month": None}, "no_review_month", 20.0, id="no-month"),
        pytest.param({"price_currency": "CHF"}, "no_fx_rate", None, id="no-rate"),
        pytest.param(
            {
                "price_currency": "TWD",
                "price_amount": 300.0,
                "review_month": date(2014, 7, 1),
            },
            "no_fx_rate",
            None,
            id="rate-for-another-month",
        ),
    ],
)
def test_reasons(
    fields: dict[str, object], conversion: str, price_usd: float | None
) -> None:
    row = one(**fields)

    assert row["price_conversion"] == conversion
    assert row["price_usd"] == price_usd
    assert row["price_usd_2025"] is None


def test_no_cpi_month_keeps_the_nominal_price() -> None:
    without_june = fill_cpi_gaps(
        cpi_table(months(2014, 200.0, skip=(6, 7)) | months(2025, 250.0))
    )

    [row] = convert(
        review(price_amount=700.0, price_currency="TWD"), cpi=without_june
    ).iter_rows(named=True)

    assert row["price_conversion"] == "no_cpi_month"
    assert row["price_usd"] == pytest.approx(700 / 30)


# --- CPI gaps ----------------------------------------------------------------------


def test_single_gap_filled_and_flagged() -> None:
    filled = fill_cpi_gaps(
        cpi_table({date(2025, 9, 1): 249.0, date(2025, 11, 1): 251.0})
    )

    assert filled.filter(pl.col("month") == date(2025, 10, 1)).rows() == [
        (date(2025, 10, 1), 250.0, True)
    ]
    row = one(review_month=date(2025, 10, 1))
    assert row["price_conversion"] == "converted"
    assert row["price_cpi_estimated"] is True


def test_two_missing_months_not_filled() -> None:
    gaps = cpi_table(months(2014, 200.0, skip=(5, 6)) | months(2025, 250.0))

    filled = fill_cpi_gaps(gaps)

    assert filled.filter(
        pl.col("month").is_in([date(2014, 5, 1), JUNE_2014])
    ).is_empty()
    [row] = convert(review(), cpi=filled).iter_rows(named=True)
    assert row["price_conversion"] == "no_cpi_month"


def test_base_year_must_be_complete() -> None:
    to_october = fill_cpi_gaps(cpi_table(months(2026, 300.0, skip=(11, 12))))

    with pytest.raises(IncompleteBaseYearError, match="2026-11.*2026-12"):
        base_cpi(to_october, 2026)


def test_base_cpi_is_the_years_mean() -> None:
    assert base_cpi(CPI, 2025) == pytest.approx(250.0)


# --- The output ----------------------------------------------------------------------


def test_column_names_follow_the_base_year() -> None:
    result = convert(review(), base_year=2014)

    assert "price_usd_2014" in result.columns
    assert "price_usd_2025" not in result.columns
    assert result["price_usd_2014"].to_list() == [pytest.approx(20.0)]


def test_rows_kept_in_order() -> None:
    slugs = ["d", "a", "c", "b"]

    result = convert(
        *(review(slug=s, price_currency="TWD" if s == "a" else "USD") for s in slugs)
    )

    assert result["slug"].to_list() == slugs
