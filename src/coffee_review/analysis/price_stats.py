"""Which origins, metrics and words carry a price premium? The tested parts of M9d.

The notebook ``notebooks/price_statistics.py`` tells the story; this module
holds the steps whose mistakes would turn into findings. Every model is the
base model M of the price analysis: log real price per 100 g on year dummies
and all the controls, fitted by OLS with standard errors clustered by
roaster. A coefficient ``b`` is reported as a premium of ``exp(b) - 1``.

Many premiums are tested at once, so each family (origins, metrics,
keywords) is corrected with Benjamini–Hochberg.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import statsmodels.api as sm
from scipy.stats import chi2, norm

from coffee_review.analysis.price_trend import (
    ALL_CONTROLS,
    FIRST_YEAR,
    Z_95,
    _commonest,
    _stack,
    design_matrix,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

POOLS = frozenset({"Other", "Blend or unknown"})
"""Origin levels that are pools, not countries: left out of the average."""

MIN_KEYWORD_REVIEWS = 50
"""A keyword is tested if at least this many priced reviews have it, and lack it."""


@dataclass(frozen=True)
class Fit:
    """An OLS fit: coefficients, their clustered covariance, and column names."""

    params: np.ndarray
    cov: np.ndarray
    names: list[str]
    nobs: int

    def index(self, name: str) -> int | None:
        """The position of a column, or None if it was dropped."""
        return self.names.index(name) if name in self.names else None


def benjamini_hochberg(p: np.ndarray) -> np.ndarray:
    """Benjamini–Hochberg adjusted p-values; NaNs stay NaN and aren't counted."""
    adjusted = np.full(p.shape, np.nan)
    present = np.flatnonzero(~np.isnan(p))
    if present.size == 0:
        return adjusted
    values = p[present]
    order = np.argsort(values)
    m = values.size
    scaled = values[order] * m / np.arange(1, m + 1)
    monotone = np.minimum.accumulate(scaled[::-1])[::-1]
    result = np.empty(m)
    result[order] = np.minimum(monotone, 1.0)
    adjusted[present] = result
    return adjusted


def _base_year(table: pl.DataFrame) -> int:
    years = set(table["year"].to_list())
    return FIRST_YEAR if FIRST_YEAR in years else min(years)


def fit_base(
    table: pl.DataFrame,
    extra: np.ndarray | None = None,
    extra_names: Sequence[str] = (),
    *,
    roaster_effects: bool = False,
) -> Fit:
    """The base model M, optionally with roaster dummies and extra columns.

    Columns: intercept, a dummy per non-base year, the controls (without
    ``roaster_country`` when ``roaster_effects``, since roaster dummies
    determine it), roaster dummies if asked, then ``extra``. Columns that are
    constant are dropped, so they can't make the fit singular.
    """
    base = _base_year(table)
    years = sorted(set(table["year"].to_list()) - {base})
    columns: list[np.ndarray] = [
        (table["year"] == year).cast(pl.Float64).to_numpy() for year in years
    ]
    names = [f"year={year}" for year in years]
    controls = [
        c for c in ALL_CONTROLS if not (roaster_effects and c == "roaster_country")
    ]
    control_matrix, control_names = design_matrix(table, controls)
    columns += list(control_matrix.T)
    names += control_names
    roasters = table["roaster"].fill_null("Unknown")
    if roaster_effects:
        for level in sorted(set(roasters.to_list()) - {_commonest(roasters)}):
            columns.append((roasters == level).cast(pl.Float64).to_numpy())
            names.append(f"roaster={level}")
    if extra is not None:
        columns += list(np.asarray(extra, dtype=np.float64).T)
        names += list(extra_names)
    kept = [i for i, values in enumerate(columns) if np.ptp(values) > 0]
    design = np.column_stack(
        [np.ones((table.height, 1)), _stack([columns[i] for i in kept], table.height)]
    )
    groups = np.unique(roasters.to_numpy(), return_inverse=True)[1]
    fit = sm.OLS(table["log_price"].to_numpy(), design).fit(
        cov_type="cluster", cov_kwds={"groups": groups}
    )
    return Fit(
        params=np.asarray(fit.params),
        cov=np.asarray(fit.cov_params()),
        names=["const", *(names[i] for i in kept)],
        nobs=table.height,
    )


