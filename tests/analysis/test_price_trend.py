"""Tests for the price analysis: the model table, year index and decomposition."""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest

from coffee_review.analysis.flags import FLAGS
from coffee_review.analysis.price_trend import (
    design_matrix,
    interval_reading,
    model_table,
    oaxaca,
    quantile_index,
    year_index,
)

PRICED_SCHEMA: dict[str, pl.DataType] = {
    "slug": pl.String(),
    "title": pl.String(),
    "roaster": pl.String(),
    "roaster_country": pl.String(),
    "origin_country": pl.String(),
    "roast_level": pl.String(),
    "review_year": pl.Int32(),
    "rating": pl.Int16(),
    "price_grams": pl.Float64(),
    "price_per_100g_real": pl.Float64(),
    "price_currency": pl.String(),
    "notes_keywords": pl.List(pl.String()),
}
PRICED_ROW: dict[str, object] = {
    "title": "A Coffee",
    "roaster": "R1",
    "roaster_country": "United States",
    "origin_country": "Kenya",
    "roast_level": "Medium",
    "review_year": 2010,
    "rating": 92,
    "price_grams": 340.0,
    "price_per_100g_real": 7.0,
    "price_currency": "USD",
    "notes_keywords": [],
}


def _priced(rows: list[dict[str, object]]) -> pl.DataFrame:
    """Rows shaped like ``load_priced`` output, each overriding ``PRICED_ROW``."""
    return pl.DataFrame(
        [PRICED_ROW | {"slug": str(i)} | row for i, row in enumerate(rows)],
        schema=PRICED_SCHEMA,
    )


def test_log_price_and_pack_features() -> None:
    table = model_table(
        _priced([{"price_per_100g_real": math.e, "price_grams": 50.0}]),
        min_country_reviews=1,
    )
    row = table.row(0, named=True)
    assert row["log_price"] == pytest.approx(1.0)
    assert row["log_grams"] == pytest.approx(math.log(50.0))
    assert row["sample"] == 1.0
    assert row["year"] == 2010


def test_origin_pooling() -> None:
    kenya: dict[str, object] = {"origin_country": "Kenya"}
    rows: list[dict[str, object]] = [
        kenya,
        kenya,
        kenya,
        {"origin_country": "Peru"},
        {"origin_country": None},
        {"origin_country": "Multiple"},
    ]
    origins = model_table(_priced(rows), min_country_reviews=3)["origin"].to_list()
    assert origins == ["Kenya"] * 3 + ["Other", "Blend or unknown", "Blend or unknown"]


def test_roaster_country_and_roast_groups() -> None:
    rows: list[dict[str, object]] = [
        {"roaster_country": "Taiwan"},
        {"roaster_country": "Canada"},
        {"roaster_country": None, "roast_level": None},
    ]
    table = model_table(_priced(rows), min_country_reviews=1)
    assert table["roaster_country"].to_list() == ["Taiwan", "Other", "Other"]
    assert table["roast"].to_list() == ["Medium", "Medium", "Unknown"]


def test_flags_become_numbers() -> None:
    table = model_table(
        _priced([{"title": "Panama Geisha"}, {"title": "A Coffee"}]),
        min_country_reviews=1,
    )
    assert table["geisha"].to_list() == [1.0, 0.0]


def test_review_without_keywords_stays_in_the_table() -> None:
    table = model_table(
        _priced([{"notes_keywords": None, "title": "Ethiopia Natural"}]),
        min_country_reviews=1,
    )
    assert table.height == 1
    assert table["natural"].to_list() == [1.0]


# Model-table frames built by hand. Every cell of rows gets a pair at +NOISE
# and -NOISE around its true log price, so OLS recovers the effects exactly
# while residuals stay non-zero.
NOISE = 0.01


