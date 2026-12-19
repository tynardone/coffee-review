"""What does the Geisha name still buy, in price and in the cup? The tested parts.

The notebook ``notebooks/geisha_premium.py`` tells the story; this module
holds the steps whose mistakes would turn into findings. Prices use the base
model M of the price analysis (``price_stats``): log real price per 100 g on
year dummies and the controls, by OLS with standard errors clustered by
roaster. The flag under study leaves the controls, and one indicator per
*cell* (a kind of Geisha in a run of periods) carries its premium,
reported as ``exp(b) - 1``.

The kinds (groups) are Panama; grown elsewhere and roasted in Taiwan; and
grown elsewhere and roasted elsewhere. A group's period with fewer than
``MIN_CELL`` flagged coffees merges with the next period (the last with the
one before), so no premium rests on a handful of coffees.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import statsmodels.api as sm

from coffee_review.analysis.findings import MIN_PRICED
from coffee_review.analysis.price_robustness import PACK_EDGES, pack_bands
from coffee_review.analysis.price_stats import (
    Fit,
    _clusters,
    _design,
    _estimate,
    _premium_row,
    fit_base,
)
from coffee_review.analysis.price_trend import (
    ALL_CONTROLS,
    Z_95,
    load_priced,
    model_table,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    import duckdb


@dataclass(frozen=True)
class Period:
    """A run of review years, labelled like ``2010–15``."""

    label: str
    first: int
    last: int


PERIODS: tuple[Period, ...] = (
    Period("2010–15", 2010, 2015),
    Period("2016–19", 2016, 2019),
    Period("2020–22", 2020, 2022),
    Period("2023–26", 2023, 2026),
)
"""The periods. Later years join the last one, which is relabelled to match."""

GROUPS: tuple[str, ...] = (
    "Panama",
    "Elsewhere, Taiwan-roasted",
    "Elsewhere, other roasters",
)
"""The kinds of Geisha: by origin, then (outside Panama) by roaster country."""

POOLED = "All"
"""The group name of cells that ignore the groups."""

MIN_CELL = 15
"""A cell needs at least this many flagged coffees, or it merges with the next."""


@dataclass(frozen=True)
class Cell:
    """A group's run of periods whose flagged coffees share one premium."""

    group: str
    label: str
    periods: tuple[str, ...]
    flagged: int


def _label(first: str, last: str) -> str:
    """``2016–19`` and ``2020–22`` make ``2016–22``."""
    return f"{first.split('–')[0]}–{last.split('–')[1]}"


def with_groups(table: pl.DataFrame) -> pl.DataFrame:
    """Add ``period``, ``group`` and ``rating_pct`` to a model table.

    Args:
        table: Needs ``year``, ``origin``, ``roaster_country`` and ``rating``.

    Returns:
        The table with ``period`` (a ``PERIODS`` label; years after the last
        period join it, relabelled to end at the latest year), ``group`` (a
        ``GROUPS`` name) and ``rating_pct``: the rating's mid-rank
        percentile within its year, ``(average rank - 0.5) / n * 100``.

    Raises:
        ValueError: A year is before the first period.
    """
    early = table.filter(pl.col("year") < PERIODS[0].first)
    if early.height:
        msg = f"years before {PERIODS[0].first}: {sorted(set(early['year']))}"
        raise ValueError(msg)
    latest = int(table["year"].max() or PERIODS[-1].last)  # type: ignore[arg-type]
    last = PERIODS[-1]
    last_label = (
        last.label
        if latest <= last.last
        else _label(last.label, f"–{latest % 100:02d}")
    )
    period = pl.lit(last_label)
    for p in reversed(PERIODS[:-1]):
        period = (
            pl.when(pl.col("year") <= p.last).then(pl.lit(p.label)).otherwise(period)
        )
    group = (
        pl.when(pl.col("origin") == "Panama")
        .then(pl.lit(GROUPS[0]))
        .when(pl.col("roaster_country") == "Taiwan")
        .then(pl.lit(GROUPS[1]))
        .otherwise(pl.lit(GROUPS[2]))
    )
    rank = pl.col("rating").rank("average").over("year")
    rating_pct = (rank - 0.5) / pl.len().over("year") * 100
    return table.with_columns(
        period=period, group=group, rating_pct=rating_pct.cast(pl.Float64)
    )


