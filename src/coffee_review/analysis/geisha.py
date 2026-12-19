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

import polars as pl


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
