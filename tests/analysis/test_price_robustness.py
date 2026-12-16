"""Robustness checks for the price findings: planted data whose answers are known."""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest

from coffee_review.analysis.price_robustness import (
    curvature,
    heldout_r2_ridge,
    median_regression_check,
    origin_seller_jackknife,
    pack_bins,
    robustness_table,
    slope_at,
)
from tests.analysis.test_findings import GEISHA, table
from tests.analysis.test_price_stats import RATING_SLOPE

WATCH = ("Kenya", "Ethiopia")


def test_robustness_table_has_every_check() -> None:
    out = robustness_table(table(), origins=WATCH, leave_out=2)

    assert out["check"].to_list()[:5] == [
        "As published",
        "Rating not held fixed",
        "Within roaster",
        "US-dollar prices only",
        "Sample packs dropped",
    ]
    biggest = (
        table()
        .group_by("roaster")
        .len()
        .sort(["len", "roaster"], descending=[True, False])["roaster"]
        .head(2)
        .to_list()
    )
    assert out["check"].to_list()[5:] == [f"Without {r}" for r in biggest]
    assert {"reviews", "index", "low", "high", "geisha", "Kenya", "Ethiopia"} <= set(
        out.columns
    )


def test_robustness_table_recovers_planted_effects() -> None:
    out = robustness_table(table(), origins=WATCH, leave_out=1)
    published = out.row(0, named=True)

    # Kenya +0.2 and Ethiopia -0.1 against named mean 0; Geisha +0.4.
    assert published["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.03)
    assert published["geisha"] == pytest.approx(math.exp(GEISHA) - 1, abs=0.03)
    # The planted 2013 year effect is 0.15.
    assert published["index"] == pytest.approx(100 * math.exp(0.15), abs=2)
    assert published["low"] < published["index"] < published["high"]


def test_dropping_the_rating_control_shows_rating_drift() -> None:
    # Ratings rise 2 points a year and price follows them.
    frame = table()
    drift = (pl.col("year") - 2010) * 2.0
    frame = frame.with_columns(
        rating=pl.col("rating") + drift,
        log_price=pl.col("log_price") + RATING_SLOPE * drift,
    )
    out = robustness_table(frame, origins=WATCH, leave_out=0)
    held, free = out.row(0, named=True), out.row(1, named=True)

    assert held["index"] == pytest.approx(100 * math.exp(0.15), abs=2)
    assert free["index"] == pytest.approx(
        100 * math.exp(0.15 + RATING_SLOPE * 6), abs=3
    )


def test_pack_bins_are_against_the_commonest_bin() -> None:
    frame = table()
    out = pack_bins(frame, edges=(200, 300, 400))

    assert out["bin"].to_list() == [
        "under 200 g",
        "200–300 g",
        "300–400 g",
        "400 g and over",
    ]
    assert out["reviews"].sum() == frame.height
    reference = out.filter(pl.col("reference")).row(0, named=True)
    assert reference["reviews"] == out["reviews"].max()
    assert reference["premium"] == 0.0
    # Planted: log price falls 0.3 per log gram, so smaller bags cost more per 100 g.
    premiums = out["premium"].to_list()
    assert premiums == sorted(premiums, reverse=True)


def test_curvature_finds_a_planted_squared_term() -> None:
    frame = table()
    centred = pl.col("rating") - pl.col("rating").mean()
    curved = frame.with_columns(log_price=pl.col("log_price") + 0.004 * centred**2)

    found = curvature(curved, "rating")
    flat = curvature(frame, "rating")

    assert found["estimate"] == pytest.approx(0.004, abs=0.001)
    assert found["low"] > 0
    assert flat["low"] < 0 < flat["high"]


def test_slope_at_a_straight_line_is_the_same_everywhere() -> None:
    out = slope_at(table(), "rating", (87.0, 95.0))

    assert out["at"].to_list() == [87.0, 95.0]
    for premium in out["premium"]:
        assert premium == pytest.approx(math.exp(RATING_SLOPE) - 1, abs=0.005)


def test_slope_at_follows_a_curve() -> None:
    frame = table()
    centred = pl.col("rating") - pl.col("rating").mean()
    curved = frame.with_columns(log_price=pl.col("log_price") + 0.004 * centred**2)
    low, high = slope_at(curved, "rating", (87.0, 95.0))["premium"].to_list()

    assert high > low


def test_seller_jackknife_drops_each_top_seller() -> None:
    frame = table()
    sellers = (
        frame.filter(pl.col("origin") == "Kenya")
        .group_by("roaster")
        .len()
        .sort(["len", "roaster"], descending=[True, False])
    )
    out = origin_seller_jackknife(frame, "Kenya", sellers=3)

    assert out["dropped"].to_list() == sellers["roaster"].head(3).to_list()
    assert out["reviews_dropped"].to_list() == sellers["len"].head(3).to_list()
    for premium in out["premium"]:
        assert premium == pytest.approx(math.exp(0.2) - 1, abs=0.03)


def test_ridge_r2_doesnt_reward_noise_keywords() -> None:
    frame = table()
    noise = (
        np.random.default_rng(5).integers(0, 2, size=(frame.height, 30)).astype(float)
    )
    out = heldout_r2_ridge(frame, noise, folds=4)

    assert out.columns == ["fold", "r2_base", "r2_keywords"]
    assert out.height == 4
    base = float(out["r2_base"].mean())  # type: ignore[arg-type]
    keywords = float(out["r2_keywords"].mean())  # type: ignore[arg-type]
    assert base > 0.5
    assert keywords <= base + 0.01


def test_median_regression_agrees_with_ols_on_clean_data() -> None:
    out = median_regression_check(table(), ("geisha", "rating", "log_grams"))

    assert out["metric"].to_list() == ["geisha", "rating", "log_grams"]
    for row in out.iter_rows(named=True):
        assert row["median"] == pytest.approx(row["ols"], abs=0.01)


def test_within_roaster_check_has_no_redundant_columns() -> None:
    import warnings

    with warnings.catch_warnings():
        warnings.simplefilter("error")
        robustness_table(table(), origins=WATCH, leave_out=0)