def _period_order(table: pl.DataFrame) -> list[str]:
    """The periods present, earliest first."""
    return sorted(set(table["period"].to_list()), key=lambda label: label[:4])


def cells(
    table: pl.DataFrame, flag: str = "geisha", *, by_group: bool = True
) -> list[Cell]:
    """The cells of a flag: each group's periods, thin ones merged.

    Walking a group's periods in order, a cell closes once it holds at least
    ``MIN_CELL`` flagged coffees. A leftover open cell joins the cell before
    it (or stands alone if there is none). Cells without flagged coffees are
    dropped. A cell is labelled from its first to its last period with
    flagged coffees.

    Args:
        table: ``with_groups`` output with the ``flag`` column (0.0 / 1.0).
        flag: The flag column.
        by_group: False pools the groups into one, named ``POOLED``.

    Returns:
        The cells, in ``GROUPS`` order and then period order.
    """
    order = _period_order(table)
    keyed = table.with_columns(group=pl.col("group") if by_group else pl.lit(POOLED))
    counts = keyed.group_by("group", "period").agg(pl.col(flag).sum())
    count = {(group, period): int(n) for group, period, n in counts.iter_rows()}
    groups = GROUPS if by_group else (POOLED,)
    found: list[Cell] = []
    for group in groups:
        runs: list[list[str]] = []
        current: list[str] = []
        for period in order:
            current.append(period)
            if sum(count.get((group, p), 0) for p in current) >= MIN_CELL:
                runs.append(current)
                current = []
        if current:
            if runs:
                runs[-1] += current
            else:
                runs.append(current)
        for run in runs:
            flagged = [p for p in run if count.get((group, p), 0) > 0]
            if not flagged:
                continue
            found.append(
                Cell(
                    group=group,
                    label=_label(flagged[0], flagged[-1]),
                    periods=tuple(run),
                    flagged=sum(count[(group, p)] for p in flagged),
                )
            )
    return found


TREND_CENTRE = 2018
"""The year the trend model's premium is read at."""

_PREMIUM_SCHEMA = {
    "group": pl.String,
    "period": pl.String,
    "flagged": pl.Int64,
    "premium": pl.Float64,
    "low": pl.Float64,
    "high": pl.Float64,
}


def _cell_columns(
    table: pl.DataFrame, found: Sequence[Cell], flag: str
) -> tuple[np.ndarray, list[str]]:
    """One indicator per cell: flagged, in the cell's group and periods."""
    flagged = table[flag].to_numpy() == 1
    columns: list[np.ndarray] = []
    names: list[str] = []
    for cell in found:
        inside = flagged & table["period"].is_in(list(cell.periods)).to_numpy()
        if cell.group != POOLED:
            inside &= (table["group"] == cell.group).to_numpy()
        columns.append(inside.astype(np.float64))
        names.append(f"{flag}:{cell.group}:{cell.label}")
    matrix = np.column_stack(columns) if columns else np.empty((table.height, 0))
    return matrix, names


def _fit(
    table: pl.DataFrame,
    flag: str,
    extra: np.ndarray,
    extra_names: Sequence[str],
    *,
    controls: Sequence[str],
    roaster_effects: bool,
    median: bool,
) -> Fit:
    """Model M with ``flag`` out of the controls and ``extra`` columns added.

    The flag's column is zeroed, so ``design_matrix`` drops it as constant.
    ``median`` fits a median regression on the same columns, with its own
    (not roaster-clustered) standard errors.
    """
    stripped = table.with_columns(pl.lit(0.0).alias(flag))
    if not median:
        return fit_base(
            stripped,
            extra,
            extra_names,
            roaster_effects=roaster_effects,
            controls=controls,
        )
    design, names = _design(
        stripped,
        extra,
        extra_names,
        roaster_effects=roaster_effects,
        controls=controls,
    )
    fit = sm.QuantReg(table["log_price"].to_numpy(), design).fit(q=0.5, max_iter=5000)
    return Fit(
        params=np.asarray(fit.params),
        cov=np.asarray(fit.cov_params()),
        names=names,
        nobs=table.height,
    )


def _coefficient_row(fit: Fit, name: str) -> dict[str, float]:
    """A column's premium and interval, or NaNs if the column was dropped."""
    i = fit.index(name)
    if i is None:
        return dict.fromkeys(("premium", "low", "high"), float("nan"))
    contrast = np.zeros(len(fit.names))
    contrast[i] = 1.0
    estimate, se, _ = _estimate(fit, contrast)
    return _premium_row(estimate, se)


