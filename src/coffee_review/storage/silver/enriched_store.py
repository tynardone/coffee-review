"""The enriched data layer: the clean tables with comparable prices, and the report.

Everything outside ``storage/`` talks to the ``EnrichedStore`` Protocol.
``ParquetEnrichedStore`` is the only code that knows the files and their paths;
``open_enriched_store`` is the one place that picks it (ADR 0006's rule, as for
the other stores).

The store doesn't check the tables: the pipeline validates them against the
contract (``models/enriched.py``) before it ever calls ``write``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

import polars as pl

from coffee_review.storage.atomic import write_atomically, write_parquet
from coffee_review.storage.layers import layer_dir

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings
    from coffee_review.models.enriched import EnrichedTable


class EnrichedLayerMissingError(Exception):
    """There's no enriched table to read: enrich hasn't been run here yet."""


class EnrichedStore(Protocol):
    """The enriched roasted and green tables, and the report."""

    def write(
        self, roasted: pl.DataFrame, green: pl.DataFrame, report_markdown: str
    ) -> None:
        """Replace everything from the previous run."""
        ...

    def read_table(self, table: EnrichedTable) -> pl.DataFrame:
        """One table as last written.

        Raises ``EnrichedLayerMissingError`` when nothing has been enriched yet.
        """
        ...

    def report_location(self) -> str:
        """Where the report is, for the terminal."""
        ...

    def close(self) -> None:
        """Release anything the store holds open."""
        ...


def open_enriched_store(settings: Settings) -> EnrichedStore:
    """The enriched store the pipeline uses."""
    return ParquetEnrichedStore(layer_dir(settings.data_dir, "enriched"))


class ParquetEnrichedStore(EnrichedStore):
    """The enriched store as Parquet files and a Markdown report.

    ``<root>/{roasted,green}/reviews.parquet`` and ``<root>/report.md``.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    @override
    def write(
        self, roasted: pl.DataFrame, green: pl.DataFrame, report_markdown: str
    ) -> None:
        write_parquet(roasted, self._path("roasted"))
        write_parquet(green, self._path("green"))
        write_atomically(
            self._root / "report.md",
            lambda tmp: tmp.write_text(report_markdown, encoding="utf-8"),
        )

    @override
    def read_table(self, table: EnrichedTable) -> pl.DataFrame:
        path = self._path(table)
        if not path.exists():
            msg = f"no enriched data at {path}: run enrich first"
            raise EnrichedLayerMissingError(msg)
        return pl.read_parquet(path)

    @override
    def report_location(self) -> str:
        return str(self._root / "report.md")

    @override
    def close(self) -> None:
        pass

    def _path(self, table: EnrichedTable) -> Path:
        return self._root / table / "reviews.parquet"