def _model_rows(
    year: int, log_price: float, roaster: str, **columns: float | str
) -> list[dict[str, object]]:
    base: dict[str, object] = {
        "roaster": roaster,
        "year": year,
        "price_currency": "USD",
        "origin": "Kenya",
        "roaster_country": "United States",
        "roast": "Medium",
        "log_grams": math.log(340.0),
        "sample": 0.0,
        "rating": 92.0,
    } | dict.fromkeys(FLAGS, 0.0)
    return [
        base | columns | {"log_price": log_price + sign * NOISE} for sign in (1, -1)
    ]


def _frame(rows: list[dict[str, object]]) -> pl.DataFrame:
    return (
        pl.DataFrame(rows)
        .with_row_index("slug")
        .with_columns(pl.col("slug").cast(pl.String))
    )


def _table(
    years: dict[int, float],
    geisha_share: dict[int, float] | None = None,
    geisha_effect: float = 0.0,
) -> pl.DataFrame:
    """Four cells a year over three roasters; a share of cells are Geisha."""
    rows: list[dict[str, object]] = []
    for year, effect in years.items():
        geisha_cells = round(4 * (geisha_share or {}).get(year, 0.0))
        for cell in range(4):
            geisha = 1.0 if cell < geisha_cells else 0.0
            rows += _model_rows(
                year,
                effect + geisha * geisha_effect,
                f"R{cell % 3}",
                geisha=geisha,
            )
    return _frame(rows)


def test_year_index_recovers_a_pure_year_effect() -> None:
    index = year_index(_table(years={2010: 0.0, 2011: math.log(1.1)}))
    assert index["index"].to_list() == pytest.approx([100.0, 110.0])
    assert index.row(0, named=True) == {
        "year": 2010,
        "index": 100.0,
        "low": 100.0,
        "high": 100.0,
    }


def test_controls_remove_a_mix_effect() -> None:
    # 2011 has more Geisha (log price +0.5) and no true year effect.
    table = _table(
        years={2010: 0.0, 2011: 0.0},
        geisha_share={2010: 0.0, 2011: 0.5},
        geisha_effect=0.5,
    )
    assert year_index(table)["index"][1] > 120.0
    assert year_index(table, ["variety_process"])["index"][1] == pytest.approx(100.0)


def test_roaster_effects_compare_within_roaster() -> None:
    # R1 is reviewed both years at the same price; dearer R2 (+1.0) only in 2011.
    table = _frame(
        _model_rows(2010, 0.0, "R1")
        + _model_rows(2011, 0.0, "R1")
        + _model_rows(2011, 1.0, "R2")
    )
    assert year_index(table)["index"][1] > 150.0
    within = year_index(table, roaster_effects=True)
    assert within["index"][1] == pytest.approx(100.0)


def test_constant_columns_are_dropped() -> None:
    table = _table(years={2010: 0.0, 2011: 0.1})
    _, names = design_matrix(table, ["origin"])
    assert names == []
    assert year_index(table, ["origin"])["low"].is_nan().sum() == 0


def test_categories_become_dummies_without_the_reference() -> None:
    table = _table(years={2010: 0.0}).with_columns(
        roast=pl.Series(["Dark", "Dark", "Light"] + ["Medium"] * 5)
    )
    matrix, names = design_matrix(table, ["roast"])
    assert names == ["roast=Dark", "roast=Light"]  # Medium, the commonest, is dropped
    assert matrix.shape == (8, 2)
    _, named = design_matrix(table, ["roast"], references={"roast": "Dark"})
    assert named == ["roast=Light", "roast=Medium"]


def test_interval_brackets_the_index() -> None:
    rng = np.random.default_rng(0)
    rows: list[dict[str, object]] = []
    for year in range(2010, 2014):
        for roaster in range(6):
            rows += _model_rows(
                year, 0.05 * (year - 2010) + rng.normal(0, 0.2), f"R{roaster}"
            )
    index = year_index(_frame(rows))
    assert ((index["low"] <= index["index"]) & (index["index"] <= index["high"])).all()
    widths: list[float] = (index["high"] - index["low"]).to_list()
    assert min(widths[1:]) > 0