def period_premiums(
    table: pl.DataFrame,
    flag: str = "geisha",
    *,
    by_group: bool = True,
    controls: Sequence[str] = ALL_CONTROLS,
    roaster_effects: bool = False,
    median: bool = False,
    extra: np.ndarray | None = None,
    extra_names: Sequence[str] = (),
) -> pl.DataFrame:
    """The flag's price premium in each cell, like for like.

    Args:
        table: ``with_groups`` output.
        flag: The flag column under study; it leaves the controls.
        by_group: False pools the groups (group ``POOLED``).
        controls: Names from ``CONTROL_GROUPS``.
        roaster_effects: Compare within roasters only. A cell whose flagged
            coffees all come from roasters selling nothing else can't be
            compared, so its premium is NaN.
        median: Median regression instead of OLS.
        extra: More columns for the model.
        extra_names: Their names.

    Returns:
        ``group, period, flagged, premium, low, high``: one row per cell, its
        label as ``period``, in ``cells`` order. Empty if nothing is flagged.
    """
    found = cells(table, flag, by_group=by_group)
    if not found:
        return pl.DataFrame(schema=_PREMIUM_SCHEMA)
    terms, names = _cell_columns(table, found, flag)
    if extra is not None:
        terms = np.column_stack([np.asarray(extra, dtype=np.float64), terms])
        names = [*extra_names, *names]
    fit = _fit(
        table,
        flag,
        terms,
        names,
        controls=controls,
        roaster_effects=roaster_effects,
        median=median,
    )
    rows = [
        {"group": cell.group, "period": cell.label, "flagged": cell.flagged}
        | _coefficient_row(fit, f"{flag}:{cell.group}:{cell.label}")
        for cell in found
    ]
    return pl.DataFrame(rows, schema=_PREMIUM_SCHEMA)


def trend(table: pl.DataFrame, flag: str = "geisha") -> dict[str, float]:
    """The flag's premium as a straight line in time, pooled over groups.

    Model M plus ``flag`` and ``flag * (year - TREND_CENTRE) / 10``.

    Returns:
        ``premium, low, high``: the premium at ``TREND_CENTRE``.
        ``per_decade, per_decade_low, per_decade_high``: ``exp(b) - 1`` of the
        time term, how much the flagged coffees' price ratio changes a decade
        (-0.17 means it shrinks by 17%).
    """
    flagged = table[flag].to_numpy().astype(np.float64)
    decades = (table["year"].to_numpy() - TREND_CENTRE) / 10
    names = [flag, f"{flag}:trend"]
    fit = _fit(
        table,
        flag,
        np.column_stack([flagged, flagged * decades]),
        names,
        controls=ALL_CONTROLS,
        roaster_effects=False,
        median=False,
    )
    level = _coefficient_row(fit, names[0])
    slope = _coefficient_row(fit, names[1])
    return level | {
        "per_decade": slope["premium"],
        "per_decade_low": slope["low"],
        "per_decade_high": slope["high"],
    }


BOOTSTRAP_DRAWS = 500
"""Roaster resamples behind the decomposition's intervals."""

_PARTS = ("observed", "fixed_mix", "change", "within", "mix")

WEIGHTINGS: tuple[str, ...] = ("first", "last", "average")
"""Which mix the decomposition holds fixed: the first period's, the last's,
or the mean of the two. The split of a change into mix and within isn't
unique; when the weightings disagree, the story depends on the choice."""


def mix_shares(table: pl.DataFrame, flag: str = "geisha") -> pl.DataFrame:
    """Each group's share of a period's flagged coffees.

    Returns:
        ``period, group, flagged, share``: every period present × every
        group, in period then ``GROUPS`` order. A period without flagged
        coffees has shares of NaN.
    """
    order = _period_order(table)
    counts = (
        table.filter(pl.col(flag) == 1)
        .group_by("period", "group")
        .agg(flagged=pl.len().cast(pl.Int64))
    )
    grid = pl.DataFrame(
        {
            "period": [p for p in order for _ in GROUPS],
            "group": [g for _ in order for g in GROUPS],
        }
    )
    out = grid.join(counts, on=["period", "group"], how="left").with_columns(
        pl.col("flagged").fill_null(0)
    )
    total = pl.col("flagged").sum().over("period")
    return out.with_columns(
        share=pl.when(total > 0).then(pl.col("flagged") / total).otherwise(float("nan"))
    )


