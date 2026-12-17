"""How much do the price findings depend on the model's choices? The tested checks.

The notebook ``notebooks/price_robustness.py`` tells the story; this module
holds the refits. Each check changes one choice of the base model M (see
``price_stats``) and reports the headline numbers again: the last year's
like-for-like index, some origins' premiums and Geisha's premium.
"""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import statsmodels.api as sm
from sklearn.linear_model import RidgeCV

from coffee_review.analysis.price_stats import (
    Fit,
    _design,
    _estimate,
    _premium_row,
    fit_base,
    origin_premiums,
    roaster_folds,
)
from coffee_review.analysis.price_trend import ALL_CONTROLS, Z_95, year_index

if TYPE_CHECKING:
    from collections.abc import Sequence

WATCHED = ("Hawaii", "Taiwan", "Yemen", "Panama")
"""The dearest origins in the published findings."""

PACK_EDGES = (100, 200, 300, 400, 600)
"""Pack-size bin edges in grams: under 100 g, 100–200 g, ..., 600 g and over."""

RIDGE_ALPHAS = np.logspace(-2, 4, 25)
"""Penalties ridge regression chooses from."""


def robustness_table(
    table: pl.DataFrame,
    *,
    origins: Sequence[str] = WATCHED,
    leave_out: int = 3,
) -> pl.DataFrame:
    """The headline numbers under each check, one row per check.

    Checks: as published; rating not held fixed; within roaster (a dummy
    per roaster); US-dollar prices only (no exchange-rate movement);
    sample packs dropped; and without each of the ``leave_out`` roasters
    with the most reviews.

    Returns:
        ``check, reviews, index, low, high`` (the last year's like-for-like
        index, 95% interval), ``geisha, geisha_low, geisha_high``, then one
        premium column per origin (NaN where the check can't estimate it).
    """
    no_rating = tuple(c for c in ALL_CONTROLS if c != "rating")
    biggest = (
        table.group_by("roaster")
        .len()
        .sort(["len", "roaster"], descending=[True, False])["roaster"]
        .head(leave_out)
        .to_list()
    )
    checks: list[tuple[str, pl.DataFrame, tuple[str, ...], bool]] = [
        ("As published", table, ALL_CONTROLS, False),
        ("Rating not held fixed", table, no_rating, False),
        ("Within roaster", table, ALL_CONTROLS, True),
        (
            "US-dollar prices only",
            table.filter(pl.col("price_currency") == "USD"),
            ALL_CONTROLS,
            False,
        ),
        (
            "Sample packs dropped",
            table.filter(pl.col("sample") == 0),
            ALL_CONTROLS,
            False,
        ),
        *(
            (
                f"Without {roaster}",
                table.filter(pl.col("roaster") != roaster),
                ALL_CONTROLS,
                False,
            )
            for roaster in biggest
        ),
    ]
    rows = []
    for name, subset, controls, within in checks:
        # Roaster dummies already fix the roaster's country.
        index_controls = tuple(
            c for c in controls if not (within and c == "roaster_country")
        )
        index = year_index(subset, index_controls, roaster_effects=within).row(
            -1, named=True
        )
        premiums = dict(
            origin_premiums(subset, roaster_effects=within, controls=controls)
            .select("origin", "premium")
            .iter_rows()
        )
        geisha = _flag_premium(
            subset, "geisha", controls=controls, roaster_effects=within
        )
        rows.append(
            {
                "check": name,
                "reviews": subset.height,
                "index": index["index"],
                "low": index["low"],
                "high": index["high"],
                "geisha": geisha["premium"],
                "geisha_low": geisha["low"],
                "geisha_high": geisha["high"],
                **{origin: premiums.get(origin, float("nan")) for origin in origins},
            }
        )
    return pl.DataFrame(rows)


