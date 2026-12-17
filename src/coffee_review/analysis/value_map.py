"""Which coffees are priced above or below typical? The tested parts of the value map.

The notebook ``notebooks/value_map.py`` tells the story. Two views, each a
median regression of log real price per 100 g:

- against rating: typical for a coffee of this rating and pack size;
- against origin: typical for a coffee from this origin, at this rating and
  pack size.

Rating enters as a curve (centred rating and its square); pack size as the
``BAND_EDGES`` bands, against the commonest band. A coffee's
``vs_*`` is ``exp(log_price - typical) - 1``: +0.45 is 45% above typical.
Medians, not means, so a few extreme prices don't move what's typical.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import statsmodels.api as sm

from coffee_review.analysis.findings import MIN_PRICED
from coffee_review.analysis.price_robustness import pack_bands
from coffee_review.analysis.price_stats import _independent
from coffee_review.analysis.price_trend import (
    _stack,
    design_matrix,
    load_priced,
    model_table,
)

if TYPE_CHECKING:
    import duckdb

BAND_EDGES = (30, 100, 200, 300, 400, 600)
"""Pack-size bands for "typical": ``PACK_EDGES`` with sample vials (under
30 g, $100-600 per 100 g) split from small bags, so vials don't set a 3.5 oz
bag's typical price."""

LINE_FROM = 0.01
"""The typical line is drawn from this quantile of ratings up to the top."""

POOLED = "Other"
"""The origin level that pools small origins."""


@dataclass(frozen=True)
class ValueMap:
    """Each coffee against typical, and the typical line for the commonest pack band.

    ``coffees``: ``slug, roaster, year, origin, rating, grams, price, band,
    typical_rating, vs_rating, typical_origin, vs_origin`` (prices in real
    dollars per 100 g; ``value_map`` adds ``title`` after ``slug``).
    ``line``: ``rating, typical`` at each whole rating from the 1st percentile
    up, in pack band ``band``.
    """

    coffees: pl.DataFrame
    line: pl.DataFrame
    band: str


def value_map(con: duckdb.DuckDBPyConnection) -> ValueMap | None:
    """The value map from gold, with titles, or None when it can't be fitted."""
    priced = load_priced(con)
    result = value_from_table(model_table(priced))
    if result is None:
        return None
    coffees = result.coffees.join(
        priced.select("slug", "title"), on="slug", how="left"
    ).select("slug", "title", *result.coffees.columns[1:])
    return ValueMap(coffees, result.line, result.band)


def value_from_table(table: pl.DataFrame) -> ValueMap | None:
    """The value map from a ``model_table``, or None when it's too thin to fit."""
    if table.height < MIN_PRICED or table["rating"].n_unique() < 3:
        return None
    labels, band = pack_bands(table["log_grams"].exp().to_numpy(), BAND_EDGES)
    reference = int(np.bincount(band, minlength=len(labels)).argmax())
    centre = float(table["rating"].mean())  # type: ignore[arg-type]
    log_price = table["log_price"].to_numpy()
    try:
        rating_fit = _Fit.median(table, band, reference, centre, log_price)
        origin_fit = _Fit.median(
            table, band, reference, centre, log_price, with_origin=True
        )
    except ValueError, np.linalg.LinAlgError:
        return None
    typical_rating = rating_fit.predicted
    typical_origin = origin_fit.predicted
    coffees = table.select(
        "slug",
        "roaster",
        "year",
        "origin",
        "rating",
        pl.col("log_grams").exp().alias("grams"),
        pl.col("log_price").exp().alias("price"),
    ).with_columns(
        band=pl.Series([labels[i] for i in band]),
        typical_rating=pl.Series(np.exp(typical_rating)),
        vs_rating=pl.Series(np.exp(log_price - typical_rating) - 1),
        typical_origin=pl.Series(np.exp(typical_origin)),
        vs_origin=pl.Series(np.exp(log_price - typical_origin) - 1),
    )
    # The line starts at the 1st percentile: below it there are too few
    # coffees for the curve to mean anything (it bends back up).
    ratings = table["rating"].to_numpy()
    grid = np.arange(
        math.floor(np.quantile(ratings, LINE_FROM)), math.ceil(ratings.max()) + 1.0
    )
    line = pl.DataFrame(
        {
            "rating": grid.astype(int),
            "typical": np.exp(rating_fit.line(grid, centre)),
        }
    )
    return ValueMap(coffees, line, labels[reference])


@dataclass(frozen=True)
class _Fit:
    """A median regression's coefficients by column name, and its fitted values."""

    params: dict[str, float]
    predicted: np.ndarray

    @classmethod
    def median(
        cls,
        table: pl.DataFrame,
        band: np.ndarray,
        reference: int,
        centre: float,
        log_price: np.ndarray,
        *,
        with_origin: bool = False,
    ) -> _Fit:
        rating = table["rating"].to_numpy() - centre
        columns = [np.ones(table.height), rating, rating**2]
        names = ["const", "rating", "rating2"]
        for i in sorted(set(band.tolist()) - {reference}):
            columns.append((band == i).astype(float))
            names.append(f"band={i}")
        if with_origin:
            matrix, origin_names = design_matrix(table, ["origin"])
            columns += list(matrix.T)
            names += origin_names
        design = _stack(columns, table.height)
        kept = _independent(design)
        design = design[:, kept]
        fit = sm.QuantReg(log_price, design).fit(q=0.5, max_iter=5000)
        params = dict(zip([names[i] for i in kept], fit.params, strict=True))
        return cls(params, design @ fit.params)

    def line(self, ratings: np.ndarray, centre: float) -> np.ndarray:
        """Typical log price at each rating, in the reference pack band."""
        x = ratings - centre
        return (
            self.params.get("const", 0.0)
            + self.params.get("rating", 0.0) * x
            + self.params.get("rating2", 0.0) * x**2
        )


def extremes(
    coffees: pl.DataFrame, column: str, n: int = 10
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The ``n`` coffees furthest above typical, and the ``n`` furthest below."""
    return (
        coffees.sort(column, descending=True).head(n),
        coffees.sort(column).head(n),
    )


def origin_label(origin: str) -> str:
    """How an origin reads in a list: the pool of small origins says so."""
    return f"{POOLED} (pooled)" if origin == POOLED else origin
