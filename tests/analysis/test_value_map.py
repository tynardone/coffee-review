"""The value map: coffees planted above or below a known typical price."""

from __future__ import annotations

import math

import numpy as np
import polars as pl

from coffee_review.analysis.price_robustness import pack_bands
from coffee_review.analysis.value_map import (
    ValueMap,
    extremes,
    origin_label,
    value_from_table,
)
from tests.analysis.test_price_stats import (
    GRAMS_SLOPE,
    ORIGIN_EFFECTS,
    RATING_SLOPE,
    planted,
)

PACKS = (113.0, 227.0, 340.0, 340.0, 454.0)
"""Common bag sizes; 340 g twice so the 300–400 g band is the commonest."""


def coffees(
    *,
    rows: int = 900,
    origin_effects: dict[str, float] | None = None,
    seed: int = 1,
) -> pl.DataFrame:
    """A model table priced exactly by origin, rating and pack, plus tiny noise."""
    effects = origin_effects or ORIGIN_EFFECTS
    frame = planted(rows=rows, origin_effects=effects)
    rng = np.random.default_rng(seed)
    grams = rng.choice(PACKS, size=frame.height)
    origin = np.array([effects[o] for o in frame["origin"]])
    rating = frame["rating"].to_numpy()
    log_price = (
        1.5
        + origin
        + RATING_SLOPE * (rating - 90)
        + GRAMS_SLOPE * np.log(grams)
        + rng.normal(0, 0.01, size=frame.height)
    )
    return frame.with_columns(
        log_grams=pl.Series(np.log(grams)), log_price=pl.Series(log_price)
    )


def fitted(table: pl.DataFrame) -> ValueMap:
    result = value_from_table(table)
    assert result is not None
    return result


def test_pack_bands_label_and_place_each_pack() -> None:
    labels, index = pack_bands(np.array([50.0, 150.0, 340.0, 650.0]))
    assert labels == [
        "under 100 g",
        "100–200 g",
        "200–300 g",
        "300–400 g",
        "400–600 g",
        "600 g and over",
    ]
    assert index.tolist() == [0, 1, 3, 5]


def test_a_marked_up_coffee_is_found_in_both_views() -> None:
    # No origin effects, so typical is the same in both views.
    table = coffees(origin_effects=dict.fromkeys(ORIGIN_EFFECTS, 0.0))
    marked = [f"s{i}" for i in range(5)]
    table = table.with_columns(
        log_price=pl.when(pl.col("slug").is_in(marked))
        .then(pl.col("log_price") + math.log(1.5))
        .otherwise(pl.col("log_price"))
    )
    result = fitted(table).coffees
    up = result.filter(pl.col("slug").is_in(marked))
    assert (up["vs_rating"] - 0.5).abs().max() < 0.05  # type: ignore[operator]
    assert (up["vs_origin"] - 0.5).abs().max() < 0.05  # type: ignore[operator]
    rest = result.filter(~pl.col("slug").is_in(marked))
    assert float(rest["vs_origin"].abs().median()) < 0.05  # type: ignore[arg-type]


def test_pack_size_is_held_fixed() -> None:
    result = fitted(coffees(origin_effects=dict.fromkeys(ORIGIN_EFFECTS, 0.0)))
    by_band = result.coffees.group_by("band").agg(pl.col("vs_rating").median())
    medians = dict(by_band.iter_rows())
    assert abs(medians["100–200 g"] - medians["400–600 g"]) < 0.05


def test_origin_view_compares_within_origin() -> None:
    effects = dict.fromkeys(ORIGIN_EFFECTS, 0.0) | {"Kenya": 0.5}
    result = fitted(coffees(origin_effects=effects)).coffees
    kenya = result.filter(pl.col("origin") == "Kenya")
    assert float(kenya["vs_rating"].median()) > 0.3  # type: ignore[arg-type]
    assert abs(float(kenya["vs_origin"].median())) < 0.05  # type: ignore[arg-type]


def test_typical_line_rises_with_rating_in_the_commonest_band() -> None:
    table = coffees()
    result = fitted(table)
    assert result.band == "300–400 g"
    ratings = result.line["rating"].to_list()
    low = np.quantile(table["rating"].to_numpy(), 0.01)
    high = table["rating"].max()
    assert ratings == list(range(math.floor(low), math.ceil(high) + 1))  # type: ignore[arg-type]
    typical = result.line["typical"].to_numpy()
    assert np.all(np.diff(typical) > 0)


def test_typical_line_skips_the_sparse_low_ratings() -> None:
    # A handful of very low ratings mustn't stretch the line (a curve fitted
    # mostly on 85-96 bends back up when drawn down to 60).
    table = coffees()
    low = [f"s{i}" for i in range(5)]
    table = table.with_columns(
        rating=pl.when(pl.col("slug").is_in(low))
        .then(pl.lit(60.0))
        .otherwise(pl.col("rating"))
    )
    assert fitted(table).line["rating"].min() >= 84  # type: ignore[operator]


def test_a_rare_band_gets_its_own_typical_price() -> None:
    table = coffees()
    rare = [f"s{i}" for i in range(30)]
    table = table.with_columns(
        log_grams=pl.when(pl.col("slug").is_in(rare))
        .then(pl.lit(math.log(700.0)))
        .otherwise(pl.col("log_grams")),
        log_price=pl.when(pl.col("slug").is_in(rare))
        .then(pl.col("log_price") + math.log(0.7))
        .otherwise(pl.col("log_price")),
    )
    result = fitted(table).coffees.filter(pl.col("slug").is_in(rare))
    assert set(result["band"]) == {"600 g and over"}
    assert abs(float(result["vs_rating"].median())) < 0.05  # type: ignore[arg-type]


def test_too_few_coffees_give_none() -> None:
    assert value_from_table(coffees(rows=400)) is None


def test_one_rating_value_gives_none_not_an_error() -> None:
    assert value_from_table(coffees().with_columns(rating=pl.lit(92.0))) is None


def test_extremes_sort_and_stop_at_what_there_is() -> None:
    frame = pl.DataFrame({"slug": ["a", "b", "c"], "vs_rating": [0.1, -0.4, 0.7]})
    above, below = extremes(frame, "vs_rating", n=10)
    assert above["slug"].to_list() == ["c", "a", "b"]
    assert below["slug"].to_list() == ["b", "a", "c"]


def test_pooled_origin_is_labelled() -> None:
    assert origin_label("Other") == "Other (pooled)"
    assert origin_label("Kenya") == "Kenya"


def test_sample_vials_do_not_set_the_price_of_small_bags() -> None:
    # 20 g sample vials cost far more per gram than 99 g (3.5 oz) bags; if
    # they share a band, the vials set the bags' typical price.
    table = coffees(origin_effects=dict.fromkeys(ORIGIN_EFFECTS, 0.0))
    vials = [f"s{i}" for i in range(30)]
    bags = [f"s{i}" for i in range(30, 45)]
    table = table.with_columns(
        log_grams=pl.when(pl.col("slug").is_in(vials))
        .then(pl.lit(math.log(20.0)))
        .when(pl.col("slug").is_in(bags))
        .then(pl.lit(math.log(99.0)))
        .otherwise(pl.col("log_grams")),
        log_price=pl.when(pl.col("slug").is_in(vials))
        .then(pl.col("log_price") + math.log(10.0))
        .otherwise(pl.col("log_price")),
    )
    result = fitted(table).coffees.filter(pl.col("slug").is_in(bags))
    assert abs(float(result["vs_rating"].median())) < 0.25  # type: ignore[arg-type]
