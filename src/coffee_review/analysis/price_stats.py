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
from sklearn.model_selection import GroupKFold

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

FDR = 0.05
"""The Benjamini–Hochberg false discovery rate: adjusted p at most this is a finding."""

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


def _design(
    table: pl.DataFrame,
    extra: np.ndarray | None = None,
    extra_names: Sequence[str] = (),
    *,
    roaster_effects: bool = False,
    controls: Sequence[str] = ALL_CONTROLS,
) -> tuple[np.ndarray, list[str]]:
    """The base model's design matrix and column names, intercept first.

    Columns: intercept, a dummy per non-base year, the controls (without
    ``roaster_country`` when ``roaster_effects``, since roaster dummies
    determine it), roaster dummies if asked, then ``extra``. A column that the
    columns before it already explain (a constant, a duplicate) is dropped, so
    it can't make the fit singular.
    """
    base = _base_year(table)
    years = sorted(set(table["year"].to_list()) - {base})
    columns: list[np.ndarray] = [np.ones(table.height)]
    names = ["const"]
    columns += [(table["year"] == year).cast(pl.Float64).to_numpy() for year in years]
    names += [f"year={year}" for year in years]
    kept_controls = [
        c for c in controls if not (roaster_effects and c == "roaster_country")
    ]
    control_matrix, control_names = design_matrix(table, kept_controls)
    columns += list(control_matrix.T)
    names += control_names
    if roaster_effects:
        roasters = table["roaster"].fill_null("Unknown")
        for level in sorted(set(roasters.to_list()) - {_commonest(roasters)}):
            columns.append((roasters == level).cast(pl.Float64).to_numpy())
            names.append(f"roaster={level}")
    if extra is not None:
        columns += list(np.asarray(extra, dtype=np.float64).T)
        names += list(extra_names)
    matrix = _stack(columns, table.height)
    kept = _independent(matrix)
    return matrix[:, kept], [names[i] for i in kept]


def _independent(matrix: np.ndarray, tol: float = 1e-8) -> list[int]:
    """Columns not explained by the columns before them, in order.

    In an unpivoted QR, ``|R[j, j]|`` is the part of column j that the earlier
    columns can't reach; near zero (relative to the column's size) means it
    adds nothing.
    """
    r = np.linalg.qr(matrix, mode="r")
    norms = np.linalg.norm(matrix, axis=0)
    diagonal = np.abs(np.diag(r))
    return [j for j in range(matrix.shape[1]) if diagonal[j] > tol * max(norms[j], 1.0)]


def _clusters(table: pl.DataFrame) -> np.ndarray:
    roasters = table["roaster"].fill_null("Unknown").to_numpy()
    return np.unique(roasters, return_inverse=True)[1]


