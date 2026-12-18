"""Every data layer lives in its tier's folder: bronze, silver or gold."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from coffee_review.config import Settings
from coffee_review.pipeline.gold import gold_paths
from coffee_review.storage.bronze.economic_responses import open_economic_responses
from coffee_review.storage.bronze.parsed_store import open_parsed_store
from coffee_review.storage.bronze.raw_store import open_raw_store
from coffee_review.storage.layers import LAYERS, Layer, layer_dir
from coffee_review.storage.silver.clean_store import open_clean_store
from coffee_review.storage.silver.economic_store import open_economic_tables
from coffee_review.storage.silver.enriched_store import open_enriched_store
from coffee_review.storage.silver.keywords_store import open_keywords_store


def test_the_layers_and_their_tiers() -> None:
    assert LAYERS == {
        "raw": "bronze",
        "parsed": "bronze",
        "clean": "silver",
        "economic": "silver",
        "enriched": "silver",
        "keywords": "silver",
        "gold": "gold",
    }


@pytest.mark.parametrize("layer", sorted(set(LAYERS) - {"gold"}))
def test_a_layer_is_a_folder_in_its_tier(layer: Layer) -> None:
    assert layer_dir(Path("data"), layer) == Path("data", LAYERS[layer], layer)


def test_gold_is_the_gold_tier_itself() -> None:
    assert layer_dir(Path("data"), "gold") == Path("data", "gold")


def test_every_store_reads_and_writes_in_its_tier(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path)
    bronze, silver = tmp_path / "bronze", tmp_path / "silver"

    open_raw_store(settings).close()
    open_economic_responses(settings).save_fx(date(2020, 1, 1), "{}")

    assert (bronze / "raw" / "manifest.sqlite").exists()
    assert (bronze / "raw" / "fx" / "openexchangerates" / "2020-01-01.json").exists()
    assert (
        open_parsed_store(settings).report_location().startswith(str(bronze / "parsed"))
    )
    for location in (
        open_clean_store(settings).report_location(),
        open_economic_tables(settings).location("fx"),
        open_enriched_store(settings).report_location(),
        open_keywords_store(settings).report_location(),
    ):
        assert location.startswith(str(silver)), location


def test_gold_reads_silver_and_writes_gold(tmp_path: Path) -> None:
    paths = gold_paths(Settings(_env_file=None, data_dir=tmp_path))

    assert paths.enriched_dir == tmp_path / "silver" / "enriched"
    assert paths.keywords_dir == tmp_path / "silver" / "keywords"
    assert paths.gold_path == tmp_path / "gold" / "coffee.duckdb"
