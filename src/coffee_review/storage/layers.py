"""Where each data layer lives: every layer belongs to a tier.

- **bronze**: what the sources said. ``raw`` (pages, the manifest, the
  economic responses) and ``parsed`` (every value still the page's text).
- **silver**: typed tables, each checked against its contract before it's
  written. ``clean``, ``economic``, ``enriched`` and ``keywords``.
- **gold**: tables for readers, built by dbt from silver.

A layer is a folder in its tier's folder (``data/silver/clean/``); gold is the
gold folder itself (``data/gold/``). Every store finds its folder here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from pathlib import Path

type Tier = Literal["bronze", "silver", "gold"]
type Layer = Literal[
    "raw", "parsed", "clean", "economic", "enriched", "keywords", "gold"
]

LAYERS: dict[Layer, Tier] = {
    "raw": "bronze",
    "parsed": "bronze",
    "clean": "silver",
    "economic": "silver",
    "enriched": "silver",
    "keywords": "silver",
    "gold": "gold",
}


def layer_dir(data_dir: Path, layer: Layer) -> Path:
    """The folder ``layer`` lives in, under ``data_dir``."""
    tier = LAYERS[layer]
    return data_dir / tier if layer == tier else data_dir / tier / layer