def _estimate(fit: Fit, contrast: np.ndarray) -> tuple[float, float, float]:
    """A linear contrast of the coefficients: estimate, standard error, p."""
    estimate = float(contrast @ fit.params)
    se = float(np.sqrt(max(contrast @ fit.cov @ contrast, 0.0)))
    p = float(2 * norm.sf(abs(estimate / se))) if se > 0 else float("nan")
    return estimate, se, p


def _premium_row(estimate: float, se: float, *, base: float = np.e) -> dict[str, float]:
    """A log-scale estimate as a premium with its 95% interval."""
    return {
        "premium": float(base**estimate - 1),
        "low": float(base ** (estimate - Z_95 * se) - 1),
        "high": float(base ** (estimate + Z_95 * se) - 1),
    }


def origin_premiums(
    table: pl.DataFrame, *, roaster_effects: bool = False
) -> pl.DataFrame:
    """Each origin's premium over the average named origin, like for like.

    The average is the unweighted mean of the named countries' effects (every
    level but the ``POOLS``), the regression's reference level counting as 0.

    Returns:
        ``origin, premium, low, high, p, p_adjusted, pooled, reviews``, one
        row per origin level, sorted by premium.
    """
    fit = fit_base(table, roaster_effects=roaster_effects)
    counts = dict(table.group_by("origin").len().iter_rows())
    levels = sorted(counts)
    named = [level for level in levels if level not in POOLS]

    def vector(level: str) -> np.ndarray:
        v = np.zeros(len(fit.names))
        i = fit.index(f"origin={level}")
        if i is not None:
            v[i] = 1.0
        return v

    average = sum((vector(level) for level in named), np.zeros(len(fit.names)))
    average = average / max(len(named), 1)
    rows = []
    for level in levels:
        estimate, se, p = _estimate(fit, vector(level) - average)
        rows.append(
            {
                "origin": level,
                **_premium_row(estimate, se),
                "p": p,
                "pooled": level in POOLS,
                "reviews": counts[level],
            }
        )
    frame = pl.DataFrame(rows)
    return (
        frame.with_columns(
            p_adjusted=pl.Series(benjamini_hochberg(frame["p"].to_numpy()))
        )
        .select(
            "origin", "premium", "low", "high", "p", "p_adjusted", "pooled", "reviews"
        )
        .sort("premium")
    )


def origin_test(table: pl.DataFrame) -> tuple[float, int, float]:
    """A Wald test, with the clustered covariance, that origin doesn't matter.

    Returns:
        The chi-square statistic, its degrees of freedom and the p-value.
    """
    fit = fit_base(table)
    idx = [i for i, name in enumerate(fit.names) if name.startswith("origin=")]
    b = fit.params[idx]
    v = fit.cov[np.ix_(idx, idx)]
    statistic = float(b @ np.linalg.pinv(v) @ b)
    return statistic, len(idx), float(chi2.sf(statistic, len(idx)))


def metric_premiums(table: pl.DataFrame) -> pl.DataFrame:
    """What each metric is worth, like for like, in the base model.

    Rating is per point; ``log_grams`` is reported as the premium for
    doubling the pack size (``2**b - 1``); categories against their commonest
    level. Constant columns were dropped by the fit and don't appear.

    Returns:
        ``metric, premium, low, high, p, p_adjusted``.
    """
    fit = fit_base(table)
    rows = []
    for i, name in enumerate(fit.names):
        if name == "const" or name.startswith(("year=", "origin=")):
            continue
        contrast = np.zeros(len(fit.names))
        contrast[i] = 1.0
        estimate, se, p = _estimate(fit, contrast)
        if name == "log_grams":
            rows.append(
                {
                    "metric": "doubling pack size",
                    **_premium_row(estimate, se, base=2.0),
                    "p": p,
                }
            )
        else:
            rows.append({"metric": name, **_premium_row(estimate, se), "p": p})
    frame = pl.DataFrame(rows)
    return frame.with_columns(
        p_adjusted=pl.Series(benjamini_hochberg(frame["p"].to_numpy()))
    )
