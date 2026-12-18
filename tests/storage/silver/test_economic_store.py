"""Tests for coffee_review.storage.silver.economic_store."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from coffee_review.storage.silver.economic_store import (
    EconomicLayerMissingError,
    EconomicTableStore,
)
from tests.models.test_economic_contract import frame

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.models.economic import EconomicTable


@pytest.mark.parametrize("table", ["fx", "cpi"])
def test_table_write_then_read(tmp_path: Path, table: EconomicTable) -> None:
    store = EconomicTableStore(tmp_path)
    written = frame(table)

    store.write_table(table, written)

    assert store.read_table(table).equals(written)
    assert store.location(table) == str(tmp_path / f"{table}.parquet")


def test_table_read_before_write_raises(tmp_path: Path) -> None:
    with pytest.raises(EconomicLayerMissingError, match="run fx or cpi first"):
        EconomicTableStore(tmp_path).read_table("fx")
