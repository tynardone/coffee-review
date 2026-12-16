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
    heldout_r2,
    joint_keyword_premiums,
    keyword_indicators,
    keyword_premiums,
    metric_premiums,
    origin_premiums,
    origin_test,
    roaster_folds,
    solid_keywords,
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


WORD_EFFECTS = {"pricey": 0.15, "cheap": -0.1, "noise": 0.0}


def with_words(
    *, seed: int = 1, duplicate: bool = False
) -> tuple[pl.DataFrame, pl.DataFrame]:
    """The planted table plus three keywords with known effects (and pairs)."""
    table = planted()
    rng = np.random.default_rng(seed)
    present = {w: rng.random(table.height) < 0.4 for w in WORD_EFFECTS}
    shift = np.zeros(table.height)
    for word, effect in WORD_EFFECTS.items():
        shift += effect * present[word]
    table = table.with_columns(pl.col("log_price") + pl.Series(shift))
    slugs = table["slug"].to_list()
    rows = [(slugs[i], w) for w, mask in present.items() for i in np.flatnonzero(mask)]
    if duplicate:
        rows += [(s, "pricey2") for s, w in rows if w == "pricey"]
    pairs = pl.DataFrame(
        rows, schema={"slug": pl.String, "keyword": pl.String}, orient="row"
    )
    return table, pairs


def test_keyword_premiums_find_planted_words() -> None:
    table, pairs = with_words()
    x, words, _ = keyword_indicators(table, pairs)
    row = {
        r["keyword"]: r for r in keyword_premiums(table, x, words).iter_rows(named=True)
    }

    assert row["pricey"]["significant"]
    assert row["pricey"]["premium"] == pytest.approx(math.exp(0.15) - 1, abs=0.03)
    assert row["cheap"]["significant"]
    assert row["cheap"]["premium"] < 0
    assert not row["noise"]["significant"]
    assert row["pricey"]["p_adjusted"] >= row["pricey"]["p"]


def test_keyword_indicators_follow_table_order_and_min_reviews() -> None:
    table = planted(rows=200)
    slugs = table["slug"].to_list()
    pairs = pl.DataFrame(
        [(s, "rare") for s in slugs[:49]]
        + [(s, "edge") for s in slugs[:50]]
        + [(s, "everywhere") for s in slugs[:151]],
        schema={"slug": pl.String, "keyword": pl.String},
        orient="row",
    )
    x, words, counts = keyword_indicators(table, pairs)

    assert words == ["edge"]
    assert counts == [50]
    assert x[:, 0].tolist() == [1.0] * 50 + [0.0] * 150


def test_joint_model_marks_a_duplicated_keyword_not_estimable() -> None:
    table, pairs = with_words(duplicate=True)
    x, words, _ = keyword_indicators(table, pairs)
    joint = dict(
        joint_keyword_premiums(table, x, words).select("keyword", "premium").iter_rows()
    )
    pair = [joint["pricey"], joint["pricey2"]]

    assert sum(math.isnan(v) for v in pair) == 1
    kept = next(v for v in pair if not math.isnan(v))
    assert kept == pytest.approx(math.exp(0.15) - 1, abs=0.03)


def test_solid_needs_same_sign_and_interval_excluding_zero() -> None:
    single = pl.DataFrame(
        {
            "keyword": ["a", "b", "c"],
            "premium": [0.1, 0.1, 0.1],
            "significant": [True, True, False],
        }
    )
    joint = pl.DataFrame(
        {
            "keyword": ["a", "b", "c"],
            "premium": [0.08, -0.02, 0.1],
            "low": [0.02, -0.05, 0.05],
            "high": [0.14, 0.01, 0.15],
        }
    )
    out = solid_keywords(single, joint)

    assert dict(out.select("keyword", "solid").iter_rows()) == {
        "a": True,
        "b": False,
        "c": False,
    }


def test_heldout_r2_improves_with_planted_keywords() -> None:
    table, pairs = with_words()
    x, _, _ = keyword_indicators(table, pairs)
    r = heldout_r2(table, x)

    assert r.height == 5
    assert (r["r2_keywords"] > r["r2_base"]).all()


