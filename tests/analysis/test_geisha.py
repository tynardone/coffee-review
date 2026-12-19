"""The Geisha premium: planted data whose premiums and mixes are known."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import pytest

from coffee_review.analysis.flags import FLAGS
from coffee_review.analysis.geisha import (
    GROUPS,
    MIN_CELL,
    PERIODS,
    SPECS,
    Cell,
    cells,
    cup_premiums,
    geisha_from_table,
    mix_decomposition,
    mix_shares,
    period_premiums,
    specification_table,
    trend,
    with_groups,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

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


PREMIUM_COLUMNS = ["group", "period", "flagged", "premium", "low", "high"]
ORIGIN_EFFECTS = {"Panama": 0.4, "Colombia": 0.0, "Kenya": 0.2, "Ethiopia": -0.1}


def period_of(year: int) -> str:
    return next(p.label for p in PERIODS if p.first <= year <= p.last)


def group_of(origin: str, roaster_country: str) -> str:
    if origin == "Panama":
        return GROUPS[0]
    return TAIWAN if roaster_country == "Taiwan" else OTHER


def planted_geishas(
    effect: Callable[[str, int], float],
    *,
    rows: int = 6000,
    seed: int = 0,
    panama_share: float | Callable[[int], float] = 0.15,
    geisha_rate: float = 0.2,
    rating_bump: Mapping[str, float] | None = None,
    origins: tuple[str, ...] = ("Colombia", "Kenya"),
    noise: float = 0.02,
) -> pl.DataFrame:
    """A model table with a known Geisha log premium ``effect(group, year)``.

    Roasters 0-9 of 40 are Taiwanese. ``panama_share`` may depend on the year.
    ``rating_bump[group]`` points are added to that group's Geishas' ratings;
    rating raises log price by 0.03 a point.
    """
    rng = np.random.default_rng(seed)
    year = rng.integers(2010, 2027, size=rows)
    share = (
        np.array([panama_share(int(y)) for y in year])
        if callable(panama_share)
        else np.full(rows, panama_share)
    )
    panama = rng.uniform(size=rows) < share
    origin = np.where(panama, "Panama", rng.choice(list(origins), size=rows))
    roaster = rng.integers(0, 40, size=rows)
    country = np.where(roaster < 10, "Taiwan", "United States")
    geisha = (rng.uniform(size=rows) < geisha_rate).astype(float)
    groups = [group_of(o, c) for o, c in zip(origin, country, strict=True)]
    bump = rating_bump or {}
    rating = rng.uniform(85, 96, size=rows) + geisha * np.array(
        [bump.get(g, 0.0) for g in groups]
    )
    log_price = (
        np.array([ORIGIN_EFFECTS[o] for o in origin])
        + 0.02 * (year - 2010)
        + 0.03 * (rating - 90)
        + geisha
        * np.array([effect(g, int(y)) for g, y in zip(groups, year, strict=True)])
        + rng.normal(0, noise, size=rows)
    )
    frame = pl.DataFrame(
        {
            "slug": [f"s{i}" for i in range(rows)],
            "roaster": [f"R{r}" for r in roaster],
            "year": year,
            "price_currency": "USD",
            "log_price": log_price,
            "origin": origin,
            "roaster_country": country,
            "roast": rng.choice(["Light", "Medium"], size=rows),
            "log_grams": np.log(rng.uniform(100, 500, size=rows)),
            "sample": 0.0,
            "rating": rating,
        }
    )
    return frame.with_columns(
        *(pl.lit(0.0).alias(flag) for flag in FLAGS if flag != "geisha"),
        geisha=pl.Series(geisha),
    )


BY_GROUP = {GROUPS[0]: 0.8, TAIWAN: 0.1, OTHER: 0.3}
STEPS = {"2010–15": 0.0, "2016–19": -0.1, "2020–22": -0.2, "2023–26": -0.3}


def stepped(group: str, year: int) -> float:
    return BY_GROUP[group] + STEPS[period_of(year)]


def test_premiums_recover_planted_effects() -> None:
    out = period_premiums(with_groups(planted_geishas(stepped)))
    assert out.columns == PREMIUM_COLUMNS
    assert out.height == 12
    for row in out.iter_rows(named=True):
        truth = BY_GROUP[row["group"]] + STEPS[row["period"]]
        assert row["premium"] == pytest.approx(math.exp(truth) - 1, abs=0.03)
        assert row["low"] < row["premium"] < row["high"]


def test_premiums_come_in_group_then_period_order() -> None:
    out = period_premiums(with_groups(planted_geishas(stepped)))
    expected = [(group, label) for group in GROUPS for label in LABELS]
    assert list(zip(out["group"], out["period"], strict=True)) == expected


def test_pooled_premium_has_group_all() -> None:
    out = period_premiums(
        with_groups(planted_geishas(lambda _g, _y: 0.5)), by_group=False
    )
    assert set(out["group"]) == {"All"}
    assert out["premium"].to_list() == pytest.approx([math.exp(0.5) - 1] * 4, abs=0.03)


def test_no_flagged_coffees_gives_an_empty_frame() -> None:
    out = period_premiums(with_groups(planted_geishas(stepped)), "anaerobic")
    assert out.height == 0
    assert out.columns == PREMIUM_COLUMNS


def test_within_roaster_cell_with_single_variety_roasters_is_nan() -> None:
    table = with_groups(planted_geishas(stepped))
    # Panama's 2010–15 Geishas move to roasters that sell nothing else.
    alone = (
        (pl.col("group") == GROUPS[0])
        & (pl.col("period") == "2010–15")
        & (pl.col("geisha") == 1)
    )
    table = table.with_columns(
        roaster=pl.when(alone)
        .then(pl.lit("Solo ") + pl.col("slug"))
        .otherwise(pl.col("roaster"))
    )
    out = period_premiums(table, roaster_effects=True)
    lonely = out.filter(
        (pl.col("group") == GROUPS[0]) & (pl.col("period") == "2010–15")
    )
    assert math.isnan(lonely["premium"][0])
    assert out.filter(pl.col("premium").is_nan()).height == 1


def test_within_roaster_recovers_planted_effects() -> None:
    out = period_premiums(with_groups(planted_geishas(stepped)), roaster_effects=True)
    for row in out.iter_rows(named=True):
        truth = BY_GROUP[row["group"]] + STEPS[row["period"]]
        assert row["premium"] == pytest.approx(math.exp(truth) - 1, abs=0.03)


def test_median_recovers_planted_effects() -> None:
    out = period_premiums(with_groups(planted_geishas(stepped)), median=True)
    for row in out.iter_rows(named=True):
        truth = BY_GROUP[row["group"]] + STEPS[row["period"]]
        assert row["premium"] == pytest.approx(math.exp(truth) - 1, abs=0.03)
        assert row["low"] < row["premium"] < row["high"]


def test_trend_recovers_a_planted_slope() -> None:
    table = with_groups(
        planted_geishas(lambda _g, year: 0.5 - 0.2 * (year - 2018) / 10)
    )
    found = trend(table)
    assert found["premium"] == pytest.approx(math.exp(0.5) - 1, abs=0.03)
    assert found["per_decade"] == pytest.approx(math.exp(-0.2) - 1, abs=0.03)
    assert found["per_decade_low"] < found["per_decade"] < found["per_decade_high"]
    assert found["low"] < found["premium"] < found["high"]


PARTS = ("observed", "fixed_mix", "change", "within", "mix")


def falling_panama(year: int) -> float:
    """Panama's share of coffees (and so of Geishas): 0.7 early, 0.15 late."""
    return {"2010–15": 0.7, "2016–19": 0.5, "2020–22": 0.3, "2023–26": 0.15}[
        period_of(year)
    ]


