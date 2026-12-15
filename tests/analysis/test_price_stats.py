"""Price premiums: planted data whose premiums are known."""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest
from statsmodels.stats.multitest import multipletests

from coffee_review.analysis.flags import FLAGS
from coffee_review.analysis.price_stats import (
    benjamini_hochberg,
    fit_base,
    metric_premiums,
    origin_premiums,
    origin_test,
)

ORIGIN_EFFECTS = {
    "Kenya": 0.2,
    "Colombia": 0.0,
    "Ethiopia": -0.1,
    "Brazil": -0.1,
    "Other": 0.5,
    "Blend or unknown": -0.3,
}
YEAR_EFFECTS = {2010: 0.0, 2011: 0.05, 2012: 0.1, 2013: 0.15}
RATING_SLOPE = 0.03
NATURAL = 0.1
GRAMS_SLOPE = -0.3


def planted(
    *,
    rows: int = 600,
    seed: int = 0,
    noise: float = 0.02,
    origin_effects: dict[str, float] | None = None,
    origin_weights: dict[str, float] | None = None,
) -> pl.DataFrame:
    """A model table with known origin, year, rating, flag and pack effects."""
    rng = np.random.default_rng(seed)
    effects = origin_effects or ORIGIN_EFFECTS
    names = list(effects)
    weights = np.array([(origin_weights or {}).get(o, 1.0) for o in names])
    origin = rng.choice(names, size=rows, p=weights / weights.sum())
    year = rng.choice(list(YEAR_EFFECTS), size=rows)
    roaster = rng.integers(0, 40, size=rows)
    rating = rng.uniform(85, 96, size=rows)
    natural = rng.integers(0, 2, size=rows).astype(float)
    log_grams = np.log(rng.uniform(100, 500, size=rows))
    log_price = (
        np.array([effects[o] for o in origin])
        + np.array([YEAR_EFFECTS[y] for y in year])
        + RATING_SLOPE * (rating - 90)
        + NATURAL * natural
        + GRAMS_SLOPE * log_grams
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
            "roaster_country": [
                "Taiwan" if r < 10 else "United States" for r in roaster
            ],
            "roast": rng.choice(["Light", "Medium"], size=rows),
            "log_grams": log_grams,
            "sample": 0.0,
            "rating": rating,
        }
    )
    return frame.with_columns(
        *(pl.lit(0.0).alias(flag) for flag in FLAGS if flag != "natural"),
        natural=pl.Series(natural),
    )


def premiums(frame: pl.DataFrame, key: str = "origin") -> dict[str, float]:
    return dict(frame.select(key, "premium").iter_rows())


def test_origin_premiums_are_against_the_average_named_origin() -> None:
    out = origin_premiums(planted())
    effect = premiums(out)

    # The named countries' mean effect is (0.2 + 0 - 0.1 - 0.1) / 4 = 0.
    assert effect["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.02)
    assert effect["Ethiopia"] == pytest.approx(math.exp(-0.1) - 1, abs=0.02)
    assert effect["Other"] == pytest.approx(math.exp(0.5) - 1, abs=0.03)
    assert out.filter(pl.col("pooled"))["origin"].sort().to_list() == [
        "Blend or unknown",
        "Other",
    ]
    assert out["reviews"].sum() == 600


def test_average_ignores_pools_whatever_the_reference() -> None:
    # "Other" is the commonest level, so it is the regression's reference.
    out = origin_premiums(planted(origin_weights={"Other": 6.0}))
    effect = premiums(out)

    assert effect["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.02)
    assert effect["Colombia"] == pytest.approx(0.0, abs=0.02)
    assert effect["Other"] == pytest.approx(math.exp(0.5) - 1, abs=0.03)


def test_premium_intervals_bracket_and_p_is_small_for_a_real_effect() -> None:
    out = origin_premiums(planted())
    kenya = out.filter(pl.col("origin") == "Kenya").row(0, named=True)

    assert (out["low"] < out["premium"]).all()
    assert (out["premium"] < out["high"]).all()
    assert kenya["p"] < 1e-6
    assert kenya["p_adjusted"] >= kenya["p"]


def test_origin_test_rejects_planted_effects_and_not_null_data() -> None:
    statistic, df, p = origin_test(planted())
    null = dict.fromkeys(ORIGIN_EFFECTS, 0.0)
    _, _, p_null = origin_test(planted(origin_effects=null, noise=0.1))

    assert df == len(ORIGIN_EFFECTS) - 1
    assert statistic > 100
    assert p < 1e-6
    assert p_null > 0.01


def test_metric_premiums_recover_rating_and_flag() -> None:
    m = premiums(metric_premiums(planted()), key="metric")

    assert m["rating"] == pytest.approx(math.exp(RATING_SLOPE) - 1, abs=0.005)
    assert m["natural"] == pytest.approx(math.exp(NATURAL) - 1, abs=0.02)


def test_doubling_pack_size_premium() -> None:
    m = premiums(metric_premiums(planted()), key="metric")

    assert m["doubling pack size"] == pytest.approx(2**GRAMS_SLOPE - 1, abs=0.02)


def test_metric_premiums_have_adjusted_p() -> None:
    out = metric_premiums(planted())

    assert {"metric", "premium", "low", "high", "p", "p_adjusted"} <= set(out.columns)
    assert not any(name.startswith("origin=") for name in out["metric"])
    assert (out["p_adjusted"] >= out["p"]).all()


def test_roaster_effects_drop_roaster_country_and_still_recover_origins() -> None:
    table = planted()
    fit = fit_base(table, roaster_effects=True)
    effect = premiums(origin_premiums(table, roaster_effects=True))

    assert not any(name.startswith("roaster_country=") for name in fit.names)
    assert any(name.startswith("roaster=") for name in fit.names)
    assert effect["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.02)


def test_constant_column_is_dropped_not_singular() -> None:
    table = planted().with_columns(natural=pl.lit(0.0))
    out = metric_premiums(table)

    assert "natural" not in set(out["metric"])
    assert out["premium"].is_finite().all()


def test_benjamini_hochberg_matches_statsmodels_and_keeps_nan() -> None:
    p = np.array([0.01, 0.04, np.nan, 0.03, 0.5])
    adjusted = benjamini_hochberg(p)
    expected = multipletests(p[~np.isnan(p)], method="fdr_bh")[1]

    assert np.isnan(adjusted[2])
    assert np.allclose(adjusted[~np.isnan(p)], expected)


def test_benjamini_hochberg_ties_and_bounds() -> None:
    adjusted = benjamini_hochberg(np.array([0.9, 0.9, 0.9, 0.001]))

    assert adjusted.max() <= 1.0
    assert adjusted[0] == adjusted[1] == adjusted[2]
