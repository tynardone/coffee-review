"""The keyword layer: one row per review, field and keyword, and the report.

Everything outside ``storage/`` talks to the ``KeywordsStore`` Protocol;
``ParquetKeywordsStore`` is the only code that knows the files and their
paths, and ``open_keywords_store`` is the one place that picks it (ADR 0006).
The pipeline validates the table against ``models/keywords.py`` before writing.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, override

import polars as pl

from coffee_review.storage.atomic import write_atomically, write_parquet
from coffee_review.storage.layers import layer_dir

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings


class KeywordsLayerMissingError(Exception):
    """There's no keyword table to read: keywords hasn't been run here yet."""


class KeywordsStore(Protocol):
    """Where the keywords stage writes its table and report."""

    def write(self, keywords: pl.DataFrame, report_markdown: str) -> None:
        """Replace the keyword table and the report."""
        ...

    def read_table(self) -> pl.DataFrame:
        """The keyword table.

        Raises:
            KeywordsLayerMissingError: If keywords hasn't been run yet.
        """
        ...

    def report_location(self) -> str:
        """Where the report is, for the user."""
        ...

    def close(self) -> None:
        """Release anything the store holds."""
        ...


def open_keywords_store(settings: Settings) -> KeywordsStore:
    """The keyword store the pipeline uses."""
    return ParquetKeywordsStore(layer_dir(settings.data_dir, "keywords"))


class ParquetKeywordsStore(KeywordsStore):
    """``<root>/review_keywords.parquet`` and ``<root>/report.md``."""

    def __init__(self, root: Path) -> None:
        self._root = root

    @override
    def write(self, keywords: pl.DataFrame, report_markdown: str) -> None:
        write_parquet(keywords, self._root / "review_keywords.parquet")
        write_atomically(
            self._root / "report.md",
            lambda tmp: tmp.write_text(report_markdown, encoding="utf-8"),
        )

    @override
    def read_table(self) -> pl.DataFrame:
        path = self._root / "review_keywords.parquet"
        if not path.exists():
            msg = f"no keyword data at {path}: run keywords first"
            raise KeywordsLayerMissingError(msg)
        return pl.read_parquet(path)

    @override
    def report_location(self) -> str:
        return str(self._root / "report.md")

    @override
    def close(self) -> None:
        pass
