"""Tests for the gold stage: dbt builds the gold tables from the enriched layer."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import duckdb
import polars as pl
import pytest

from coffee_review.pipeline.gold import (
    BaseYearMismatchError,
    GoldBuildError,
    GoldRunResult,
    run_gold,
)
from coffee_review.storage.silver.enriched_store import EnrichedLayerMissingError
from coffee_review.storage.silver.keywords_store import KeywordsLayerMissingError
from tests.gold_fixture import (
    KEYWORD_FIXTURE_ROWS,
    ROASTED_FIXTURE_ROWS,
    write_fixture_enriched,
    write_fixture_keywords,
)

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.slow

TEXT = {"blind_assessment", "notes", "bottom_line"}


def build(tmp_path: Path, base_year: int = 2025) -> GoldRunResult:
    return run_gold(
        enriched_dir=tmp_path / "enriched",
        keywords_dir=tmp_path / "keywords",
        gold_path=tmp_path / "gold" / "coffee.duckdb",
        base_year=base_year,
    )


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[GoldRunResult, Path]:
    data = tmp_path_factory.mktemp("data")
    write_fixture_enriched(data)
    write_fixture_keywords(data)
    return build(data), data / "gold" / "coffee.duckdb"


def query(path: Path, sql: str) -> pl.DataFrame:
    with duckdb.connect(str(path), read_only=True) as con:
        frame: pl.DataFrame = con.sql(sql).pl()
        return frame


def columns(path: Path, table: str) -> list[str]:
    return query(path, f"select * from {table} limit 0").columns


def test_gold_builds_four_tables(built: tuple[GoldRunResult, Path]) -> None:
    result, _ = built

    assert set(result.rows) == {
        "reviews",
        "roasters",
        "green_reviews",
        "review_keywords",
    }
    assert result.rows["review_keywords"] == KEYWORD_FIXTURE_ROWS
    assert result.rows["reviews"] == ROASTED_FIXTURE_ROWS
    assert result.rows["green_reviews"] == 1
    assert result.tests_passed > 0


def test_gold_has_no_review_text(built: tuple[GoldRunResult, Path]) -> None:
    _, path = built

    for table in ("reviews", "roasters", "green_reviews"):
        assert TEXT.isdisjoint(columns(path, table))


def test_prices_have_stable_names(built: tuple[GoldRunResult, Path]) -> None:
    _, path = built

    names = columns(path, "reviews")
    assert {"price_usd_real", "price_per_100g_real", "price_reference_year"} <= set(
        names
    )
    assert not [name for name in names if "2025" in name]
    years = query(path, "select distinct price_reference_year from reviews")
    assert years.to_series().to_list() == [2025]


def test_pod_price_has_no_per_100g(built: tuple[GoldRunResult, Path]) -> None:
    _, path = built

    pod = query(path, "select * from reviews where slug = 'e'")

    assert pod["price_conversion"][0] == "converted"
    assert pod["price_per_100g_real"][0] is None


def test_roaster_summary(built: tuple[GoldRunResult, Path]) -> None:
    _, path = built

    row = query(path, "select * from roasters where roaster = 'B Roaster'").row(
        0, named=True
    )

    assert row["reviews"] == 3
    assert row["first_review_month"] == date(2020, 5, 1)
    assert row["last_review_month"] == date(2021, 9, 1)
    assert row["median_price_per_100g_real"] == 2000.0  # only c is per 100 g


def test_empty_green_table_builds(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path, green_rows=False)
    write_fixture_keywords(tmp_path)

    assert build(tmp_path).rows["green_reviews"] == 0


def test_missing_enriched_layer(tmp_path: Path) -> None:
    with pytest.raises(EnrichedLayerMissingError, match="run enrich first"):
        build(tmp_path)


def test_missing_keyword_layer(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)

    with pytest.raises(KeywordsLayerMissingError, match="run keywords first"):
        build(tmp_path)


def test_stale_keywords_fail_and_keep_the_last_good_gold(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path)
    build(tmp_path)
    path = tmp_path / "keywords" / "review_keywords.parquet"
    frame = pl.read_parquet(path)
    stale = frame.head(1).with_columns(pl.lit("not-a-review").alias("slug"))
    pl.concat([frame, stale]).write_parquet(path)

    with pytest.raises(GoldBuildError) as caught:
        build(tmp_path)

    assert "relationships" in str(caught.value)
    gold_file = tmp_path / "gold" / "coffee.duckdb"
    assert query(gold_file, "select count(*) as n from review_keywords")["n"][0] == (
        KEYWORD_FIXTURE_ROWS
    )


def test_base_year_mismatch(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path)

    with pytest.raises(BaseYearMismatchError) as caught:
        build(tmp_path, base_year=2024)

    message = str(caught.value)
    assert "2024" in message
    assert "2025" in message
    assert "coffee-review enrich" in message


def test_failed_dbt_test_names_it(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path)
    path = tmp_path / "enriched" / "roasted" / "reviews.parquet"
    frame = pl.read_parquet(path)
    pl.concat([frame, frame.head(1)]).write_parquet(path)

    with pytest.raises(GoldBuildError) as caught:
        build(tmp_path)

    message = str(caught.value)
    assert "unique" in message
    assert "slug" in message
    assert "gold is incomplete" in message


def test_failed_build_leaves_the_earlier_gold_file(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path)
    build(tmp_path)
    gold_dir = tmp_path / "gold"
    path = tmp_path / "enriched" / "roasted" / "reviews.parquet"
    frame = pl.read_parquet(path)
    pl.concat([frame, frame.head(1)]).write_parquet(path)

    with pytest.raises(GoldBuildError):
        build(tmp_path)

    gold_file = gold_dir / "coffee.duckdb"
    assert query(gold_file, "select count(*) as n from reviews")["n"][0] == (
        ROASTED_FIXTURE_ROWS
    )
    assert query(gold_file, "select count(*) as n from roasters")["n"][0] == 3
    assert [p.name for p in gold_dir.iterdir()] == ["coffee.duckdb"]


def test_summary_line() -> None:
    result = GoldRunResult(
        rows={
            "reviews": 9354,
            "roasters": 1473,
            "green_reviews": 110,
            "review_keywords": 426657,
        },
        tests_passed=41,
        elapsed_seconds=3.0,
        location="data/gold/coffee.duckdb",
    )

    assert result.summary() == (
        "gold: 9,354 reviews · 1,473 roasters · 110 green reviews"
        " · 426,657 review keywords · 41 tests passed"
    )
