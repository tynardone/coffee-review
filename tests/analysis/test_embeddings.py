"""Tasting-note embeddings, cached by slug and model."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np
import polars as pl
import pytest

from coffee_review.analysis.embeddings import embed_notes, load_tasting_notes
from tests.fakes import InMemoryCleanStore

if TYPE_CHECKING:
    from pathlib import Path

VECS = {
    "cherry": [3.0, 4.0, 0.0],
    "plum": [0.0, 0.0, 2.0],
    "fig": [1.0, 1.0, 1.0],
}


class FakeEmbedder:
    """A fixed vector per text, remembering what it was asked to embed."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, texts: list[str]) -> np.ndarray:
        self.calls.append(list(texts))
        return np.array([VECS[t] for t in texts], dtype=np.float32)

    @property
    def texts(self) -> list[str]:
        return [t for call in self.calls for t in call]


def unit(vector: list[float]) -> np.ndarray:
    array = np.array(vector)
    out: np.ndarray = array / np.linalg.norm(array)
    return out


def _notes(*rows: tuple[str, str]) -> pl.DataFrame:
    return pl.DataFrame(
        rows, schema={"slug": pl.String, "text": pl.String}, orient="row"
    )


NOTES = _notes(("b", "plum"), ("a", "cherry"), ("c", "fig"))


def test_rows_follow_the_requested_slugs(tmp_path: Path) -> None:
    out = embed_notes(
        NOTES, ["a", "b"], embed=FakeEmbedder(), model="m", cache=tmp_path / "c.parquet"
    )

    assert out.shape == (2, 3)
    assert np.allclose(out[0], unit(VECS["cherry"]))
    assert np.allclose(out[1], unit(VECS["plum"]))


def test_rows_are_unit_length(tmp_path: Path) -> None:
    out = embed_notes(
        NOTES,
        ["a", "b", "c"],
        embed=FakeEmbedder(),
        model="m",
        cache=tmp_path / "c.parquet",
    )

    assert np.allclose(np.linalg.norm(out, axis=1), 1.0)


def test_cache_reused_for_the_same_model(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["a", "b"], embed=FakeEmbedder(), model="m", cache=cache)
    again = FakeEmbedder()
    out = embed_notes(NOTES, ["a", "b"], embed=again, model="m", cache=cache)

    assert again.texts == []
    assert np.allclose(out[0], unit(VECS["cherry"]))


def test_cache_tops_up_missing_slugs_only(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["a"], embed=FakeEmbedder(), model="m", cache=cache)
    again = FakeEmbedder()
    embed_notes(NOTES, ["a", "b"], embed=again, model="m", cache=cache)

    assert again.texts == ["plum"]
    assert sorted(pl.read_parquet(cache)["slug"].to_list()) == ["a", "b"]


def test_other_model_is_recomputed(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["a", "b"], embed=FakeEmbedder(), model="m", cache=cache)
    other = FakeEmbedder()
    embed_notes(NOTES, ["a", "b"], embed=other, model="n", cache=cache)

    assert sorted(other.texts) == ["cherry", "plum"]


def test_cache_order_does_not_matter(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["b", "a"], embed=FakeEmbedder(), model="m", cache=cache)
    out = embed_notes(NOTES, ["a", "b"], embed=FakeEmbedder(), model="m", cache=cache)

    assert np.allclose(out[0], unit(VECS["cherry"]))
    assert np.allclose(out[1], unit(VECS["plum"]))


def test_cache_holds_no_text(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["a"], embed=FakeEmbedder(), model="m", cache=cache)

    assert pl.read_parquet(cache).columns == ["slug", "model", "text_hash", "vector"]


def test_embeds_in_batches(tmp_path: Path) -> None:
    embedder = FakeEmbedder()
    embed_notes(
        NOTES,
        ["a", "b", "c"],
        embed=embedder,
        model="m",
        cache=tmp_path / "c.parquet",
        batch_size=2,
    )

    assert [len(call) for call in embedder.calls] == [2, 1]


def test_missing_notes_raise(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="1 slug"):
        embed_notes(
            NOTES,
            ["a", "z"],
            embed=FakeEmbedder(),
            model="m",
            cache=tmp_path / "c.parquet",
        )


def test_duplicate_slugs_raise(tmp_path: Path) -> None:
    notes = _notes(("a", "cherry"), ("a", "plum"))
    with pytest.raises(ValueError, match="duplicate"):
        embed_notes(
            notes, ["a"], embed=FakeEmbedder(), model="m", cache=tmp_path / "c.parquet"
        )


def test_load_tasting_notes_drops_blank_notes() -> None:
    store = InMemoryCleanStore()
    roasted = pl.DataFrame(
        {"slug": ["a", "b", "c"], "blind_assessment": ["Plum.", None, "  "]}
    )
    store.tables["roasted"] = roasted

    notes = load_tasting_notes(store)

    assert notes.columns == ["slug", "text"]
    assert notes["slug"].to_list() == ["a"]


def test_changed_text_is_recomputed(tmp_path: Path) -> None:
    cache = tmp_path / "c.parquet"
    embed_notes(NOTES, ["a"], embed=FakeEmbedder(), model="m", cache=cache)
    again = FakeEmbedder()
    out = embed_notes(_notes(("a", "fig")), ["a"], embed=again, model="m", cache=cache)

    assert again.texts == ["fig"]
    assert np.allclose(out[0], unit(VECS["fig"]))
    assert pl.read_parquet(cache).height == 1


@pytest.mark.parametrize("text", ["", "   ", None])
def test_blank_notes_count_as_missing(tmp_path: Path, text: str | None) -> None:
    notes = pl.DataFrame(
        {"slug": ["a", "b"], "text": ["cherry", text]},
        schema={"slug": pl.String, "text": pl.String},
    )
    with pytest.raises(ValueError, match="1 slug"):
        embed_notes(
            notes,
            ["a", "b"],
            embed=FakeEmbedder(),
            model="m",
            cache=tmp_path / "c.parquet",
        )
