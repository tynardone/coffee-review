"""Tests for the contract checks and the job, over a temp data folder."""

from __future__ import annotations

from typing import TYPE_CHECKING

import dagster as dg
import polars as pl
import pytest

from coffee_review.models.economic import CPI_SCHEMA, FX_SCHEMA
from coffee_review.orchestration.definitions import defs
from coffee_review.orchestration.defs import checks, economic, reviews
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.pipeline import clean as clean_stage
from coffee_review.storage.clean_store import ParquetCleanStore
from coffee_review.storage.economic_store import EconomicStore
from coffee_review.storage.enriched_store import ParquetEnrichedStore
from coffee_review.storage.parsed_store import ParquetParsedStore
from tests.models.test_clean_contract import frame
from tests.models.test_enriched_contract import enriched
from tests.orchestration.test_review_assets import clean_result
from tests.pipeline.test_clean import green, roasted
from tests.pipeline.test_enrich import cpi_rows

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings
    from coffee_review.pipeline.clean import CleanRunResult

SIX = {
    "raw_reviews",
    "parsed_reviews",
    "clean_reviews",
    "fx_rates",
    "cpi",
    "enriched_reviews",
}
ASSETS = [
    reviews.raw_reviews,
    reviews.parsed_reviews,
    reviews.clean_reviews,
    economic.fx_rates,
    economic.cpi,
    reviews.enriched_reviews,
]
CHECKS = [
    checks.clean_tables_meet_contract,
    checks.fx_table_meets_contract,
    checks.cpi_table_meets_contract,
    checks.enriched_tables_meet_contract,
]


def write_economic(data: Path) -> None:
    economic_store = EconomicStore(data)
    economic_store.write_table("fx", pl.DataFrame([], schema=FX_SCHEMA, orient="row"))
    rows = cpi_rows("CUUR0000SA0", {2014: 200.0, 2025: 250.0})
    economic_store.write_table(
        "cpi", pl.DataFrame(rows, schema=CPI_SCHEMA, orient="row")
    )


def write_good_tables(data: Path) -> None:
    ParquetCleanStore(data / "clean").write(
        frame("roasted"), frame("green"), frame("log"), ""
    )
    write_economic(data)
    ParquetEnrichedStore(data / "enriched").write(
        enriched("roasted"), enriched("green"), ""
    )


def check(
    definition: dg.AssetChecksDefinition, settings: CoffeeReviewSettings
) -> dg.AssetCheckResult:
    result = definition(settings=settings)
    assert isinstance(result, dg.AssetCheckResult)
    return result


@pytest.fixture
def settings(tmp_path: Path) -> CoffeeReviewSettings:
    return CoffeeReviewSettings(data_dir=str(tmp_path))


def test_checks_pass_on_good_tables(
    tmp_path: Path, settings: CoffeeReviewSettings
) -> None:
    write_good_tables(tmp_path)

    assert all(check(c, settings).passed for c in CHECKS)


def test_clean_check_fails_on_a_broken_table(
    tmp_path: Path, settings: CoffeeReviewSettings
) -> None:
    write_good_tables(tmp_path)
    broken = frame("roasted").with_columns(pl.lit(200, pl.Int16).alias("rating"))
    ParquetCleanStore(tmp_path / "clean").write(
        broken, frame("green"), frame("log"), ""
    )

    result = check(checks.clean_tables_meet_contract, settings)

    assert result.passed is False
    assert "rating" in str(result.metadata["problems"])


def test_check_fails_when_the_table_is_missing(settings: CoffeeReviewSettings) -> None:
    result = check(checks.enriched_tables_meet_contract, settings)

    assert result.passed is False


def test_end_to_end_clean_and_enrich(
    tmp_path: Path, settings: CoffeeReviewSettings
) -> None:
    ParquetParsedStore(tmp_path / "parsed").write(
        [
            roasted("a", price="$20.00/12 ounces", review_date="June 2014"),
            green("g", price="$9.00/1 pound", review_date="June 2014"),
        ],
        [],
        "",
    )
    write_economic(tmp_path)

    result = dg.materialize(
        [*ASSETS, *CHECKS],
        selection=["clean_reviews", "enriched_reviews"],
        resources={"settings": settings},
    )

    assert result.success
    evaluations = result.get_asset_check_evaluations()
    assert {e.check_name for e in evaluations} >= {
        "clean_tables_meet_contract",
        "enriched_tables_meet_contract",
    }
    assert all(e.passed for e in evaluations if e.check_name.endswith("meet_contract"))


def test_failed_blocking_check_stops_enrich(
    tmp_path: Path, settings: CoffeeReviewSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_economic(tmp_path)

    def writes_a_broken_table(s: Settings) -> CleanRunResult:
        broken = frame("roasted").with_columns(pl.lit(200, pl.Int16).alias("rating"))
        ParquetCleanStore(s.data_dir / "clean").write(
            broken, frame("green"), frame("log"), ""
        )
        return clean_result(tmp_path)

    monkeypatch.setattr(clean_stage, "clean", writes_a_broken_table)

    result = dg.materialize(
        [*ASSETS, *CHECKS],
        selection=["clean_reviews", "enriched_reviews"],
        resources={"settings": settings},
        raise_on_error=False,
    )

    materialized = {
        e.asset_key.to_user_string()
        for e in result.get_asset_materialization_events()
        if e.asset_key is not None
    }
    started = {
        e.step_key for e in result.all_events if e.event_type_value == "STEP_START"
    }
    assert "clean_reviews" in materialized
    assert "enriched_reviews" not in started  # skipped, not started and failed


def test_job_selects_all_six() -> None:
    job = defs().resolve_job_def("refresh_everything")

    keys = {key.to_user_string() for key in job.asset_layer.selected_asset_keys}

    assert keys == SIX
