"""Why did coffee prices rise? The tested parts of the M9b analysis.

The notebook ``notebooks/price_over_time.py`` tells the story; this module
holds the steps whose mistakes would turn into findings: which reviews count,
how features are built, the like-for-like price index, and the decomposition
of the rise.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from coffee_review.analysis.flags import FLAGS, price_flags

if TYPE_CHECKING:
    from collections.abc import Mapping

    import duckdb

FIRST_YEAR = 2010
"""Priced reviews start in 2009 with a single review; the analysis starts here."""

CONTROL_GROUPS: Mapping[str, tuple[str, ...]] = {
    "origin": ("origin",),
    "roaster_country": ("roaster_country",),
    "pack": ("log_grams", "sample"),
    "variety_process": FLAGS,
    "roast": ("roast",),
    "rating": ("rating",),
}
"""Control groups by name, each with the model-table columns it adds."""

ALL_CONTROLS: tuple[str, ...] = tuple(CONTROL_GROUPS)
CATEGORICAL: tuple[str, ...] = ("origin", "roaster_country", "roast")
"""Model-table columns that enter a regression as one-hot dummies."""

SAMPLE_GRAMS = 100.0
"""Packs smaller than this are flagged as samples."""

KEPT_ROASTER_COUNTRIES = ("Taiwan", "United States")


def load_priced(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Priced reviews from ``FIRST_YEAR`` on, with their notes keywords.

    Priced means the price converted and has a per-100 g real price. Each
    review's ``notes_keywords`` is the sorted list of its notes-field
    keywords (empty when it has none); review text is never read.
    """
    frame: pl.DataFrame = con.sql(
        """
        with notes as (
            select slug, list(distinct keyword order by keyword) as keywords
            from review_keywords
            where field = 'notes'
            group by slug
        )
        select
            r.slug, r.title, r.roaster, r.roaster_country, r.origin_country,
            r.roast_level, r.review_year, r.rating, r.price_grams,
            r.price_per_100g_real, r.price_currency,
            coalesce(n.keywords, []::varchar[]) as notes_keywords
        from reviews r
        left join notes n using (slug)
        where r.price_conversion = 'converted'
          and r.price_per_100g_real is not null
          and r.review_year >= ?
        order by r.slug
        """,
        params=[FIRST_YEAR],
    ).pl()
    return frame


def model_table(frame: pl.DataFrame, *, min_country_reviews: int = 30) -> pl.DataFrame:
    """The regression input: log price, pooled categories, pack features, flags.

    Args:
        frame: ``load_priced`` output.
        min_country_reviews: Origins with fewer reviews than this (in
            ``frame``) are pooled as ``Other``. Null and ``Multiple`` origins
            become ``Blend or unknown``.

    Returns:
        One row per review: ``slug, roaster, year, price_currency, log_price,
        origin, roaster_country, roast, log_grams, sample, rating`` and the
        ``FLAGS`` columns as 0.0 / 1.0.
    """
    blend = pl.col("origin_country").is_null() | (
        pl.col("origin_country") == "Multiple"
    )
    counts = pl.len().over("origin_country")
    origin = (
        pl.when(blend)
        .then(pl.lit("Blend or unknown"))
        .when(counts < min_country_reviews)
        .then(pl.lit("Other"))
        .otherwise(pl.col("origin_country"))
    )
    roaster_country = (
        pl.when(pl.col("roaster_country").is_in(KEPT_ROASTER_COUNTRIES))
        .then(pl.col("roaster_country"))
        .otherwise(pl.lit("Other"))
    )
    return price_flags(frame).select(
        "slug",
        "roaster",
        pl.col("review_year").alias("year"),
        "price_currency",
        pl.col("price_per_100g_real").log().alias("log_price"),
        origin.alias("origin"),
        roaster_country.alias("roaster_country"),
        pl.col("roast_level").fill_null("Unknown").alias("roast"),
        pl.col("price_grams").log().alias("log_grams"),
        (pl.col("price_grams") < SAMPLE_GRAMS).cast(pl.Float64).alias("sample"),
        pl.col("rating").cast(pl.Float64),
        *(pl.col(flag).cast(pl.Float64) for flag in FLAGS),
    )