EARLY = range(2010, 2014)
LATE = range(2023, 2027)


def _oaxaca_table() -> pl.DataFrame:
    """y = 1 + 0.5 x + 0.2 late, where x (rating) averages 0 early and 1 late."""
    rows: list[dict[str, object]] = []
    for year, xs, late in ((2010, (-1.0, 1.0), 0.0), (2023, (0.0, 2.0), 1.0)):
        for i, x in enumerate(xs):
            rows += _model_rows(year, 1 + 0.5 * x + 0.2 * late, f"R{i}", rating=x)
    return _frame(rows)


ORIGIN_EFFECTS = {"Kenya": 0.0, "Peru": 0.3, "Brazil": 0.6}


def _origin_table(early: dict[str, int], late: dict[str, int]) -> pl.DataFrame:
    """Cells per origin in each period; late prices are 0.1 higher, a 2018 decoy."""
    rows: list[dict[str, object]] = []
    for year, cells, shift in ((2011, early, 0.0), (2024, late, 0.1)):
        for origin, n in cells.items():
            for i in range(n):
                rows += _model_rows(
                    year,
                    ORIGIN_EFFECTS[origin] + shift + 0.02 * i,
                    f"R{i}",
                    origin=origin,
                    rating=90.0 + i,
                )
    rows += _model_rows(2018, 9.0, "R0")
    return _frame(rows)


def _parts(result: pl.DataFrame) -> dict[str, float]:
    return dict(result.select("part", "log_points").iter_rows())


def test_oaxaca_splits_a_known_difference() -> None:
    parts = _parts(oaxaca(_oaxaca_table(), EARLY, LATE, ["rating"]))
    assert parts["rating"] == pytest.approx(0.5)
    assert parts["unexplained"] == pytest.approx(0.2)
    assert parts["total"] == pytest.approx(0.7)


def test_oaxaca_rows_are_groups_then_unexplained_then_total() -> None:
    result = oaxaca(_oaxaca_table(), EARLY, LATE, ["origin", "rating"])
    assert result["part"].to_list() == ["origin", "rating", "unexplained", "total"]
    assert _parts(result)["origin"] == 0.0  # a constant control explains nothing


def test_parts_sum_to_total() -> None:
    table = _origin_table(
        early={"Kenya": 3, "Peru": 2, "Brazil": 1},
        late={"Kenya": 1, "Peru": 2, "Brazil": 3},
    )
    parts = _parts(oaxaca(table, EARLY, LATE))
    total = parts.pop("total")
    assert sum(parts.values()) == pytest.approx(total)
    # The 2018 decoy (log price 9) is outside both periods.
    assert total < 1.0


def test_unchanged_control_explains_nothing() -> None:
    same = {"Kenya": 2, "Peru": 2}
    parts = _parts(oaxaca(_origin_table(same, same), EARLY, LATE, ["origin"]))
    assert parts["origin"] == pytest.approx(0.0, abs=1e-9)
    assert parts["unexplained"] == pytest.approx(0.1)


def test_group_share_does_not_depend_on_reference_level() -> None:
    table = _origin_table(
        early={"Kenya": 3, "Peru": 2, "Brazil": 1},
        late={"Kenya": 1, "Peru": 2, "Brazil": 3},
    )
    kenya = _parts(
        oaxaca(table, EARLY, LATE, ["origin"], references={"origin": "Kenya"})
    )
    peru = _parts(oaxaca(table, EARLY, LATE, ["origin"], references={"origin": "Peru"}))
    assert kenya["origin"] == pytest.approx(peru["origin"], abs=1e-9)
    assert kenya["origin"] > 0.1  # the late mix leans to dearer Brazil


