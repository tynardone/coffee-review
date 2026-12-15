"""Tasting-note embeddings: each note as a vector of what it means.

A sentence-embedding model reads a whole tasting note and returns a vector;
notes that mean similar things get vectors pointing the same way. The
vectors are computed locally and cached in ``data/embeddings/``, keyed by
slug and model, so the analysis notebook re-runs quickly. The cache holds
no text: only ``slug, model, vector``.

The embedder is a parameter, so tests run without the model.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import TYPE_CHECKING

import numpy as np
import polars as pl

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.storage.clean_store import CleanStore

MODEL = "BAAI/bge-small-en-v1.5"
"""A small English sentence model (384 dimensions, about 130 MB)."""

type Embedder = Callable[[list[str]], np.ndarray]
"""Texts in, one row per text out, in the same order."""

_CACHE_SCHEMA = pl.Schema(
    [("slug", pl.String()), ("model", pl.String()), ("vector", pl.List(pl.Float32()))]
)


def load_tasting_notes(clean: CleanStore) -> pl.DataFrame:
    """Each roasted review's tasting note, as ``slug, text``; blank notes left out."""
    return (
        clean.read_table("roasted")
        .select("slug", pl.col("blind_assessment").alias("text"))
        .filter(pl.col("text").str.strip_chars().str.len_chars() > 0)
    )


def embed_notes(
    notes: pl.DataFrame,
    slugs: Sequence[str],
    *,
    embed: Embedder,
    model: str,
    cache: Path,
    batch_size: int = 256,
) -> np.ndarray:
    """Unit-length note vectors, row ``i`` for ``slugs[i]``.

    Vectors already cached for ``model`` are reused; the rest are embedded in
    batches of ``batch_size`` and added to the cache.

    Args:
        notes: ``slug, text``, one row per slug.
        slugs: The reviews wanted, in the order the rows should come in.
        embed: Turns texts into vectors.
        model: The model's name, which the cache is keyed by.
        cache: The Parquet file the vectors are kept in.
        batch_size: Texts per call to ``embed``.

    Raises:
        ValueError: If ``notes`` repeats a slug, or lacks a wanted one.
    """
    if notes["slug"].is_duplicated().any():
        msg = "notes have duplicate slugs"
        raise ValueError(msg)
    texts = dict(zip(notes["slug"].to_list(), notes["text"].to_list(), strict=True))
    missing = [slug for slug in slugs if slug not in texts]
    if missing:
        msg = f"{len(missing)} slug(s) have no tasting note, e.g. {missing[0]}"
        raise ValueError(msg)

    cached = (
        pl.read_parquet(cache) if cache.exists() else pl.DataFrame(schema=_CACHE_SCHEMA)
    )
    known: dict[str, list[float]] = dict(
        cached.filter(pl.col("model") == model).select("slug", "vector").iter_rows()
    )
    todo = [slug for slug in dict.fromkeys(slugs) if slug not in known]
    if todo:
        fresh: list[pl.DataFrame] = []
        for start in range(0, len(todo), batch_size):
            batch = todo[start : start + batch_size]
            vectors = np.asarray(embed([texts[slug] for slug in batch]), np.float32)
            fresh.append(
                pl.DataFrame(
                    {"slug": batch, "model": model, "vector": vectors.tolist()},
                    schema=_CACHE_SCHEMA,
                )
            )
        added = pl.concat(fresh)
        known.update(
            zip(added["slug"].to_list(), added["vector"].to_list(), strict=True)
        )
        cache.parent.mkdir(parents=True, exist_ok=True)
        pl.concat([cached, added]).write_parquet(cache)

    rows = np.array([known[slug] for slug in slugs], dtype=np.float64)
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    unit: np.ndarray = rows / np.where(norms == 0, 1.0, norms)
    return unit


def fastembed_embedder(model: str = MODEL) -> Embedder:
    """An embedder running ``model`` locally with fastembed (ONNX, no torch).

    The first call downloads the model (once) into fastembed's cache.
    """
    from fastembed import TextEmbedding

    engine = TextEmbedding(model_name=model)

    def embed(texts: list[str]) -> np.ndarray:
        return np.stack(list(engine.embed(texts)))

    return embed
