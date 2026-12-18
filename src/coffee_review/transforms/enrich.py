"""Prices on one scale: US dollars of a reference year, and per 100 grams.

A review's price is in the roaster's currency and its month's money
(``NT$700/200 g`` in 2014). Three steps put every price on one scale:

1. **US dollars of the review month** (``price_usd``): a US-dollar price as it
   is; any other currency divided by the exchange rate on the 1st of the
   review month (units of that currency per US dollar).
2. **US dollars of the reference year** (``price_usd_<year>``): multiplied by
   the reference year's CPI over the review month's. The reference year's CPI
   is the mean of its 12 months, the usual meaning of "in 2025 dollars".
3. **Per 100 grams** (``price_per_100g_usd_<year>``), for prices by weight.

**Gaps in CPI.** A single month the BLS didn't publish (October 2025, never
collected) gets the mean of the months either side, and reviews dated in it
are flagged ``price_cpi_estimated``. Longer gaps aren't filled. The economic
table itself is left as the source published it.

Every row says why it was or wasn't converted, in ``price_conversion``
(``models/enriched.py``). ``price_usd`` is kept whenever it can be worked out,
even when the CPI step can't be.
"""

from __future__ import annotations

from datetime import date

import polars as pl

from coffee_review.models.enriched import PriceConversion, year_columns

_RATE, _CPI, _ESTIMATED = "_units_per_usd", "_cpi", "_cpi_estimated"


class IncompleteBaseYearError(ValueError):
    """The reference year is missing CPI months, so its mean can't be taken."""


def fill_cpi_gaps(cpi: pl.DataFrame) -> pl.DataFrame:
    """CPI by month, with each single unpublished month filled from its neighbours.

    Args:
        cpi: One CPI series: ``month`` (the 1st) and ``index_value``.

    Returns:
        ``month``, ``index_value`` and ``estimated``, one row per month from
        the first to the last, sorted. A filled month is ``estimated``; a
        month in a longer gap is left out.
    """
    schema = {"month": pl.Date, "index_value": pl.Float64, "estimated": pl.Boolean}
    if cpi.is_empty():
        return pl.DataFrame(schema=schema)
    known = cpi.select("month", "index_value")
    every_month = known.select(
        pl.date_range(pl.col("month").min(), pl.col("month").max(), "1mo")
        .explode()
        .alias("month")
    )
    value = pl.col("index_value")
    before, after = value.shift(1), value.shift(-1)
    fillable = value.is_null() & before.is_not_null() & after.is_not_null()
    return (
        every_month.join(known, on="month", how="left")
        .sort("month")
        .with_columns(
            pl.when(fillable)
            .then((before + after) / 2)
            .otherwise(value)
            .alias("index_value"),
            fillable.alias("estimated"),
        )
        .drop_nulls("index_value")
        .select(*schema)
    )


def base_cpi(cpi: pl.DataFrame, base_year: int) -> float:
    """The reference year's CPI: the mean of its 12 months.

    Args:
        cpi: ``fill_cpi_gaps`` output.
        base_year: The reference year.

    Raises:
        IncompleteBaseYearError: Naming each of the year's months with no CPI.
    """
    year = cpi.filter(pl.col("month").dt.year() == base_year)
    have = set(year["month"].to_list())
    missing = [
        f"{base_year}-{m:02d}"
        for m in range(1, 13)
        if date(base_year, m, 1) not in have
    ]
    if missing:
        msg = (
            f"can't put prices in {base_year} dollars: CPI for {base_year} is"
            f" missing {', '.join(missing)}. Choose an earlier reference year"
            " (COFFEE_REVIEW_ENRICH__BASE_YEAR) or run coffee-review cpi when"
            " they're published."
        )
        raise IncompleteBaseYearError(msg)
    return float(year.select(pl.col("index_value").mean()).item())


def convert_prices(
    frame: pl.LazyFrame, fx: pl.DataFrame, cpi: pl.DataFrame, base_year: int
) -> pl.LazyFrame:
    """Add the five price columns to a clean table.

    Args:
        frame: A clean table (``price_amount``, ``price_currency``,
            ``price_grams``, ``review_month``).
        fx: The exchange-rate table: ``day``, ``currency``, ``units_per_usd``.
        cpi: ``fill_cpi_gaps`` output.
        base_year: The reference year, which also names two of the columns.

    Returns:
        ``frame`` with ``price_usd``, ``price_usd_<year>``,
        ``price_per_100g_usd_<year>``, ``price_cpi_estimated`` and
        ``price_conversion`` appended; rows and their order unchanged.

    Raises:
        IncompleteBaseYearError: If the reference year is missing CPI months.
    """
    base = base_cpi(cpi, base_year)
    in_year, per_100g = year_columns(base_year)
    rates = fx.lazy().select(
        pl.col("day"), pl.col("currency"), pl.col("units_per_usd").alias(_RATE)
    )
    by_month = cpi.lazy().select(
        pl.col("month"),
        pl.col("index_value").alias(_CPI),
        pl.col("estimated").alias(_ESTIMATED),
    )

    amount, currency, month = (
        pl.col("price_amount"),
        pl.col("price_currency"),
        pl.col("review_month"),
    )
    usd = (
        pl.when(currency == "USD")
        .then(amount)
        .otherwise(amount / pl.col(_RATE))
        .alias("price_usd")
    )
    conversion = (
        pl.when(amount.is_null() | currency.is_null())
        .then(pl.lit("no_price"))
        .when(month.is_null())
        .then(pl.lit("no_review_month"))
        .when(pl.col("price_usd").is_null())
        .then(pl.lit("no_fx_rate"))
        .when(pl.col(_CPI).is_null())
        .then(pl.lit("no_cpi_month"))
        .otherwise(pl.lit("converted"))
        .cast(PriceConversion)
        .alias("price_conversion")
    )
    converted = pl.col("price_conversion") == "converted"
    return (
        frame.join(
            rates,
            left_on=["review_month", "price_currency"],
            right_on=["day", "currency"],
            how="left",
            maintain_order="left",
        )
        .join(
            by_month,
            left_on="review_month",
            right_on="month",
            how="left",
            maintain_order="left",
        )
        .with_columns(usd)
        .with_columns(conversion)
        .with_columns(
            pl.when(converted)
            .then(pl.col("price_usd") * base / pl.col(_CPI))
            .alias(in_year),
            (converted & pl.col(_ESTIMATED).fill_null(False)).alias(
                "price_cpi_estimated"
            ),
        )
        .with_columns((pl.col(in_year) / pl.col("price_grams") * 100).alias(per_100g))
        .select(
            pl.all().exclude(
                _RATE,
                _CPI,
                _ESTIMATED,
                "price_conversion",
                "price_cpi_estimated",
                in_year,
                per_100g,
                "price_usd",
            ),
            "price_usd",
            in_year,
            per_100g,
            "price_cpi_estimated",
            "price_conversion",
        )
    )
