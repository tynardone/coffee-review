"""Tests for the fx_rates and cpi assets, with the stages replaced by spies."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING, Literal

import dagster as dg
import pytest

from coffee_review.orchestration.defs import economic
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.pipeline import economic as stages
from coffee_review.pipeline.economic import EconomicRunResult

if TYPE_CHECKING:
    from pathlib import Path


def result(
    kind: Literal["fx", "cpi"], outcome: Literal["finished", "stopped"] = "finished"
) -> EconomicRunResult:
    return EconomicRunResult(
        kind=kind,
        outcome=outcome,
        reason="HTTP 429" if outcome == "stopped" else None,
        fetched=3,
        already=200,
        failed=0,
        gaps=("2025-10",),
        rows=120,
        first=date(2010, 1, 1),
        last=date(2026, 11, 1),
        location=f"data/economic/{kind}.parquet",
    )


@pytest.fixture
def settings(tmp_path: Path) -> CoffeeReviewSettings:
    return CoffeeReviewSettings(data_dir=str(tmp_path))


def test_fx_finished_reports_metadata(
    monkeypatch: pytest.MonkeyPatch, settings: CoffeeReviewSettings
) -> None:
    canned = result("fx")
    monkeypatch.setattr(stages, "fx", lambda s: canned)

    materialized = economic.fx_rates(settings)

    assert isinstance(materialized, dg.MaterializeResult)
    assert materialized.metadata is not None
    assert materialized.metadata["rows"] == 120
    assert materialized.metadata["summary"] == canned.describe()


@pytest.mark.parametrize(("asset", "stage"), [("fx_rates", "fx"), ("cpi", "cpi")])
def test_stopped_fails_with_the_reason(
    asset: str,
    stage: Literal["fx", "cpi"],
    monkeypatch: pytest.MonkeyPatch,
    settings: CoffeeReviewSettings,
) -> None:
    monkeypatch.setattr(stages, stage, lambda s: result(stage, "stopped"))

    with pytest.raises(dg.Failure, match="stopped: HTTP 429"):
        getattr(economic, asset)(settings)


@pytest.mark.parametrize("asset", ["fx_rates", "cpi"])
def test_economic_assets_have_no_retry_policy(asset: str) -> None:
    definition = getattr(economic, asset)

    assert definition.op.retry_policy is None