def _flag_premium(
    table: pl.DataFrame,
    flag: str,
    *,
    controls: Sequence[str] = ALL_CONTROLS,
    roaster_effects: bool = False,
) -> dict[str, float]:
    fit = fit_base(table, roaster_effects=roaster_effects, controls=controls)
    i = fit.index(flag)
    if i is None:
        return dict.fromkeys(("premium", "low", "high"), float("nan"))
    contrast = np.zeros(len(fit.names))
    contrast[i] = 1.0
    estimate, se, _ = _estimate(fit, contrast)
    return _premium_row(estimate, se)


def pack_bands(
    grams: np.ndarray, edges: Sequence[float] = PACK_EDGES
) -> tuple[list[str], np.ndarray]:
    """Pack-size bands: their labels, and each pack's band index.

    A band includes its lower edge: 100 g is in "100–200 g". Labels run
    "under 100 g", "100–200 g", ..., "600 g and over".
    """
    bounds = [0.0, *edges, np.inf]
    labels = [
        f"under {edges[0]:g} g"
        if lo == 0
        else f"{lo:g} g and over"
        if np.isinf(hi)
        else f"{lo:g}–{hi:g} g"
        for lo, hi in itertools.pairwise(bounds)
    ]
    return labels, np.searchsorted(np.asarray(edges, dtype=float), grams, side="right")


def pack_bins(table: pl.DataFrame, edges: Sequence[float] = PACK_EDGES) -> pl.DataFrame:
    """Price per 100 g by pack-size bin, like for like, against the commonest bin.

    The base model with the pack controls (log grams and the sample flag)
    replaced by a dummy per bin, so the pack effect can take any shape.

    Returns:
        ``bin, reviews, premium, low, high, reference``, smallest bin first.
    """
    labels, band = pack_bands(table["log_grams"].exp().to_numpy(), edges)
    members = [band == i for i in range(len(labels))]
    counts = [int(m.sum()) for m in members]
    reference = int(np.argmax(counts))
    others = [i for i in range(len(labels)) if i != reference and counts[i] > 0]
    extra = np.column_stack([members[i].astype(float) for i in others])
    names = [f"bin={labels[i]}" for i in others]
    controls = tuple(c for c in ALL_CONTROLS if c != "pack")
    fit = fit_base(table, extra, names, controls=controls)
    rows = []
    for i, label in enumerate(labels):
        row: dict[str, object] = {
            "bin": label,
            "reviews": counts[i],
            "reference": i == reference,
        }
        j = fit.index(f"bin={label}")
        if i == reference:
            row |= {"premium": 0.0, "low": 0.0, "high": 0.0}
        elif j is None:
            row |= dict.fromkeys(("premium", "low", "high"), float("nan"))
        else:
            contrast = np.zeros(len(fit.names))
            contrast[j] = 1.0
            estimate, se, _ = _estimate(fit, contrast)
            row |= _premium_row(estimate, se)
        rows.append(row)
    return pl.DataFrame(rows).select(
        "bin", "reviews", "premium", "low", "high", "reference"
    )


def _squared_fit(table: pl.DataFrame, column: str) -> tuple[Fit, float]:
    values = table[column].cast(pl.Float64).to_numpy()
    mean = float(values.mean())
    extra = ((values - mean) ** 2)[:, None]
    return fit_base(table, extra, [f"{column}^2"]), mean


def curvature(table: pl.DataFrame, column: str) -> dict[str, float]:
    """The squared term of ``column`` (centred) added to the base model.

    Zero means the straight-line effect fits; the sign says whether the
    effect steepens (positive) or flattens (negative) further out.

    Returns:
        ``estimate, low, high, p`` on the log-price scale.
    """
    fit, _ = _squared_fit(table, column)
    i = fit.index(f"{column}^2")
    if i is None:
        return dict.fromkeys(("estimate", "low", "high", "p"), float("nan"))
    contrast = np.zeros(len(fit.names))
    contrast[i] = 1.0
    estimate, se, p = _estimate(fit, contrast)
    return {
        "estimate": estimate,
        "low": estimate - Z_95 * se,
        "high": estimate + Z_95 * se,
        "p": p,
    }


