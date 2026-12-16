"""The price findings, ready for the dashboard's Findings page.

The page (``dashboard/index.qmd``) calls :func:`price_findings` once and lays
out what it returns. Every number is refitted from gold at render time, and
every takeaway sentence is computed with a wording for each outcome, so the
page stays true when the pipeline is re-run.

The models need a real amount of data. CI renders the dashboard from a tiny
synthetic gold database, so when the data is too thin this returns None and
the page shows a note instead.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import polars as pl

from coffee_review.analysis.price_stats import (
    FDR,
    POOLS,
    metric_premiums,
    origin_premiums,
)
from coffee_review.analysis.price_trend import (
    ALL_CONTROLS,
    FIRST_YEAR,
    interval_reading,
    load_priced,
    model_table,
    year_index,
)

if TYPE_CHECKING:
    import duckdb

MIN_PRICED = 500
"""Fewer priced reviews than this, and the page shows a note, not findings."""

DEAR = 0.25
"""A named origin at least this far above the average, like for like, is dear."""

_FLAG_LABELS = {
    "geisha": "Geisha",
    "other_rare_variety": "Another rare variety",
    "natural": "Natural process",
    "washed": "Washed process",
    "honey_process": "Honey process",
    "anaerobic": "Anaerobic process",
    "experimental": "Experimental process",
}


@dataclass(frozen=True)
class PriceFindings:
    """What the Findings page shows.

    Attributes:
        index: ``year, raw, like_for_like, low, high``; 2010 = 100. ``raw`` is
            the median real price per 100 g relative to 2010's.
        origins: ``origin, raw, like_for_like, low, high, pooled, finding``.
            ``raw`` holds only the year fixed; ``like_for_like`` holds
            everything. ``finding`` means the like-for-like premium survives
            the correction.
        features: ``feature, premium, low, high``, the metrics whose
            premium survives the correction, sorted by premium.
        takeaways: Four computed sentences.
    """

    index: pl.DataFrame
    origins: pl.DataFrame
    features: pl.DataFrame
    takeaways: list[str]


def price_findings(con: duckdb.DuckDBPyConnection) -> PriceFindings | None:
    """The findings from gold, or None when there's too little data to fit."""
    return findings_from_table(model_table(load_priced(con)))


def findings_from_table(table: pl.DataFrame) -> PriceFindings | None:
    """The findings from a ``model_table``, or None when it's too thin."""
    if table.height < MIN_PRICED or FIRST_YEAR not in set(table["year"].to_list()):
        return None
    try:
        index = _index(table)
        full = origin_premiums(table)
        origins = _origins(table, full)
        metrics = metric_premiums(table)
        features = _features(metrics)
        takeaways = [
            _rise(index),
            _dearest(origins),
            _pack(table, origins),
            _features_sentence(metrics),
        ]
    except ValueError, np.linalg.LinAlgError:
        # A model that can't be fitted must not stop the site building: the
        # page shows its thin-data note instead.
        return None
    return PriceFindings(index, origins, features, takeaways)


def _index(table: pl.DataFrame) -> pl.DataFrame:
    medians = (
        table.group_by("year")
        .agg(pl.col("log_price").exp().median().alias("median"))
        .sort("year")
    )
    base = medians.filter(pl.col("year") == FIRST_YEAR)["median"][0]
    like = year_index(table, ALL_CONTROLS)
    return (
        medians.select("year", (100 * pl.col("median") / base).alias("raw"))
        .join(
            like.select("year", pl.col("index").alias("like_for_like"), "low", "high"),
            on="year",
        )
        .with_columns(pl.col("year").cast(pl.Int64))
        .sort("year")
    )


def _origins(table: pl.DataFrame, full: pl.DataFrame) -> pl.DataFrame:
    raw = origin_premiums(table, controls=("origin",)).select(
        "origin", pl.col("premium").alias("raw")
    )
    return (
        full.join(raw, on="origin")
        .select(
            "origin",
            "raw",
            pl.col("premium").alias("like_for_like"),
            "low",
            "high",
            "pooled",
            (pl.col("p_adjusted") <= FDR).fill_null(False).alias("finding"),
        )
        .sort("like_for_like", descending=True, nulls_last=True)
    )


def _label(metric: str) -> str:
    if metric == "rating":
        return "One rating point"
    if metric == "doubling pack size":
        return "Doubling the pack size"
    if metric == "sample":
        return "Sample-size pack"
    if metric.startswith("roast="):
        return f"{metric.removeprefix('roast=')} roast"
    if metric.startswith("roaster_country="):
        return f"Roaster in {metric.removeprefix('roaster_country=')}"
    return _FLAG_LABELS.get(metric, metric.replace("_", " "))