def _shares_matrix(
    flagged: np.ndarray,
    period_codes: np.ndarray,
    group_codes: np.ndarray,
    n_periods: int,
) -> np.ndarray:
    """Shares[period, group] of flagged rows; NaN rows where a period has none."""
    counts = np.zeros((n_periods, len(GROUPS)))
    np.add.at(counts, (period_codes[flagged], group_codes[flagged]), 1.0)
    totals = counts.sum(axis=1, keepdims=True)
    with np.errstate(invalid="ignore", divide="ignore"):
        return counts / totals


def _decompose(
    coefficients: np.ndarray, shares: np.ndarray, cell_of: np.ndarray, weights: str
) -> np.ndarray | None:
    """The decomposition's parts, ``[period, part]``, or None if undefined.

    ``cell_of[period, group]`` is the index into ``coefficients`` of the cell
    holding that group's period, or -1 if the group has no cells.
    """
    if np.isnan(shares).any() or np.isnan(coefficients).any():
        return None
    held = {
        "first": shares[0],
        "last": shares[-1],
        "average": (shares[0] + shares[-1]) / 2,
    }[weights]
    premium = np.where(cell_of >= 0, coefficients[np.maximum(cell_of, 0)], 0.0)
    observed = np.exp((shares * premium).sum(axis=1)) - 1
    fixed = np.exp((held * premium).sum(axis=1)) - 1
    change = observed - observed[0]
    within = fixed - fixed[0]
    return np.column_stack([observed, fixed, change, within, change - within])


def mix_decomposition(
    table: pl.DataFrame,
    flag: str = "geisha",
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = 0,
    weights: str = "first",
) -> pl.DataFrame:
    """Split the change in the pooled premium into within-group and mix parts.

    Each period's group premium is its cell's coefficient in model M (OLS).
    The *observed* premium is ``exp(sum of share × coefficient) - 1`` with
    the period's own shares of flagged coffees; the *fixed-mix* premium uses
    fixed shares, chosen by ``weights`` (one of ``WEIGHTINGS``): the first
    period's, the last period's, or the mean of the two. Against the first
    period: ``change`` = observed − first observed, ``within`` = fixed-mix −
    first fixed-mix, and ``mix`` = change − within. With the first period's
    weights, ``mix`` is simply observed − fixed-mix.

    Intervals: a roaster cluster bootstrap. Each draw resamples whole
    roasters, refits by least squares and recomputes the shares; a draw in
    which a cell or a period has no flagged coffees is skipped. The 2.5th and
    97.5th percentiles of the kept draws (NaN if none is kept).

    Returns:
        One row per period: ``period`` and, for each of ``observed,
        fixed_mix, change, within, mix``, the value and ``_low`` / ``_high``.
    """
    if weights not in WEIGHTINGS:
        msg = f"weights must be one of {WEIGHTINGS}, not {weights!r}"
        raise ValueError(msg)
    order = _period_order(table)
    found = cells(table, flag)
    terms, names = _cell_columns(table, found, flag)
    stripped = table.with_columns(pl.lit(0.0).alias(flag))
    design, kept = _design(stripped, terms, names, controls=ALL_CONTROLS)
    y = table["log_price"].to_numpy()
    positions = [kept.index(name) if name in kept else -1 for name in names]

    cell_of = np.full((len(order), len(GROUPS)), -1)
    for k, cell in enumerate(found):
        for period in cell.periods:
            cell_of[order.index(period), GROUPS.index(cell.group)] = k
    flagged = table[flag].to_numpy() == 1
    period_codes = np.array([order.index(p) for p in table["period"].to_list()])
    group_codes = np.array([GROUPS.index(g) for g in table["group"].to_list()])

    def parts(rows: np.ndarray | None) -> np.ndarray | None:
        x, target = (design, y) if rows is None else (design[rows], y[rows])
        flags = flagged if rows is None else flagged[rows]
        if any(p < 0 or not x[flags, p].any() for p in positions):
            return None
        solution = np.linalg.lstsq(x, target, rcond=None)[0]
        shares = _shares_matrix(
            flags,
            period_codes if rows is None else period_codes[rows],
            group_codes if rows is None else group_codes[rows],
            len(order),
        )
        return _decompose(solution[positions], shares, cell_of, weights)

    point = parts(None)
    if point is None:
        msg = f"the {flag} decomposition is undefined on the full table"
        raise ValueError(msg)
    rng = np.random.default_rng(seed)
    roasters = table["roaster"].fill_null("Unknown").to_numpy()
    labels, codes = np.unique(roasters, return_inverse=True)
    rows_of = [np.flatnonzero(codes == i) for i in range(len(labels))]
    kept_draws = []
    for _ in range(draws):
        picked = rng.integers(0, len(labels), size=len(labels))
        result = parts(np.concatenate([rows_of[i] for i in picked]))
        if result is not None:
            kept_draws.append(result)
    if kept_draws:
        stack = np.stack(kept_draws)
        low = np.percentile(stack, 2.5, axis=0)
        high = np.percentile(stack, 97.5, axis=0)
    else:
        low = high = np.full_like(point, np.nan)
    columns: dict[str, list[object]] = {"period": list(order)}
    for j, part in enumerate(_PARTS):
        columns[part] = point[:, j].tolist()
        columns[f"{part}_low"] = low[:, j].tolist()
        columns[f"{part}_high"] = high[:, j].tolist()
    return pl.DataFrame(columns)