def slope_at(table: pl.DataFrame, column: str, points: Sequence[float]) -> pl.DataFrame:
    """The premium for one more unit of ``column`` at each point, allowing a curve.

    From the base model with ``column``'s squared term: the slope at ``x``
    is ``b + 2 c (x - mean)``.

    Returns:
        ``at, premium, low, high``.
    """
    fit, mean = _squared_fit(table, column)
    linear = fit.index(column)
    squared = fit.index(f"{column}^2")
    rows = []
    for x in points:
        contrast = np.zeros(len(fit.names))
        if linear is not None:
            contrast[linear] = 1.0
        if squared is not None:
            contrast[squared] = 2.0 * (x - mean)
        estimate, se, _ = _estimate(fit, contrast)
        rows.append({"at": float(x), **_premium_row(estimate, se)})
    return pl.DataFrame(rows)


def origin_seller_jackknife(
    table: pl.DataFrame, origin: str, *, sellers: int = 4
) -> pl.DataFrame:
    """An origin's premium refitted without each of its biggest sellers in turn.

    When a few roasters sell most of an origin's coffees, its premium rests
    on them; this shows how far it moves if any one were missing.

    Returns:
        ``dropped, reviews_dropped, premium, low, high``, biggest seller first.
    """
    top = (
        table.filter(pl.col("origin") == origin)
        .group_by("roaster")
        .len()
        .sort(["len", "roaster"], descending=[True, False])
        .head(sellers)
    )
    rows = []
    for roaster, count in top.iter_rows():
        premiums = origin_premiums(table.filter(pl.col("roaster") != roaster))
        row = premiums.filter(pl.col("origin") == origin)
        values = (
            row.select("premium", "low", "high").row(0, named=True)
            if row.height
            else dict.fromkeys(("premium", "low", "high"), float("nan"))
        )
        rows.append({"dropped": roaster, "reviews_dropped": count, **values})
    return pl.DataFrame(rows)


def heldout_r2_ridge(
    table: pl.DataFrame,
    indicators: np.ndarray,
    *,
    folds: int = 5,
    seed: int = 0,
) -> pl.DataFrame:
    """Out-of-sample R², with and without the keywords, fitted by ridge regression.

    Like ``price_stats.heldout_r2``, but each fold's model is a ridge
    regression whose penalty is chosen on the training folds, so many
    keyword columns can't win or lose by overfitting alone.

    Returns:
        ``fold, r2_base, r2_keywords``.
    """
    y = table["log_price"].to_numpy()
    base, _ = _design(table)
    names = [f"kw{j}" for j in range(indicators.shape[1])]
    full, _ = _design(table, indicators, names)
    assignment = roaster_folds(table, folds=folds, seed=seed)

    def r2(design: np.ndarray, test: np.ndarray) -> float:
        # Column 0 is the intercept; ridge fits its own, unpenalised.
        model = RidgeCV(alphas=RIDGE_ALPHAS).fit(design[~test, 1:], y[~test])
        residual = y[test] - model.predict(design[test, 1:])
        spread = y[test] - y[test].mean()
        return float(1 - residual @ residual / (spread @ spread))

    rows = []
    for fold in range(folds):
        test = assignment == fold
        rows.append(
            {"fold": fold, "r2_base": r2(base, test), "r2_keywords": r2(full, test)}
        )
    return pl.DataFrame(rows)


def median_regression_check(
    table: pl.DataFrame, metrics: Sequence[str]
) -> pl.DataFrame:
    """Base-model coefficients by OLS and by median regression, side by side.

    Heavy tails pull a mean (OLS) more than a median; close values mean the
    findings don't rest on the extremes.

    Returns:
        ``metric, ols, median`` on the log-price scale (NaN if dropped).
    """
    design, names = _design(table)
    y = table["log_price"].to_numpy()
    ols = sm.OLS(y, design).fit().params
    median = sm.QuantReg(y, design).fit(q=0.5, max_iter=5000).params
    rows = []
    for metric in metrics:
        i = names.index(metric) if metric in names else None
        rows.append(
            {
                "metric": metric,
                "ols": float(ols[i]) if i is not None else float("nan"),
                "median": float(median[i]) if i is not None else float("nan"),
            }
        )
    return pl.DataFrame(rows)
