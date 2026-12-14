"""Why did coffee prices rise? The tested parts of the M9b analysis.

The notebook ``notebooks/price_over_time.py`` tells the story; this module
holds the steps whose mistakes would turn into findings: which reviews count,
how features are built, the like-for-like price index, and the decomposition
of the rise.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

import numpy as np
import polars as pl
import statsmodels.api as sm

from coffee_review.analysis.flags import FLAGS, price_flags

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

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


Z_95 = 1.959963984540054
"""The two-sided 95% normal quantile, for intervals."""


def design_matrix(
    table: pl.DataFrame,
    controls: Sequence[str],
    *,
    references: Mapping[str, str] | None = None,
) -> tuple[np.ndarray, list[str]]:
    """The control columns of a regression, as a matrix and column names.

    Categorical columns become one dummy per level, without the reference
    level: the one named in ``references``, else the most frequent (ties go
    to the first alphabetically). Columns that are constant within ``table``
    are dropped, so a level missing from a subset can't make a fit singular.
    No intercept and no year columns.

    Args:
        table: ``model_table`` output, or a subset of it.
        controls: Names from ``CONTROL_GROUPS``.
        references: Reference level per categorical column.
    """
    references = references or {}
    columns: list[np.ndarray] = []
    names: list[str] = []
    for group in controls:
        for column in CONTROL_GROUPS[group]:
            if column in CATEGORICAL:
                values = table[column]
                reference = references.get(column) or _commonest(values)
                for level in sorted(set(values.to_list()) - {reference}):
                    columns.append((values == level).cast(pl.Float64).to_numpy())
                    names.append(f"{column}={level}")
            else:
                columns.append(table[column].cast(pl.Float64).to_numpy())
                names.append(column)
    kept = [i for i, values in enumerate(columns) if np.ptp(values) > 0]
    return _stack([columns[i] for i in kept], table.height), [names[i] for i in kept]


def year_index(
    table: pl.DataFrame,
    controls: Sequence[str] = (),
    *,
    roaster_effects: bool = False,
    base_year: int = FIRST_YEAR,
) -> pl.DataFrame:
    """A price index by year, holding the controls fixed (a hedonic index).

    Fits ``log_price ~ year dummies + controls (+ roaster dummies)`` by OLS
    with standard errors clustered by roaster, and turns each year's
    coefficient into an index: ``100 * exp(b)``, base year = 100.

    Args:
        table: ``model_table`` output, or a subset of it.
        controls: Names from ``CONTROL_GROUPS`` to hold fixed.
        roaster_effects: Add a dummy per roaster, so prices are compared only
            within each roaster.
        base_year: The year set to 100; must be in ``table``.

    Returns:
        ``year, index, low, high`` (95% interval), one row per year, sorted.
    """
    years = sorted(set(table["year"].to_list()))
    if base_year not in years:
        msg = f"base year {base_year} is not in the table"
        raise ValueError(msg)
    others = [year for year in years if year != base_year]
    parts = [_year_design(table, others, controls)]
    roasters = table["roaster"].fill_null("Unknown")
    if roaster_effects:
        levels = sorted(set(roasters.to_list()) - {_commonest(roasters)})
        parts.append(
            _stack(
                [(roasters == level).cast(pl.Float64).to_numpy() for level in levels],
                table.height,
            )
        )
    groups = np.unique(roasters.to_numpy(), return_inverse=True)[1]
    fit = sm.OLS(table["log_price"].to_numpy(), np.column_stack(parts)).fit(
        cov_type="cluster", cov_kwds={"groups": groups}
    )
    effects = {base_year: (0.0, 0.0)}
    for i, year in enumerate(others, start=1):
        effects[year] = (float(fit.params[i]), float(fit.bse[i]))
    return _index_frame(
        years,
        {year: effect for year, (effect, _) in effects.items()},
        {
            year: (effect - Z_95 * se, effect + Z_95 * se)
            for year, (effect, se) in effects.items()
        },
    )


def quantile_index(
    table: pl.DataFrame,
    controls: Sequence[str] = (),
    *,
    quantile: float = 0.5,
    base_year: int = FIRST_YEAR,
    bootstrap: int = 0,
    seed: int = 0,
) -> pl.DataFrame:
    """A price index by year for a quantile of price (the median by default).

    Like ``year_index``, but fits ``log_price ~ year dummies + controls`` by
    quantile regression, so each year's effect moves the conditional median
    (or other quantile) rather than the mean. An extreme price moves a
    median far less than a mean.

    Intervals: with ``bootstrap=0``, statsmodels' robust standard errors,
    which treat reviews as independent and so run narrower than
    ``year_index``'s roaster-clustered ones. With ``bootstrap=B``, a roaster
    cluster bootstrap: B resamples of whole roasters, the 2.5th and 97.5th
    percentiles of each year's effect (draws missing a year are skipped).

    Returns:
        ``year, index, low, high``, one row per year, sorted; base year = 100.
    """
    years = sorted(set(table["year"].to_list()))
    if base_year not in years:
        msg = f"base year {base_year} is not in the table"
        raise ValueError(msg)
    others = [year for year in years if year != base_year]
    design = _year_design(table, others, controls)
    log_price = table["log_price"].to_numpy()
    fit = sm.QuantReg(log_price, design).fit(q=quantile, max_iter=5000)
    effects = {base_year: 0.0} | {
        year: float(fit.params[i]) for i, year in enumerate(others, start=1)
    }
    if bootstrap:
        draws = _cluster_bootstrap(
            design, log_price, table, quantile, len(others), bootstrap, seed
        )
        low = np.nanpercentile(draws, 2.5, axis=0)
        high = np.nanpercentile(draws, 97.5, axis=0)
        bounds = {base_year: (0.0, 0.0)} | {
            year: (float(low[i]), float(high[i])) for i, year in enumerate(others)
        }
    else:
        bounds = {base_year: (0.0, 0.0)} | {
            year: (
                effects[year] - Z_95 * float(fit.bse[i]),
                effects[year] + Z_95 * float(fit.bse[i]),
            )
            for i, year in enumerate(others, start=1)
        }
    return _index_frame(years, effects, bounds)


def _cluster_bootstrap(
    design: np.ndarray,
    log_price: np.ndarray,
    table: pl.DataFrame,
    quantile: float,
    n_years: int,
    draws: int,
    seed: int,
) -> np.ndarray:
    """Year effects refitted on resamples of whole roasters; NaN if undefined."""
    rng = np.random.default_rng(seed)
    roasters = table["roaster"].fill_null("Unknown").to_numpy()
    names, codes = np.unique(roasters, return_inverse=True)
    rows_of = [np.flatnonzero(codes == i) for i in range(len(names))]
    effects = np.full((draws, n_years), np.nan)
    for draw in range(draws):
        picked = rng.integers(0, len(names), size=len(names))
        rows = np.concatenate([rows_of[i] for i in picked])
        sample = design[rows]
        if not sample[:, 1 : 1 + n_years].any(axis=0).all():
            continue  # a year has no reviews in this resample
        fit = sm.QuantReg(log_price[rows], sample).fit(q=quantile, max_iter=5000)
        effects[draw] = fit.params[1 : 1 + n_years]
    return effects


def _year_design(
    table: pl.DataFrame, others: Sequence[int], controls: Sequence[str]
) -> np.ndarray:
    """Intercept, a dummy per non-base year, then the control columns."""
    year_dummies = _stack(
        [(table["year"] == year).cast(pl.Float64).to_numpy() for year in others],
        table.height,
    )
    control_matrix, _ = design_matrix(table, controls)
    return np.column_stack([np.ones((table.height, 1)), year_dummies, control_matrix])


def _index_frame(
    years: Sequence[int],
    effects: Mapping[int, float],
    bounds: Mapping[int, tuple[float, float]],
) -> pl.DataFrame:
    """Log-scale year effects and interval bounds as an index, base = 100."""
    return pl.DataFrame(
        {
            "year": list(years),
            "index": [100 * float(np.exp(effects[y])) for y in years],
            "low": [100 * float(np.exp(bounds[y][0])) for y in years],
            "high": [100 * float(np.exp(bounds[y][1])) for y in years],
        },
        schema={
            "year": pl.Int64,
            "index": pl.Float64,
            "low": pl.Float64,
            "high": pl.Float64,
        },
    )


def oaxaca(
    table: pl.DataFrame,
    early: range,
    late: range,
    controls: Sequence[str] = ALL_CONTROLS,
    *,
    references: Mapping[str, str] | None = None,
) -> pl.DataFrame:
    """Split the change in mean log price between two periods (Oaxaca-Blinder).

    The twofold split, with reference coefficients from one regression on
    both periods that includes a period indicator (the Jann / Fortin
    variant), so the period difference itself stays out of the coefficients:

    - explained, per control group: the change in the group's column means
      times their coefficients ("the mix changed");
    - unexplained: the rest ("the same mix got dearer").

    Args:
        table: ``model_table`` output.
        early: The early period's years.
        late: The late period's years.
        controls: Names from ``CONTROL_GROUPS``.
        references: Reference level per categorical column (a group's
            explained part doesn't depend on it).

    Returns:
        ``part, log_points, percent, share``: one row per control group in
        ``controls`` order, then ``unexplained``, then ``total``.
        ``percent`` is ``100 * (exp(log_points) - 1)``, the part on its own
        as a price change; ``share`` is the part's share of the total change
        in log points (shares add up to 100, percents don't).
    """
    rows = table.filter(pl.col("year").is_in([*early, *late]))
    is_late = rows["year"].is_in(list(late)).to_numpy()
    if is_late.all() or not is_late.any():
        msg = f"no reviews in one of the periods {early} and {late}"
        raise ValueError(msg)
    matrix, names = design_matrix(rows, controls, references=references)
    log_price = rows["log_price"].to_numpy()
    fit = sm.OLS(
        log_price,
        np.column_stack([np.ones(rows.height), matrix, is_late.astype(float)]),
    ).fit()
    coefficients = fit.params[1 : 1 + len(names)]
    shift = matrix[is_late].mean(axis=0) - matrix[~is_late].mean(axis=0)
    contributions = dict(zip(names, shift * coefficients, strict=True))
    total = float(log_price[is_late].mean() - log_price[~is_late].mean())
    parts = {
        group: float(
            sum(
                value
                for name, value in contributions.items()
                if name.split("=")[0] in CONTROL_GROUPS[group]
            )
        )
        for group in controls
    }
    parts["unexplained"] = total - sum(parts.values())
    parts["total"] = total
    return pl.DataFrame(
        {
            "part": list(parts),
            "log_points": list(parts.values()),
            "percent": [100 * float(np.expm1(value)) for value in parts.values()],
            "share": [100 * value / total for value in parts.values()],
        }
    )


def interval_reading(
    low: float, high: float, level: float = 100.0
) -> Literal["below", "includes", "above"]:
    """Where an interval sits relative to ``level`` (2010's index of 100)."""
    if high < level:
        return "below"
    if low > level:
        return "above"
    return "includes"


def _stack(columns: Sequence[np.ndarray], height: int) -> np.ndarray:
    """Columns side by side; an empty (height, 0) matrix when there are none."""
    return np.column_stack(columns) if columns else np.empty((height, 0))


def _commonest(values: pl.Series) -> str:
    counts = values.value_counts(name="n").sort(
        ["n", values.name], descending=[True, False]
    )
    commonest: str = counts[values.name][0]
    return commonest