def test_percent_is_exp_minus_one() -> None:
    total = oaxaca(_oaxaca_table(), EARLY, LATE, ["rating"]).filter(
        pl.col("part") == "total"
    )
    assert total["percent"][0] == pytest.approx(100 * (math.exp(0.7) - 1))


def test_oaxaca_needs_reviews_in_both_periods() -> None:
    with pytest.raises(ValueError, match="2030"):
        oaxaca(_oaxaca_table(), EARLY, range(2030, 2031), ["rating"])


def test_oaxaca_share_is_part_of_the_total_change() -> None:
    shares = dict(
        oaxaca(_oaxaca_table(), EARLY, LATE, ["rating"])
        .select("part", "share")
        .iter_rows()
    )
    assert shares["rating"] == pytest.approx(100 * 0.5 / 0.7)
    assert shares["unexplained"] == pytest.approx(100 * 0.2 / 0.7)
    assert shares["total"] == pytest.approx(100.0)


@pytest.mark.parametrize(
    ("low", "high", "reading"),
    [(82.1, 99.7, "below"), (85.1, 108.9, "includes"), (101.0, 120.0, "above")],
)
def test_interval_reading(low: float, high: float, reading: str) -> None:
    assert interval_reading(low, high) == reading


def _median_rows(
    year: int, log_price: float, roaster: str, **columns: float | str
) -> list[dict[str, object]]:
    """Three rows a cell, at -NOISE, 0 and +NOISE: the median is exact."""
    rows = _model_rows(year, log_price, roaster, **columns)
    return [*rows, rows[0] | {"log_price": log_price}]


def _median_table(
    years: dict[int, float],
    geisha_share: dict[int, float] | None = None,
    geisha_effect: float = 0.0,
) -> pl.DataFrame:
    rows: list[dict[str, object]] = []
    for year, effect in years.items():
        geisha_cells = round(4 * (geisha_share or {}).get(year, 0.0))
        for cell in range(4):
            geisha = 1.0 if cell < geisha_cells else 0.0
            rows += _median_rows(
                year, effect + geisha * geisha_effect, f"R{cell}", geisha=geisha
            )
    return _frame(rows)


def test_quantile_index_recovers_a_pure_year_effect() -> None:
    index = quantile_index(_median_table(years={2010: 0.0, 2011: math.log(1.2)}))
    assert index["index"].to_list() == pytest.approx([100.0, 120.0])
    assert index.columns == ["year", "index", "low", "high"]


def test_quantile_index_controls_remove_a_mix_effect() -> None:
    table = _median_table(
        years={2010: 0.0, 2011: 0.0},
        geisha_share={2010: 0.0, 2011: 0.5},
        geisha_effect=0.5,
    )
    index = quantile_index(table, ["variety_process"])
    assert index["index"][1] == pytest.approx(100.0)


def test_median_ignores_an_extreme_price() -> None:
    table = _median_table(years={2010: 0.0, 2011: 0.0})
    extreme = _frame(_model_rows(2011, 10.0, "R9")[:1]).with_columns(
        pl.lit("extreme").alias("slug")
    )
    table = pl.concat([table, extreme.select(table.columns)])
    assert year_index(table)["index"][1] > 150.0  # the mean is dragged up
    assert quantile_index(table)["index"][1] == pytest.approx(100.0, rel=0.02)


def test_bootstrap_interval_brackets_and_repeats() -> None:
    rng = np.random.default_rng(1)
    rows: list[dict[str, object]] = []
    for year in (2010, 2011):
        for roaster in range(8):
            rows += _median_rows(
                year, 0.1 * (year - 2010) + rng.normal(0, 0.2), f"R{roaster}"
            )
    table = _frame(rows)
    first = quantile_index(table, bootstrap=50, seed=3)
    again = quantile_index(table, bootstrap=50, seed=3)
    assert first.equals(again)
    row = first.row(1, named=True)
    assert row["low"] < row["index"] < row["high"]
