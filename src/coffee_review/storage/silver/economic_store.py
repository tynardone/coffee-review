"""The economic tables: exchange rates and CPI, the silver tier.

``fx.parquet`` and ``cpi.parquet`` are always rebuilt from the saved responses
(``storage/bronze/economic_responses.py``), never edited.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import polars as pl

from coffee_review.storage.atomic import write_parquet
from coffee_review.storage.layers import layer_dir

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings
    from coffee_review.models.economic import EconomicTable


class EconomicLayerMissingError(Exception):
    """There's no economic table to read: fx or cpi hasn't been run here yet."""


def open_economic_tables(settings: Settings) -> EconomicTableStore:
    """The economic tables the pipeline uses."""
    return EconomicTableStore(layer_dir(settings.data_dir, "economic"))


class EconomicTableStore:
    """The exchange-rate and CPI tables, under ``folder``."""

    def __init__(self, folder: Path) -> None:
        self._tables = folder

    def write_table(self, table: EconomicTable, frame: pl.DataFrame) -> None:
        """Replace a table, atomically.

        Args:
            table: Which table.
            frame: Its new contents.
        """
        write_parquet(frame, self._table_path(table))

    def read_table(self, table: EconomicTable) -> pl.DataFrame:
        """The table as last written.

        Raises:
            EconomicLayerMissingError: If it hasn't been written yet.
        """
        path = self._table_path(table)
        if not path.exists():
            msg = f"no economic data at {path}: run fx or cpi first"
            raise EconomicLayerMissingError(msg)
        return pl.read_parquet(path)

    def location(self, table: EconomicTable) -> str:
        """Where ``table`` lives, for messages."""
        return str(self._table_path(table))

    def _table_path(self, table: EconomicTable) -> Path:
        return self._tables / f"{table}.parquet"
