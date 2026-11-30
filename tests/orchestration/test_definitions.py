"""Tests for the Dagster project: its definitions and the settings resource."""

from __future__ import annotations

from typing import TYPE_CHECKING

import dagster as dg

from coffee_review.orchestration.definitions import defs
from coffee_review.orchestration.resources import CoffeeReviewSettings

if TYPE_CHECKING:
    from pathlib import Path

    import pytest


def test_definitions_load() -> None:
    assert isinstance(defs(), dg.Definitions)


def test_settings_resource_reads_env_fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    resource = CoffeeReviewSettings()
    monkeypatch.setenv("COFFEE_REVIEW_LOG_LEVEL", "DEBUG")
    assert resource.get().log_level == "DEBUG"

    monkeypatch.setenv("COFFEE_REVIEW_LOG_LEVEL", "INFO")
    assert resource.get().log_level == "INFO"


def test_settings_resource_overrides_data_dir(tmp_path: Path) -> None:
    assert CoffeeReviewSettings(data_dir=str(tmp_path)).get().data_dir == tmp_path
