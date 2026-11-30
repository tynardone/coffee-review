"""Tests for the Dagster project: its definitions and the settings resource."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import dagster as dg
import yaml  # type: ignore[import-untyped]  # PyYAML, from dagster; no stubs

from coffee_review.orchestration import resources
from coffee_review.orchestration.definitions import defs
from coffee_review.orchestration.resources import CoffeeReviewSettings

if TYPE_CHECKING:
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


def test_an_edited_env_file_beats_the_copy_dagster_injected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # dg dev copies .env into the environment once, at startup; the clean_env
    # fixture has already moved the test into tmp_path.
    monkeypatch.setenv("COFFEE_REVIEW_LOG_LEVEL", "WARNING")
    (tmp_path / ".env").write_text("COFFEE_REVIEW_LOG_LEVEL=DEBUG\n")

    assert CoffeeReviewSettings().get().log_level == "DEBUG"


def test_a_value_only_in_the_environment_still_applies(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("COFFEE_REVIEW_LOG_LEVEL", "WARNING")
    (tmp_path / ".env").write_text("COFFEE_REVIEW_DATA_DIR=elsewhere\n")

    assert CoffeeReviewSettings().get().log_level == "WARNING"


def test_dagster_yaml_template_turns_telemetry_off() -> None:
    template = Path(resources.__file__).parent / "dagster.yaml"

    assert yaml.safe_load(template.read_text())["telemetry"] == {"enabled": False}