CUP_CONTROLS: tuple[str, ...] = (
    "origin",
    "roaster_country",
    "roast",
    "variety_process",
)
"""What the cup premium holds fixed: no price, pack or rating terms."""

_CUP_SCHEMA = {
    "group": pl.String,
    "period": pl.String,
    "flagged": pl.Int64,
    "pct_gap": pl.Float64,
    "pct_low": pl.Float64,
    "pct_high": pl.Float64,
    "points_gap": pl.Float64,
    "points_low": pl.Float64,
    "points_high": pl.Float64,
}


def _ols(
    table: pl.DataFrame, outcome: str, design: np.ndarray, names: list[str]
) -> Fit:
    """OLS of ``outcome`` on ``design``, standard errors clustered by roaster."""
    fit = sm.OLS(table[outcome].to_numpy(), design).fit(
        cov_type="cluster", cov_kwds={"groups": _clusters(table)}
    )
    return Fit(
        params=np.asarray(fit.params),
        cov=np.asarray(fit.cov_params()),
        names=names,
        nobs=table.height,
    )


def _gap(fit: Fit, name: str) -> tuple[float, float, float]:
    """A coefficient and its 95% interval (not a premium: no exp)."""
    i = fit.index(name)
    if i is None:
        return float("nan"), float("nan"), float("nan")
    contrast = np.zeros(len(fit.names))
    contrast[i] = 1.0
    estimate, se, _ = _estimate(fit, contrast)
    return estimate, estimate - Z_95 * se, estimate + Z_95 * se


def cup_premiums(table: pl.DataFrame, flag: str = "geisha") -> pl.DataFrame:
    """How much better the flagged coffees score, in each cell.

    Two OLS fits on the same priced coffees, clustered by roaster: the
    rating's percentile within its year (``rating_pct``), and the rating in
    points. Each is on year dummies, ``CUP_CONTROLS`` (the flag left out) and
    the cell indicators. Percentiles make periods comparable, since the
    rating scale drifted; points are easier to read.

    Returns:
        ``group, period, flagged``, then ``pct_gap, pct_low, pct_high`` and
        ``points_gap, points_low, points_high``, in ``cells`` order.
    """
    found = cells(table, flag)
    if not found:
        return pl.DataFrame(schema=_CUP_SCHEMA)
    terms, names = _cell_columns(table, found, flag)
    stripped = table.with_columns(pl.lit(0.0).alias(flag))
    design, kept = _design(stripped, terms, names, controls=CUP_CONTROLS)
    pct = _ols(table, "rating_pct", design, kept)
    points = _ols(table, "rating", design, kept)
    rows = []
    for cell, name in zip(found, names, strict=True):
        pct_gap, pct_low, pct_high = _gap(pct, name)
        points_gap, points_low, points_high = _gap(points, name)
        rows.append(
            {
                "group": cell.group,
                "period": cell.label,
                "flagged": cell.flagged,
                "pct_gap": pct_gap,
                "pct_low": pct_low,
                "pct_high": pct_high,
                "points_gap": points_gap,
                "points_low": points_low,
                "points_high": points_high,
            }
        )
    return pl.DataFrame(rows, schema=_CUP_SCHEMA)