def test_heldout_r2_noise_keyword_adds_nothing() -> None:
    table, pairs = with_words()
    x, words, _ = keyword_indicators(table, pairs)
    r = heldout_r2(table, x[:, [words.index("noise")]])

    assert (r["r2_keywords"] - r["r2_base"]).mean() == pytest.approx(0.0, abs=0.01)


def test_heldout_folds_keep_roasters_apart() -> None:
    table = planted()
    folds = roaster_folds(table, folds=5, seed=0)
    per_roaster = (
        table.with_columns(fold=pl.Series(folds))
        .group_by("roaster")
        .agg(pl.col("fold").n_unique())
    )

    assert set(folds.tolist()) == {0, 1, 2, 3, 4}
    assert (per_roaster["fold"] == 1).all()


def test_keyword_that_only_marks_an_origin_has_a_premium_only_without_controls() -> (
    None
):
    table = planted()
    rng = np.random.default_rng(2)
    kenya = (table["origin"] == "Kenya").to_numpy()
    floral = np.where(
        kenya, rng.random(table.height) < 0.9, rng.random(table.height) < 0.1
    )
    slugs = table["slug"].to_list()
    pairs = pl.DataFrame(
        {
            "slug": [s for s, f in zip(slugs, floral, strict=True) if f],
            "keyword": "floral",
        }
    )
    x, words, _ = keyword_indicators(table, pairs)

    alone = keyword_premiums(table, x, words, controls=()).row(0, named=True)
    controlled = keyword_premiums(table, x, words).row(0, named=True)

    assert alone["significant"]
    assert alone["premium"] > 0.1
    assert not controlled["significant"]


def test_within_roaster_origin_without_a_multi_origin_seller_is_nan() -> None:
    base = planted()
    extra = planted(rows=40, seed=5, origin_effects={"Yemen": 0.6}).with_columns(
        slug=pl.format("y{}", pl.col("slug")),
        roaster=pl.when(pl.col("slug").str.ends_with("0"))
        .then(pl.lit("Y1"))
        .otherwise(pl.lit("Y2")),
    )
    out = origin_premiums(pl.concat([base, extra]), roaster_effects=True)
    effect = premiums(out)

    assert math.isnan(effect["Yemen"])
    assert effect["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.02)


def test_origin_whose_column_is_dropped_is_not_estimable() -> None:
    # Every 2013 review is from Yemen and Yemen is only reviewed in 2013, so
    # the Yemen column repeats the 2013 dummy and is dropped.
    table = planted().filter(pl.col("year") != 2013)
    yemen = planted(rows=60, seed=7, origin_effects={"Yemen": 0.6}).with_columns(
        slug=pl.format("y{}", pl.col("slug")),
        year=pl.lit(2013).cast(table["year"].dtype),
    )
    out = origin_premiums(pl.concat([table, yemen]))
    effect = premiums(out)

    assert math.isnan(effect["Yemen"])
    assert effect["Kenya"] == pytest.approx(math.exp(0.2) - 1, abs=0.02)


def test_origin_premiums_with_fewer_controls_absorb_a_confounded_flag() -> None:
    # Ethiopia is always natural, so without the process flags its premium
    # carries the natural effect too.
    table = planted().with_columns(
        natural=pl.when(pl.col("origin") == "Ethiopia")
        .then(1.0)
        .otherwise(pl.col("natural"))
    )
    table = table.with_columns(
        log_price=pl.col("log_price")
        + pl.when(pl.col("origin") == "Ethiopia").then(NATURAL).otherwise(0.0)
        * (1 - planted()["natural"])
    )
    full = premiums(origin_premiums(table))
    without = premiums(
        origin_premiums(
            table, controls=("origin", "roaster_country", "pack", "roast", "rating")
        )
    )

    assert full["Ethiopia"] == pytest.approx(math.exp(-0.1) - 1, abs=0.02)
    # About half the other coffees are natural too, and Ethiopia is a quarter
    # of the average, so it gains about 0.1 * 0.5 * 0.75, roughly 4 points.
    assert without["Ethiopia"] > full["Ethiopia"] + 0.02


def test_origin_premiums_need_origin_among_the_controls() -> None:
    with pytest.raises(ValueError, match="origin"):
        origin_premiums(planted(), controls=("rating",))
