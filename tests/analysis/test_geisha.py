"""The Geisha premium: planted data whose premiums and mixes are known."""

from __future__ import annotations

import polars as pl
import pytest

from coffee_review.analysis.geisha import (
    GROUPS,
    MIN_CELL,
    PERIODS,
    Cell,
    cells,
    with_groups,
)

LABELS = [period.label for period in PERIODS]
TAIWAN, OTHER = GROUPS[1], GROUPS[2]


def frame(**columns: list[object]) -> pl.DataFrame:
    """A minimal model table: defaults for every column ``with_groups`` reads."""
    rows = len(next(iter(columns.values())))
    defaults: dict[str, list[object]] = {
        "year": [2012] * rows,
        "origin": ["Kenya"] * rows,
        "roaster_country": ["United States"] * rows,
        "rating": [92.0] * rows,
        "geisha": [0.0] * rows,
    }
    return pl.DataFrame(defaults | columns)


def counted(counts: dict[str, list[int]], flag: str = "geisha") -> pl.DataFrame:
    """``with_groups`` output with ``counts[group][i]`` flagged coffees in period i.

    Each period also gets one unflagged coffee per group, so every period is
    present.
    """
    first_years = [period.first for period in PERIODS]
    places = {
        GROUPS[0]: ("Panama", "United States"),
        TAIWAN: ("Kenya", "Taiwan"),
        OTHER: ("Kenya", "United States"),
    }
    rows: list[dict[str, object]] = []
    for group, per_period in counts.items():
        origin, country = places[group]
        for year, flagged in zip(first_years, per_period, strict=True):
            rows += [
                {"year": year, "origin": origin, "roaster_country": country, flag: 1.0}
            ] * flagged
            rows.append(
                {"year": year, "origin": origin, "roaster_country": country, flag: 0.0}
            )
    table = pl.DataFrame(rows).with_columns(rating=pl.lit(92.0))
    return with_groups(table)


def labels(found: list[Cell], group: str) -> list[str]:
    return [cell.label for cell in found if cell.group == group]


def test_periods_and_min_cell() -> None:
    assert LABELS == ["2010–15", "2016–19", "2020–22", "2023–26"]
    assert MIN_CELL == 15


def test_rating_percentile_is_mid_rank_within_year() -> None:
    out = with_groups(frame(rating=[90.0, 92.0, 92.0, 94.0]))
    assert out["rating_pct"].to_list() == [12.5, 50.0, 50.0, 87.5]


def test_rating_percentile_ranks_each_year_apart() -> None:
    out = with_groups(
        frame(year=[2012, 2012, 2020, 2020], rating=[90.0, 91.0, 95.0, 96.0])
    )
    assert out["rating_pct"].to_list() == [25.0, 75.0, 25.0, 75.0]


def test_groups_from_origin_and_roaster_country() -> None:
    out = with_groups(
        frame(
            origin=["Panama", "Kenya", "Kenya", "Panama"],
            roaster_country=["Taiwan", "Taiwan", "United States", "Other"],
        )
    )
    assert out["group"].to_list() == [GROUPS[0], TAIWAN, OTHER, GROUPS[0]]


def test_periods_by_year() -> None:
    out = with_groups(frame(year=[2010, 2015, 2016, 2019, 2020, 2022, 2023, 2026]))
    assert out["period"].to_list() == [
        "2010–15",
        "2010–15",
        "2016–19",
        "2016–19",
        "2020–22",
        "2020–22",
        "2023–26",
        "2023–26",
    ]


def test_years_after_the_last_period_join_it() -> None:
    out = with_groups(frame(year=[2015, 2024, 2027]))
    assert out["period"].to_list() == ["2010–15", "2023–27", "2023–27"]


def test_years_before_the_first_period_raise() -> None:
    with pytest.raises(ValueError, match="2009"):
        with_groups(frame(year=[2009, 2012]))


def test_thin_cells_merge_forward() -> None:
    found = cells(counted({TAIWAN: [2, 15, 27, 131]}))
    assert labels(found, TAIWAN) == ["2010–19", "2020–22", "2023–26"]
    assert [cell.flagged for cell in found] == [17, 27, 131]
    assert found[0].periods == ("2010–15", "2016–19")


def test_cell_label_starts_at_the_first_flagged_period() -> None:
    found = cells(counted({OTHER: [0, 7, 128, 250]}, "anaerobic"), "anaerobic")
    assert labels(found, OTHER) == ["2016–22", "2023–26"]


def test_a_thin_last_cell_merges_backward() -> None:
    found = cells(counted({OTHER: [20, 20, 20, 5]}))
    assert labels(found, OTHER) == ["2010–15", "2016–19", "2020–26"]
    assert found[-1].flagged == 25


def test_a_group_without_flagged_coffees_has_no_cells() -> None:
    found = cells(counted({GROUPS[0]: [20, 20, 20, 20], OTHER: [0, 0, 0, 0]}))
    assert {cell.group for cell in found} == {GROUPS[0]}


def test_fewer_than_min_cell_in_total_is_one_cell() -> None:
    found = cells(counted({OTHER: [3, 0, 4, 0]}))
    assert labels(found, OTHER) == ["2010–22"]
    assert found[0].flagged == 7


def test_cells_follow_group_order() -> None:
    found = cells(counted({OTHER: [20] * 4, GROUPS[0]: [20] * 4}))
    assert [cell.group for cell in found] == [GROUPS[0]] * 4 + [OTHER] * 4


def test_pooled_cells_ignore_groups() -> None:
    found = cells(counted({GROUPS[0]: [10] * 4, OTHER: [10] * 4}), by_group=False)
    assert [(cell.group, cell.label, cell.flagged) for cell in found] == [
        ("All", label, 20) for label in LABELS
    ]
