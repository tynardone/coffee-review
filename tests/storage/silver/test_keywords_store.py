"""Tests for the keyword layer's Parquet store."""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl
import pytest

from coffee_review.models.keywords import keyword_frame
from coffee_review.storage.silver.keywords_store import (
    KeywordsLayerMissingError,
    ParquetKeywordsStore,
)

if TYPE_CHECKING:
    from pathlib import Path


def test_round_trip(tmp_path: Path) -> None:
    store = ParquetKeywordsStore(tmp_path / "keywords")
    frame = keyword_frame(
        pl.DataFrame(
            {"slug": ["a"], "field": ["notes"], "keyword": ["plum"], "kind": ["noun"]}
        )
    )

    store.write(frame, "# report\n")

    assert store.read_table().equals(frame)
    assert (tmp_path / "keywords" / "review_keywords.parquet").exists()
    assert store.report_location() == str(tmp_path / "keywords" / "report.md")
    assert (tmp_path / "keywords" / "report.md").read_text() == "# report\n"


def test_missing_layer(tmp_path: Path) -> None:
    with pytest.raises(KeywordsLayerMissingError, match="run keywords first"):
        ParquetKeywordsStore(tmp_path / "keywords").read_table()