def _features(metrics: pl.DataFrame) -> pl.DataFrame:
    found = metrics.filter(pl.col("p_adjusted") <= FDR)
    return found.select(
        pl.col("metric").map_elements(_label, return_dtype=pl.String).alias("feature"),
        "premium",
        "low",
        "high",
    ).sort("premium", descending=True)


def _rise(index: pl.DataFrame) -> str:
    first = index.row(0, named=True)
    last = index.row(-1, named=True)
    raw = last["raw"] / 100 - 1
    like = last["like_for_like"] / 100 - 1
    interval = f"{last['low'] / 100 - 1:+.1%} to {last['high'] / 100 - 1:+.1%}"
    opening = (
        f"The median price per 100 g of reviewed coffee changed by {raw:+.0%} "
        f"from {first['year']} to {last['year']}, after inflation."
    )
    reading = interval_reading(last["low"], last["high"])
    if reading == "above":
        return f"{opening} Like for like, coffee got dearer: {like:+.0%} ({interval})."
    mix = (
        " The rise in the median is in which coffees were reviewed."
        if raw > 0 and last["raw"] > last["high"]
        else ""
    )
    if reading == "below":
        return (
            f"{opening} Like for like, coffee got cheaper: {like:+.0%} "
            f"({interval}).{mix}"
        )
    return (
        f"{opening} Like for like, there's no clear change: {like:+.0%} "
        f"({interval}).{mix}"
    )


def _named(origins: pl.DataFrame) -> pl.DataFrame:
    return origins.filter(
        ~pl.col("origin").is_in(list(POOLS)) & pl.col("like_for_like").is_not_nan()
    )


def _dearest(origins: pl.DataFrame) -> str:
    named = _named(origins)
    found = named.filter("finding")
    if found.height == 0:
        return (
            "No origin's price differs clearly from the average origin once "
            "everything else is held fixed."
        )
    opening = (
        f"Origin matters: {found.height} of {named.height} named origins differ "
        f"clearly from the average origin, like for like."
    )
    top = found.sort("like_for_like", descending=True).row(0, named=True)
    if top["like_for_like"] <= 0:
        return f"{opening} Every one of them is cheaper than average."
    return f"{opening} The dearest is {top['origin']}, at {top['like_for_like']:+.0%}."


def _pack(table: pl.DataFrame, origins: pl.DataFrame) -> str:
    dear = (
        _named(origins)
        .filter(pl.col("finding") & (pl.col("like_for_like") > DEAR))["origin"]
        .to_list()
    )
    if not dear:
        return (
            "No origin is far dearer than the rest, so there's no large origin "
            "premium for bag size to explain."
        )

    def mean_premium(controls: tuple[str, ...]) -> float:
        premiums = origin_premiums(table, controls=controls).filter(
            pl.col("origin").is_in(dear)
        )
        return float(premiums["premium"].mean())  # type: ignore[arg-type]

    before = mean_premium(("origin", "rating"))
    after = mean_premium(("origin", "rating", "pack"))
    one = len(dear) == 1
    names = dear[0] if one else ", ".join(dear[:-1]) + " and " + dear[-1]
    its = "its premium" if one else "their premiums"
    if after < 0.75 * before:
        change = (
            f"Small bags cost more per gram, and "
            f"{'this origin is' if one else 'these origins are'} sold in them: "
            f"holding pack size fixed shrinks {its} a lot"
        )
    elif after > 1.25 * before:
        change = f"Holding pack size fixed raises {its}"
    else:
        change = f"Holding pack size fixed barely changes {its}"
    average = "" if one else " on average"
    return (
        f"The {'dearest origin is' if one else 'dearest origins are'} {names}. "
        f"{change}, from {before:+.0%} to {after:+.0%}{average}."
    )


def _features_sentence(metrics: pl.DataFrame) -> str:
    rows = {r["metric"]: r for r in metrics.iter_rows(named=True)}

    def found(metric: str) -> dict[str, float] | None:
        row = rows.get(metric)
        return row if row is not None and row["p_adjusted"] <= FDR else None

    geisha = found("geisha")
    rating = found("rating")
    parts = [
        f"Geisha carries a premium of {geisha['premium']:+.0%}, like for like"
        if geisha
        else "Geisha's premium isn't clear once everything else is held fixed",
        f"each rating point adds {rating['premium']:+.1%}"
        if rating
        else "the rating's premium isn't clear",
    ]
    return f"{parts[0]}, and {parts[1]}."