def test_mix_shares_sum_to_one_per_period() -> None:
    out = mix_shares(with_groups(planted_geishas(stepped)))
    assert out.columns == ["period", "group", "flagged", "share"]
    sums = out.group_by("period").agg(pl.col("share").sum())
    assert sums["share"].to_list() == pytest.approx([1.0] * 4)
    assert out.height == 12


def test_mix_shares_follow_the_planted_mix() -> None:
    out = mix_shares(with_groups(planted_geishas(stepped, panama_share=falling_panama)))
    panama = out.filter(pl.col("group") == GROUPS[0]).sort("period")
    assert panama["share"].to_list() == pytest.approx([0.7, 0.5, 0.3, 0.15], abs=0.06)


def test_parts_add_up_to_the_change() -> None:
    out = mix_decomposition(with_groups(planted_geishas(stepped)), draws=50)
    assert out["period"].to_list() == LABELS
    for part in PARTS:
        assert {part, f"{part}_low", f"{part}_high"} <= set(out.columns)
    for row in out.iter_rows(named=True):
        assert row["within"] + row["mix"] == pytest.approx(row["change"], abs=1e-12)
    first = out.row(0, named=True)
    assert (first["change"], first["within"], first["mix"]) == (0.0, 0.0, 0.0)
    assert first["observed"] == first["fixed_mix"]


