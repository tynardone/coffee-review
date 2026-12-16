"""Findings for the dashboard: planted data whose answers are known."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import pytest

from coffee_review.analysis.findings import (
    MIN_PRICED,
    PriceFindings,
    findings_from_table,
    price_findings,
)
from coffee_review.dashboard.queries import connect
from coffee_review.pipeline.gold import run_gold
from tests.analysis.test_price_stats import planted
from tests.gold_fixture import write_fixture_enriched, write_fixture_keywords

if TYPE_CHECKING:
    from pathlib import Path

GEISHA = 0.4


def table(
    *,
    rows: int = 800,
    origin_effects: dict[str, float] | None = None,
    year_shift: dict[int, float] | None = None,
) -> pl.DataFrame:
    """The planted price table, plus Geisha at +0.4 and an optional year trend."""
    frame = planted(rows=rows, origin_effects=origin_effects)
    rng = np.random.default_rng(3)
    geisha = (rng.random(frame.height) < 0.2).astype(float)
    shift = np.array([(year_shift or {}).get(y, 0.0) for y in frame["year"]])
    return frame.with_columns(
        geisha=pl.Series(geisha),
        log_price=pl.col("log_price") + GEISHA * pl.Series(geisha) + pl.Series(shift),
    )


def findings(frame: pl.DataFrame) -> PriceFindings:
    result = findings_from_table(frame)
    assert result is not None
    return result


def test_too_few_priced_reviews_give_none() -> None:
    assert findings_from_table(table(rows=MIN_PRICED - 100)) is None


def test_no_first_year_gives_none() -> None:
    assert findings_from_table(table().filter(pl.col("year") != 2010)) is None


def test_index_starts_at_100_and_brackets() -> None:
    f = findings(table())
    first = f.index.row(0, named=True)

    assert f.index.columns == ["year", "raw", "like_for_like", "low", "high"]
    assert first["year"] == 2010
    assert first["raw"] == pytest.approx(100)
    assert first["like_for_like"] == pytest.approx(100)
    assert (f.index["low"] <= f.index["like_for_like"]).all()
    assert (f.index["like_for_like"] <= f.index["high"]).all()


def test_origins_mark_pools_and_findings() -> None:
    f = findings(table())
    row = {r["origin"]: r for r in f.origins.iter_rows(named=True)}

    assert f.origins.columns == [
        "origin",
        "raw",
        "like_for_like",
        "low",
        "high",
        "pooled",
        "finding",
    ]
    assert row["Other"]["pooled"]
    assert row["Blend or unknown"]["pooled"]
    assert not row["Kenya"]["pooled"]
    assert row["Kenya"]["finding"]


def test_features_hold_only_findings_with_labels() -> None:
    f = findings(table())
    features = set(f.features["feature"])

    assert f.features.columns == ["feature", "premium", "low", "high"]
    assert "Geisha" in features
    assert "One rating point" in features
    assert "Anaerobic process" not in features  # constant in the planted data


def test_four_takeaways_name_the_dearest_named_origin() -> None:
    takeaways = findings(table()).takeaways

    assert len(takeaways) == 4
    assert "Kenya" in takeaways[1]
    assert "Other" not in takeaways[1]


def test_rise_takeaway_follows_the_interval() -> None:
    # planted() already has a +0.15 trend over 2010-2013; cancel it for "flat".
    flat = findings(table(year_shift={2011: -0.05, 2012: -0.1, 2013: -0.15}))
    rising = findings(table(year_shift={2013: 0.3}))
    falling = findings(table(year_shift={2011: -0.1, 2012: -0.3, 2013: -0.5}))

    assert "no clear change" in flat.takeaways[0]
    assert "dearer" in rising.takeaways[0]
    assert "cheaper" in falling.takeaways[0]


def test_no_dear_origin_has_a_true_sentence() -> None:
    even = dict.fromkeys(["Kenya", "Colombia", "Ethiopia", "Brazil"], 0.0)
    f = findings(table(origin_effects=even | {"Other": 0.0, "Blend or unknown": 0.0}))

    assert "no origin" in f.takeaways[1].lower()
    assert "no origin" in f.takeaways[2].lower()


def test_price_findings_on_fixture_gold_is_none(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path)
    gold = tmp_path / "gold" / "coffee.duckdb"
    run_gold(
        enriched_dir=tmp_path / "enriched",
        keywords_dir=tmp_path / "keywords",
        gold_path=gold,
        base_year=2025,
    )
    con = connect(gold)
    try:
        assert price_findings(con) is None
    finally:
        con.close()