CENTRAL_AMERICA: tuple[str, ...] = (
    "Panama",
    "Costa Rica",
    "Guatemala",
    "Honduras",
    "El Salvador",
    "Nicaragua",
)
"""Coded as one origin in the Central America check."""

SPECS: tuple[str, ...] = (
    "base",
    "without rating",
    "rating curve, pack bands",
    "within roaster",
    "median",
    "Panama against Central America",
    "without Ethiopian Geishas",
)
"""The specification table's rows, in order."""


def _curve_and_bands(table: pl.DataFrame) -> tuple[np.ndarray, list[str]]:
    """``(rating - 90)^2`` and a dummy per pack band but the commonest."""
    labels, band = pack_bands(table["log_grams"].exp().to_numpy(), PACK_EDGES)
    counts = np.bincount(band, minlength=len(labels))
    reference = int(counts.argmax())
    columns = [((table["rating"].to_numpy() - 90) ** 2).astype(np.float64)]
    names = ["rating_squared"]
    for i, label in enumerate(labels):
        if i != reference and counts[i] > 0:
            columns.append((band == i).astype(np.float64))
            names.append(f"pack={label}")
    return np.column_stack(columns), names


def specification_table(table: pl.DataFrame, flag: str = "geisha") -> pl.DataFrame:
    """The flag's premium by cell under each of ``SPECS``.

    1. base: model M.
    2. without rating: the total premium, cup included.
    3. rating curve, pack bands: rating squared added, pack size as
       ``PACK_EDGES`` bands instead of log grams and the sample flag.
    4. within roaster: roaster dummies.
    5. median: median regression.
    6. Panama against Central America: ``CENTRAL_AMERICA`` coded as one
       origin, so Panama's Geishas are measured against the region's other
       coffees, not Panama's few. The groups don't change.
    7. without Ethiopian Geishas: the "Gesha" coffees from Ethiopia dropped.

    Each spec finds its own cells.

    Returns:
        ``spec`` then the ``period_premiums`` columns.
    """
    no_rating = tuple(c for c in ALL_CONTROLS if c != "rating")
    no_pack = tuple(c for c in ALL_CONTROLS if c != "pack")
    curve, curve_names = _curve_and_bands(table)
    central = table.with_columns(
        origin=pl.when(pl.col("origin").is_in(CENTRAL_AMERICA))
        .then(pl.lit("Central America"))
        .otherwise(pl.col("origin"))
    )
    no_ethiopian = table.filter(
        ~((pl.col(flag) == 1) & (pl.col("origin") == "Ethiopia"))
    )
    results = {
        "base": period_premiums(table, flag),
        "without rating": period_premiums(table, flag, controls=no_rating),
        "rating curve, pack bands": period_premiums(
            table, flag, controls=no_pack, extra=curve, extra_names=curve_names
        ),
        "within roaster": period_premiums(table, flag, roaster_effects=True),
        "median": period_premiums(table, flag, median=True),
        "Panama against Central America": period_premiums(central, flag),
        "without Ethiopian Geishas": period_premiums(no_ethiopian, flag),
    }
    return pl.concat(
        [results[spec].select(pl.lit(spec).alias("spec"), pl.all()) for spec in SPECS]
    )


@dataclass(frozen=True)
class GeishaFindings:
    """The Geisha results the dashboard shows."""

    pooled: pl.DataFrame
    """``period_premiums(by_group=False)``."""
    groups: pl.DataFrame
    """``period_premiums()``: by kind of Geisha."""
    cup: pl.DataFrame
    """``cup_premiums()``."""


def geisha_from_table(table: pl.DataFrame) -> GeishaFindings | None:
    """The findings from a ``model_table``, or None when they can't be fitted.

    Like the other Findings cards, fewer than ``MIN_PRICED`` priced reviews
    is too few to fit (CI's synthetic gold has a handful).
    """
    if table.height < MIN_PRICED:
        return None
    grouped = with_groups(table)
    if not cells(grouped):
        return None
    try:
        return GeishaFindings(
            pooled=period_premiums(grouped, by_group=False),
            groups=period_premiums(grouped),
            cup=cup_premiums(grouped),
        )
    except ValueError, np.linalg.LinAlgError:
        return None


def geisha_findings(con: duckdb.DuckDBPyConnection) -> GeishaFindings | None:
    """The findings from gold, or None when they can't be fitted."""
    return geisha_from_table(model_table(load_priced(con)))