def test_a_pure_mix_shift_is_all_mix() -> None:
    flat = {GROUPS[0]: 1.0, TAIWAN: 0.3, OTHER: 0.3}
    table = with_groups(
        planted_geishas(lambda group, _y: flat[group], panama_share=falling_panama)
    )
    last = mix_decomposition(table, draws=50).row(-1, named=True)
    assert abs(last["within"]) < 0.05
    assert last["mix"] < -0.5
    assert last["observed"] < last["fixed_mix"]


def test_a_pure_fade_is_all_within() -> None:
    last = mix_decomposition(with_groups(planted_geishas(stepped)), draws=50).row(
        -1, named=True
    )
    assert abs(last["mix"]) < 0.05
    assert last["within"] < -0.2


def test_bootstrap_skips_draws_with_an_empty_cell() -> None:
    table = with_groups(planted_geishas(stepped))
    early_panama = (
        (pl.col("group") == GROUPS[0])
        & (pl.col("period") == "2010–15")
        & (pl.col("geisha") == 1)
    )
    kept = table.filter(early_panama).head(MIN_CELL)["slug"]
    table = table.filter(
        ~early_panama | pl.col("slug").is_in(kept.implode())
    ).with_columns(
        roaster=pl.when(pl.col("slug").is_in(kept.implode()))
        .then(pl.lit("Solo"))
        .otherwise(pl.col("roaster"))
    )
    assert next(c.flagged for c in cells(table) if c.group == GROUPS[0]) == MIN_CELL
    out = mix_decomposition(table, draws=50)
    for row in out.iter_rows(named=True):
        assert row["observed_low"] <= row["observed"] <= row["observed_high"]


def test_cup_gap_recovers_planted_points() -> None:
    table = planted_geishas(stepped)
    rng = np.random.default_rng(1)
    is_panama = (table["origin"] == "Panama").cast(pl.Float64).to_numpy()
    rating = 90 + 2.0 * table["geisha"].to_numpy() * is_panama
    table = table.with_columns(
        rating=pl.Series(rating + rng.normal(0, 0.3, size=table.height))
    )
    out = cup_premiums(with_groups(table))
    assert out.columns == [
        "group",
        "period",
        "flagged",
        "pct_gap",
        "pct_low",
        "pct_high",
        "points_gap",
        "points_low",
        "points_high",
    ]
    assert out.height == 12
    for row in out.iter_rows(named=True):
        expected = 2.0 if row["group"] == GROUPS[0] else 0.0
        assert row["points_gap"] == pytest.approx(expected, abs=0.2)
        assert row["points_low"] < row["points_gap"] < row["points_high"]
        if row["group"] == GROUPS[0]:
            assert row["pct_gap"] > 20


def test_specification_table_has_every_spec() -> None:
    out = specification_table(with_groups(planted_geishas(stepped)))
    assert out["spec"].unique(maintain_order=True).to_list() == list(SPECS)
    assert out.columns == ["spec", *PREMIUM_COLUMNS]
    for spec in SPECS:
        assert out.filter(pl.col("spec") == spec).height == 12


def test_specs_recover_planted_effects() -> None:
    out = specification_table(with_groups(planted_geishas(stepped)))
    for row in out.filter(pl.col("spec") != "without rating").iter_rows(named=True):
        truth = BY_GROUP[row["group"]] + STEPS[row["period"]]
        assert row["premium"] == pytest.approx(math.exp(truth) - 1, abs=0.04), row


