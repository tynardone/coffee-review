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

from coffee_review.analysis.price_stats import (
    Fit,
    _design,
    _estimate,
    _premium_row,
    fit_base,
)
from coffee_review.analysis.price_trend import ALL_CONTROLS

if TYPE_CHECKING:
    from collections.abc import Sequence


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
