"""Tests for the review assets, with the stages replaced by spies."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

import dagster as dg
import polars as pl
import pytest

from coffee_review.models.clean import (
    GREEN_SCHEMA,
    LOG_SCHEMA,
    ROASTED_SCHEMA,
    CleanContractError,
)
from coffee_review.orchestration.definitions import defs
from coffee_review.orchestration.defs import reviews
from coffee_review.orchestration.defs.reviews import ScrapeConfig
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.pipeline import clean as clean_stage
from coffee_review.pipeline import scrape as scrape_stage
from coffee_review.pipeline.clean import CleanRunResult
from coffee_review.pipeline.clean_report import ReviewItem, build_clean_report
from tests.test_cli import canned_summary

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings
    from coffee_review.models.scrape import ScrapeSummary


@pytest.fixture
def settings(tmp_path: Path) -> CoffeeReviewSettings:
    return CoffeeReviewSettings(data_dir=str(tmp_path))


def clean_result(tmp_path: Path, *items: ReviewItem) -> CleanRunResult:
    empty = pl.DataFrame(schema=LOG_SCHEMA)
    report = build_clean_report(
        pl.DataFrame(schema=ROASTED_SCHEMA),
        pl.DataFrame(schema=GREEN_SCHEMA),
        empty,
        empty,
    )
    location = tmp_path / "report.md"
    location.write_text("# Clean report\n", encoding="utf-8")
    return CleanRunResult(
        report=dataclasses.replace(report, to_review=list(items)),
        elapsed_seconds=1.0,
        report_location=str(location),
    )


def materialized(settings: CoffeeReviewSettings) -> dg.MaterializeResult:
    result = reviews.clean_reviews(settings)
    assert isinstance(result, dg.MaterializeResult)
    return result


def item(*, new: bool) -> ReviewItem:
    return ReviewItem("coffee_origin", "unplaced", "Atlantis", 2, None, new=new)


# --- raw_reviews ---------------------------------------------------------------------


def test_scrape_config_reaches_scrape(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings
) -> None:
    calls: list[dict[str, Any]] = []

    def spy(s: Settings, **kwargs: Any) -> ScrapeSummary:
        calls.append(kwargs)
        return canned_summary("finished")

    monkeypatch.setattr(scrape_stage, "scrape", spy)

    reviews.raw_reviews(
        dg.build_asset_context(), ScrapeConfig(full=True, limit=5), settings
    )

    assert calls[0]["full"] is True
    assert calls[0]["limit"] == 5


def test_stopped_scrape_fails_with_the_reason(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings
) -> None:
    monkeypatch.setattr(
        scrape_stage, "scrape", lambda s, **kw: canned_summary("stopped")
    )

    with pytest.raises(dg.Failure, match="stopped: because"):
        reviews.raw_reviews(dg.build_asset_context(), ScrapeConfig(), settings)


# --- clean_reviews -------------------------------------------------------------------


def test_stage_error_message_kept(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings
) -> None:
    def broken(s: Settings) -> CleanRunResult:
        raise CleanContractError(
            "clean roasted table broke its contract:\n  rating: ..."
        )

    monkeypatch.setattr(clean_stage, "clean", broken)

    with pytest.raises(CleanContractError, match="rating"):
        reviews.clean_reviews(settings)


def test_new_values_warn(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        clean_stage, "clean", lambda s: clean_result(tmp_path, item(new=True))
    )

    [check] = materialized(settings).check_results or []

    assert check.check_name == "no_new_values_to_review"
    assert check.passed is False
    assert check.severity == dg.AssetCheckSeverity.WARN


def test_seen_values_do_not_warn(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        clean_stage, "clean", lambda s: clean_result(tmp_path, item(new=False))
    )

    [check] = materialized(settings).check_results or []

    assert check.passed is True


def test_clean_reports_its_numbers(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        clean_stage, "clean", lambda s: clean_result(tmp_path, item(new=False))
    )

    metadata = materialized(settings).metadata or {}

    assert metadata["to_review"] == 1
    assert metadata["new_to_review"] == 0
    assert metadata["report"] == dg.MetadataValue.md("# Clean report\n")


# --- the graph -----------------------------------------------------------------------


def test_asset_graph() -> None:
    graph = defs().resolve_asset_graph()

    parents = {
        key.to_user_string(): {p.to_user_string() for p in graph.get(key).parent_keys}
        for key in graph.get_all_asset_keys()
    }

    assert parents == {
        "raw_reviews": set(),
        "parsed_reviews": {"raw_reviews"},
        "clean_reviews": {"parsed_reviews"},
        "fx_rates": set(),
        "cpi": set(),
        "enriched_reviews": {"clean_reviews", "fx_rates", "cpi"},
    }