def test_premium_without_rating_is_larger_when_geishas_rate_higher() -> None:
    bump = dict.fromkeys(GROUPS, 2.0)
    out = specification_table(with_groups(planted_geishas(stepped, rating_bump=bump)))
    base = out.filter(pl.col("spec") == "base")["premium"].to_numpy()
    without = out.filter(pl.col("spec") == "without rating")["premium"].to_numpy()
    assert (without > base).all()


def test_without_ethiopian_geishas_drops_them() -> None:
    table = with_groups(
        planted_geishas(stepped, origins=("Colombia", "Kenya", "Ethiopia"))
    )
    ethiopian = table.filter(
        (pl.col("origin") == "Ethiopia") & (pl.col("geisha") == 1)
    ).height
    assert ethiopian > 0
    out = specification_table(table)
    flagged = dict(out.group_by("spec").agg(pl.col("flagged").sum()).iter_rows())
    assert flagged["without Ethiopian Geishas"] == flagged["base"] - ethiopian


def test_central_america_spec_keeps_the_groups() -> None:
    out = specification_table(with_groups(planted_geishas(stepped)))
    spec = out.filter(pl.col("spec") == "Panama against Central America")
    assert spec["group"].unique().sort().to_list() == sorted(GROUPS)


def test_findings_none_without_geishas() -> None:
    table = planted_geishas(stepped).with_columns(geisha=pl.lit(0.0))
    assert geisha_from_table(table) is None


def test_findings_with_a_missing_group() -> None:
    table = planted_geishas(stepped).with_columns(
        roaster_country=pl.lit("United States")
    )
    found = geisha_from_table(table)
    assert found is not None
    assert set(found.groups["group"]) == {GROUPS[0], OTHER}
    assert set(found.cup["group"]) == {GROUPS[0], OTHER}
    assert set(found.pooled["group"]) == {"All"}


def test_findings_none_when_too_few_priced_reviews() -> None:
    """CI's synthetic gold: a handful of reviews, fewer than the model's columns."""
    table = planted_geishas(stepped, rows=40, geisha_rate=0.5)
    assert geisha_from_table(table) is None


WEIGHTINGS = ("first", "last", "average")


@pytest.mark.parametrize("weights", WEIGHTINGS)
def test_parts_add_up_for_every_weighting(weights: str) -> None:
    out = mix_decomposition(
        with_groups(planted_geishas(stepped)), draws=20, weights=weights
    )
    for row in out.iter_rows(named=True):
        assert row["within"] + row["mix"] == pytest.approx(row["change"], abs=1e-12)
    first = out.row(0, named=True)
    assert (first["change"], first["within"], first["mix"]) == (0.0, 0.0, 0.0)


def test_last_weights_hold_the_last_mix() -> None:
    out = mix_decomposition(
        with_groups(planted_geishas(stepped)), draws=20, weights="last"
    )
    last = out.row(-1, named=True)
    assert last["fixed_mix"] == pytest.approx(last["observed"], abs=1e-12)


def test_weights_decide_a_fade_in_the_kind_the_market_moved_to() -> None:
    """Panama fades while its share grows: late weights see the fade."""

    def rising_panama(year: int) -> float:
        return {"2010–15": 0.15, "2016–19": 0.3, "2020–22": 0.5, "2023–26": 0.7}[
            period_of(year)
        ]

    def fading_panama(group: str, year: int) -> float:
        if group != GROUPS[0]:
            return 0.3
        return {"2010–15": 1.0, "2016–19": 0.8, "2020–22": 0.6, "2023–26": 0.4}[
            period_of(year)
        ]

    table = with_groups(planted_geishas(fading_panama, panama_share=rising_panama))
    within = {
        weights: mix_decomposition(table, draws=20, weights=weights)["within"][-1]
        for weights in WEIGHTINGS
    }
    assert within["last"] < within["average"] < within["first"] < 0
    assert within["last"] < within["first"] - 0.2


def test_unknown_weights_raise() -> None:
    with pytest.raises(ValueError, match="weights"):
        mix_decomposition(with_groups(planted_geishas(stepped)), weights="middle")
