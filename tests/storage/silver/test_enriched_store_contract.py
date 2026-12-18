"""The EnrichedStore contract: every test runs against every implementation,
so the in-memory fake behaves exactly like the Parquet store."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl
import pytest

from coffee_review.storage.silver.enriched_store import (
    EnrichedLayerMissingError,
    ParquetEnrichedStore,
)
from tests.fakes import InMemoryEnrichedStore
from tests.models.test_enriched_contract import enriched

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from coffee_review.storage.silver.enriched_store import EnrichedStore


@pytest.fixture(params=["parquet", "in_memory"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> Iterator[EnrichedStore]:
    enriched_store: EnrichedStore = (
        ParquetEnrichedStore(tmp_path / "enriched")
        if request.param == "parquet"
        else InMemoryEnrichedStore()
    )
    yield enriched_store
    enriched_store.close()


def test_write_then_read_each_table(store: EnrichedStore) -> None:
    roasted, green = enriched("roasted"), enriched("green")

    store.write(roasted, green, "# Enrich report")

    assert store.read_table("roasted").equals(roasted)
    assert store.read_table("roasted").schema == roasted.schema
    assert store.read_table("green").equals(green)


def test_rewrite_replaces_previous_rows(store: EnrichedStore) -> None:
    roasted = enriched("roasted")
    store.write(
        pl.concat([roasted, roasted.with_columns(pl.lit("b").alias("slug"))]),
        enriched("green"),
        "",
    )

    store.write(roasted, enriched("green"), "")

    assert store.read_table("roasted")["slug"].to_list() == ["a"]


def test_read_before_write_raises(store: EnrichedStore) -> None:
    with pytest.raises(EnrichedLayerMissingError):
        store.read_table("roasted")


def test_report_written(tmp_path: Path) -> None:
    store = ParquetEnrichedStore(tmp_path / "enriched")

    store.write(enriched("roasted"), enriched("green"), "# Enrich report\n")

    assert (tmp_path / "enriched" / "report.md").read_text(
        "utf-8"
    ) == "# Enrich report\n"
    assert store.report_location() == str(tmp_path / "enriched" / "report.md")
