"""The dashboard's numbers: one function per chart, over the gold tables.

The Quarto document in ``dashboard/`` only calls these and draws. Every
function takes a read-only DuckDB connection to the gold file and returns
Polars. The rules for honest charts live here:

- prices are ``price_per_100g_real`` (reference-year US dollars per 100 g),
  only where the price was converted and is by weight;
- missing values are dropped per chart, never shown as zero, and the counts
  say how many reviews a figure covers;
- Agtron readings flagged ``agtron_suspect`` are left out;
- ``Multiple`` (blends) and unknown origins aren't countries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import duckdb
import polars as pl

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

SCORES = (
    "rating",
    "aroma",
    "acidity",
    "body",
    "flavor",
    "aftertaste",
    "with_milk",
    "agtron_whole",
    "agtron_ground",
)
AGTRON = ("agtron_whole", "agtron_ground")
BLEND = "Multiple"

# Reviews whose price can go on a per-100 g chart.
PRICED = "price_conversion = 'converted' and price_per_100g_real is not null"
# An origin that's a country (not unknown, not a blend).
PLACED = f"origin_country is not null and origin_country <> '{BLEND}'"


@dataclass(frozen=True)
class Overview:
    """The headline numbers.

    Attributes:
        reviews: Roasted reviews.
        green_reviews: Green-coffee reviews.
        roasters: Roasters with at least one roasted review.
        countries: Origin countries (blends and unknown origins left out).
        first_year: The first review's year.
        last_year: The latest review's year.
        latest_month: The latest review's month.
        reference_year: The year whose dollars prices are in.
    """

    reviews: int
    green_reviews: int
    roasters: int
    countries: int
    first_year: int
    last_year: int
    latest_month: date
    reference_year: int


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    """A read-only connection to the gold DuckDB file."""
    return duckdb.connect(str(path), read_only=True)


def _frame(con: duckdb.DuckDBPyConnection, sql: str) -> pl.DataFrame:
    frame: pl.DataFrame = con.sql(sql).pl()
    return frame


def overview(con: duckdb.DuckDBPyConnection) -> Overview:
    """The headline numbers for the Overview page."""
    row = _frame(
        con,
        f"""
        select
            count(*)::integer as reviews,
            (select count(*) from green_reviews)::integer as green_reviews,
            (select count(*) from roasters)::integer as roasters,
            (count(distinct origin_country) filter (where {PLACED}))::integer
                as countries,
            min(review_year) as first_year,
            max(review_year) as last_year,
            max(review_month) as latest_month,
            max(price_reference_year) as reference_year
        from reviews
        """,
    ).row(0, named=True)
    return Overview(**row)


def reviews_per_year(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Roasted reviews per year: ``review_year, reviews``."""
    return _frame(
        con,
        """
        select review_year, count(*)::integer as reviews
        from reviews
        where review_year is not null
        group by review_year
        order by review_year
        """,
    )


def top_origins(con: duckdb.DuckDBPyConnection, n: int = 15) -> pl.DataFrame:
    """The ``n`` origin countries with the most reviews, with median rating and price.

    Columns: ``origin_country, reviews, median_rating, median_price_per_100g``.
    """
    return _frame(
        con,
        f"""
        select
            origin_country,
            count(*)::integer as reviews,
            median(rating)::double as median_rating,
            (median(price_per_100g_real) filter (where {PRICED}))::double
                as median_price_per_100g
        from reviews
        where {PLACED}
        group by origin_country
        order by reviews desc, origin_country
        limit {int(n)}
        """,
    )


def unplaced_origins(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """How many reviews have no origin country (``unknown``) or a blend's."""
    row = _frame(
        con,
        f"""
        select
            (count(*) filter (where origin_country is null))::integer as unknown,
            (count(*) filter (where origin_country = '{BLEND}'))::integer as blend
        from reviews
        """,
    ).row(0, named=True)
    return {"unknown": row["unknown"], BLEND: row["blend"]}


def top_roasters(con: duckdb.DuckDBPyConnection, n: int = 20) -> pl.DataFrame:
    """The ``n`` roasters with the most reviews.

    Columns: ``roaster, reviews, mean_rating, median_price_per_100g_real``.
    """
    return _frame(
        con,
        f"""
        select roaster, reviews, mean_rating, median_price_per_100g_real
        from roasters
        order by reviews desc, roaster
        limit {int(n)}
        """,
    )


def most_expensive(con: duckdb.DuckDBPyConnection, n: int = 25) -> pl.DataFrame:
    """The ``n`` dearest coffees per 100 g, ranked raw (small samples included).

    Columns: ``title, roaster, review_year, price_grams, price_per_100g_real,
    url``. The pack size is there because 20 g samples top the list.
    """
    return _frame(
        con,
        f"""
        select title, roaster, review_year, price_grams, price_per_100g_real, url
        from reviews
        where {PRICED}
        order by price_per_100g_real desc, slug
        limit {int(n)}
        """,
    )


def median_price_by_year(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Median price per 100 g by year.

    Columns: ``review_year, median_price_per_100g, reviews``.
    """
    return _frame(
        con,
        f"""
        select
            review_year,
            median(price_per_100g_real)::double as median_price_per_100g,
            count(*)::integer as reviews
        from reviews
        where {PRICED}
        group by review_year
        order by review_year
        """,
    )


def _score_columns() -> str:
    """Every score, with Agtron readings of suspect rows set to null."""
    return ", ".join(
        f"case when agtron_suspect then null else {name} end::double as {name}"
        if name in AGTRON
        else f"{name}::double as {name}"
        for name in SCORES
    )


def score_values(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Every score value, long: ``score, value`` (nulls and suspect Agtron dropped)."""
    wide = _frame(con, f"select {_score_columns()} from reviews")
    return (
        wide.unpivot(on=list(SCORES), variable_name="score", value_name="value")
        .drop_nulls("value")
        .select("score", "value")
    )


def suspect_agtron_count(con: duckdb.DuckDBPyConnection) -> int:
    """How many reviews' Agtron readings are left out as suspect."""
    [(count,)] = con.sql("select count(*) from reviews where agtron_suspect").fetchall()
    return int(count)


def price_and_scores(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Price per 100 g and every score, for reviews with a price on that scale.

    Columns: ``price_per_100g_real`` then ``SCORES``; scores may be null.
    """
    return _frame(
        con,
        f"select price_per_100g_real, {_score_columns()} from reviews where {PRICED}",
    )


def correlations(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Spearman correlation of each score with price per 100 g.

    Columns: ``score, spearman, reviews``; ``reviews`` counts the reviews
    with both values, and ``spearman`` is null when there are fewer than two.
    Spearman (ranks) suits ratings that bunch together and skewed prices.
    """
    frame = price_and_scores(con)
    rows = []
    for score in SCORES:
        pairs = frame.select("price_per_100g_real", score).drop_nulls()
        spearman = (
            pairs.select(
                pl.corr("price_per_100g_real", score, method="spearman")
            ).item()
            if pairs.height >= 2
            else None
        )
        rows.append({"score": score, "spearman": spearman, "reviews": pairs.height})
    return pl.DataFrame(
        rows, schema={"score": pl.String, "spearman": pl.Float64, "reviews": pl.Int64}
    )
