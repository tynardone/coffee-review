"""The fx and cpi stages' two stores, in one temp folder."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from coffee_review.storage.bronze.economic_responses import EconomicResponseStore
from coffee_review.storage.silver.economic_store import EconomicTableStore

if TYPE_CHECKING:
    from pathlib import Path


@dataclass(frozen=True)
class Stores:
    """Saved responses (bronze) and the table built from them (silver)."""

    responses: EconomicResponseStore
    tables: EconomicTableStore


def temp_stores(folder: Path) -> Stores:
    """Both stores under ``folder``, laid out as the real data folder is."""
    return Stores(
        EconomicResponseStore(folder / "raw"), EconomicTableStore(folder / "economic")
    )