def fit_base(
    table: pl.DataFrame,
    extra: np.ndarray | None = None,
    extra_names: Sequence[str] = (),
    *,
    roaster_effects: bool = False,
    controls: Sequence[str] = ALL_CONTROLS,
) -> Fit:
    """The base model M, optionally with roaster dummies and extra columns.

    OLS on :func:`_design`'s columns, with standard errors clustered by
    roaster. Dropped columns are absent from ``names``.
    """
    design, names = _design(
        table, extra, extra_names, roaster_effects=roaster_effects, controls=controls
    )
    fit = sm.OLS(table["log_price"].to_numpy(), design).fit(
        cov_type="cluster", cov_kwds={"groups": _clusters(table)}
    )
    return Fit(
        params=np.asarray(fit.params),
        cov=np.asarray(fit.cov_params()),
        names=names,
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
    table: pl.DataFrame,
    *,
    roaster_effects: bool = False,
    controls: Sequence[str] = ALL_CONTROLS,
) -> pl.DataFrame:
    """Each origin's premium over the average named origin, like for like.

    The average is the unweighted mean of the named countries' effects (every
    level but the ``POOLS``), the regression's reference level counting as 0.
    ``controls`` defaults to all of them; fewer show how much of each
    premium the left-out controls explain. It must include ``origin``.

    A level the model can't estimate is NaN and left out of the average: its
    column was dropped, or (within roasters) no roaster sells it alongside
    another origin, so a roaster's own effect would pass for the origin's.

    Returns:
        ``origin, premium, low, high, p, p_adjusted, pooled, reviews``, one
        row per origin level, sorted by premium.
    """
    if "origin" not in controls:
        msg = "controls must include 'origin' to measure origin premiums"
        raise ValueError(msg)
    fit = fit_base(table, roaster_effects=roaster_effects, controls=controls)
    counts = dict(table.group_by("origin").len().iter_rows())
    levels = sorted(counts)
    reference = _commonest(table["origin"])
    estimable = {
        level
        for level in levels
        if level == reference or fit.index(f"origin={level}") is not None
    }
    if roaster_effects:
        estimable &= _sold_alongside_another_origin(table)
    named = [level for level in levels if level not in POOLS and level in estimable]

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
        if level in estimable:
            estimate, se, p = _estimate(fit, vector(level) - average)
            premium = _premium_row(estimate, se)
        else:
            p = float("nan")
            premium = dict.fromkeys(("premium", "low", "high"), float("nan"))
        rows.append(
            {
                "origin": level,
                **premium,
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


def _sold_alongside_another_origin(table: pl.DataFrame) -> set[str]:
    """Origins sold by at least one roaster that also sells another origin."""
    multi = (
        table.with_columns(pl.col("roaster").fill_null("Unknown"))
        .group_by("roaster")
        .agg(pl.col("origin").unique())
        .filter(pl.col("origin").list.len() > 1)
    )
    return set(multi["origin"].explode().to_list())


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


def keyword_indicators(
    table: pl.DataFrame,
    pairs: pl.DataFrame,
    *,
    min_reviews: int = MIN_KEYWORD_REVIEWS,
) -> tuple[np.ndarray, list[str], list[int]]:
    """0/1 keyword columns in ``table``'s row order, for the eligible keywords.

    A keyword is eligible when at least ``min_reviews`` rows of ``table`` have
    it and at least ``min_reviews`` don't. ``pairs`` holds ``slug, keyword``.

    Returns:
        The matrix, the eligible keywords (sorted) and their review counts.
    """
    row_of = {slug: i for i, slug in enumerate(table["slug"].to_list())}
    present = (
        pairs.select("slug", "keyword")
        .unique()
        .filter(pl.col("slug").is_in(list(row_of)))
    )
    counts = present.group_by("keyword").len().sort("keyword")
    eligible = counts.filter(
        (pl.col("len") >= min_reviews) & (table.height - pl.col("len") >= min_reviews)
    )
    keywords = eligible["keyword"].to_list()
    column_of = {word: j for j, word in enumerate(keywords)}
    matrix = np.zeros((table.height, len(keywords)))
    for slug, word in present.filter(pl.col("keyword").is_in(keywords)).iter_rows():
        matrix[row_of[slug], column_of[word]] = 1.0
    return matrix, keywords, eligible["len"].to_list()


def keyword_premiums(
    table: pl.DataFrame,
    indicators: np.ndarray,
    keywords: Sequence[str],
    *,
    controls: Sequence[str] = ALL_CONTROLS,
) -> pl.DataFrame:
    """Each keyword's premium on top of the base model, one keyword at a time.

    ``controls`` defaults to all of them; ``()`` leaves only the year dummies,
    to show how much of a word's price signal the controls carry.

    p-values are corrected with Benjamini–Hochberg across the keywords; a
    keyword is ``significant`` when its adjusted p is at most 0.05.

    Returns:
        ``keyword, reviews, premium, low, high, p, p_adjusted, significant``.
    """
    rows = []
    for j, word in enumerate(keywords):
        fit = fit_base(table, indicators[:, [j]], [word], controls=controls)
        rows.append(
            {
                "keyword": word,
                "reviews": int(indicators[:, j].sum()),
                **_coefficient(fit, word),
            }
        )
    frame = pl.DataFrame(
        rows,
        schema={
            "keyword": pl.String,
            "reviews": pl.Int64,
            "premium": pl.Float64,
            "low": pl.Float64,
            "high": pl.Float64,
            "p": pl.Float64,
        },
    )
    adjusted = benjamini_hochberg(frame["p"].to_numpy())
    return frame.with_columns(
        p_adjusted=pl.Series(adjusted),
        significant=pl.Series(np.nan_to_num(adjusted, nan=1.0) <= FDR),
    )


def _coefficient(fit: Fit, name: str) -> dict[str, float]:
    """One coefficient as a premium, interval and p; NaN if it was dropped."""
    i = fit.index(name)
    if i is None:
        return dict.fromkeys(("premium", "low", "high", "p"), float("nan"))
    contrast = np.zeros(len(fit.names))
    contrast[i] = 1.0
    estimate, se, p = _estimate(fit, contrast)
    return {**_premium_row(estimate, se), "p": p}


def joint_keyword_premiums(
    table: pl.DataFrame, indicators: np.ndarray, keywords: Sequence[str]
) -> pl.DataFrame:
    """Every keyword's premium in one model, as a check on one at a time.

    A keyword the others (or the controls) already determine is not
    estimable: its row is NaN.

    Returns:
        ``keyword, premium, low, high``.
    """
    fit = fit_base(table, indicators, keywords)
    rows = [{"keyword": word, **_coefficient(fit, word)} for word in keywords]
    return pl.DataFrame(
        rows,
        schema={
            "keyword": pl.String,
            "premium": pl.Float64,
            "low": pl.Float64,
            "high": pl.Float64,
            "p": pl.Float64,
        },
    ).drop("p")


def solid_keywords(single: pl.DataFrame, joint: pl.DataFrame) -> pl.DataFrame:
    """One-at-a-time results with the joint estimate, and whether each is solid.

    Solid: significant one at a time, the same sign in the joint model, and a
    joint 95% interval that excludes 0.
    """
    both = single.join(
        joint.select(
            "keyword",
            joint_premium="premium",
            joint_low="low",
            joint_high="high",
        ),
        on="keyword",
        how="left",
    )
    estimable = (
        pl.col("joint_premium").is_not_null()
        & pl.col("joint_premium").is_not_nan()
        & pl.col("joint_low").is_not_nan()
        & pl.col("joint_high").is_not_nan()
    )
    same_sign = (pl.col("premium") > 0) == (pl.col("joint_premium") > 0)
    excludes_zero = (pl.col("joint_low") > 0) | (pl.col("joint_high") < 0)
    return both.with_columns(
        solid=(pl.col("significant") & estimable & same_sign & excludes_zero).fill_null(
            False
        )
    )


def roaster_folds(table: pl.DataFrame, *, folds: int = 5, seed: int = 0) -> np.ndarray:
    """A fold number per row, with each roaster's reviews all in one fold."""
    splitter = GroupKFold(n_splits=folds, shuffle=True, random_state=seed)
    assignment = np.empty(table.height, dtype=np.int64)
    for fold, (_, test) in enumerate(
        splitter.split(np.zeros(table.height), groups=_clusters(table))
    ):
        assignment[test] = fold
    return assignment


def heldout_r2(
    table: pl.DataFrame, indicators: np.ndarray, *, folds: int = 5, seed: int = 0
) -> pl.DataFrame:
    """Out-of-sample R² of the base model, with and without the keywords.

    The design is built once on the whole table, then split by roaster folds,
    so a fold missing some level still lines up. Each fold's R² is
    ``1 - SSE / SST`` around that fold's own mean.

    Returns:
        ``fold, r2_base, r2_keywords``.
    """
    y = table["log_price"].to_numpy()
    base, _ = _design(table)
    names = [f"kw{j}" for j in range(indicators.shape[1])]
    full, _ = _design(table, indicators, names)
    assignment = roaster_folds(table, folds=folds, seed=seed)

    def r2(design: np.ndarray, test: np.ndarray) -> float:
        coefficients = np.linalg.lstsq(design[~test], y[~test], rcond=None)[0]
        residual = y[test] - design[test] @ coefficients
        spread = y[test] - y[test].mean()
        return float(1 - residual @ residual / (spread @ spread))

    rows = []
    for fold in range(folds):
        test = assignment == fold
        rows.append(
            {"fold": fold, "r2_base": r2(base, test), "r2_keywords": r2(full, test)}
        )
    return pl.DataFrame(rows)
