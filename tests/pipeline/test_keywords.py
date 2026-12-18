"""Tests for the keywords stage: clean roasted reviews in, keywords and report out."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import spacy

from coffee_review.models.keywords import (
    KeywordsContractError,
    keyword_frame,
    validate_keywords,
)
from coffee_review.pipeline import keywords as keywords_module
from coffee_review.pipeline.keywords import run_keywords
from coffee_review.storage.silver.clean_store import CleanLayerMissingError
from tests.fakes import InMemoryCleanStore, InMemoryKeywordsStore
from tests.models.test_clean_contract import ROWS, frame

if TYPE_CHECKING:
    from spacy.language import Language

TEXTS = {
    "a": ("Chocolate and juicy plum.", "A natural Geisha.", "Chocolate."),
    "b": ("Chocolate, plum; no bitterness.", "Produced by Maria Gonzalez.", None),
    "c": ("The coffee.", None, None),  # every keyword dropped
}


class RecordingProgress:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []

    def start(self, total: int) -> None:
        self.calls.append(("start", total))

    def advance(self, outcome: str) -> None:
        self.calls.append(("advance", outcome))

    def finish(self) -> None:
        self.calls.append(("finish", None))


@pytest.fixture(scope="module")
def nlp() -> Language:
    return spacy.load("en_core_web_sm")


def clean_store() -> InMemoryCleanStore:
    rows = [
        ROWS["roasted"]
        | {"slug": slug, "blind_assessment": ba, "notes": notes, "bottom_line": bl}
        for slug, (ba, notes, bl) in TEXTS.items()
    ]
    store = InMemoryCleanStore()
    store.tables = {"roasted": frame("roasted", *rows)}
    return store


def run(
    nlp: Language,
    *,
    min_reviews: int = 1,
    progress: RecordingProgress | None = None,
    clean: InMemoryCleanStore | None = None,
) -> InMemoryKeywordsStore:
    keywords = InMemoryKeywordsStore()
    run_keywords(
        clean=clean or clean_store(),
        keywords=keywords,
        nlp=nlp,
        min_reviews=min_reviews,
        batch_size=8,
        stopwords=frozenset({"coffee"}),
        allowed_names=frozenset({"geisha"}),
        filler_heads=frozenset(),
        progress=progress or RecordingProgress(),
    )
    return keywords


def test_writes_a_valid_table(nlp: Language) -> None:
    table = run(nlp).read_table()

    validate_keywords(table)
    assert table.columns == ["slug", "field", "keyword", "kind"]
    # "A natural Geisha." is one phrase now, not two words.
    assert {"chocolate", "plum", "natural geisha"} <= set(table["keyword"])
    assert "geisha" not in set(table["keyword"])
    assert "maria gonzalez" not in set(table["keyword"])
    assert "bitterness" not in set(table["keyword"])
    assert "c" not in set(table["slug"])


def test_report_sections(nlp: Language) -> None:
    report = run(nlp).report_markdown

    for heading in (
        "# Keywords report",
        "## Top keywords: tasting note",
        "## Top keywords: notes",
        "## Top keywords: bottom line",
        "## Reviews with no keywords",
        "## Dropped keywords",
        "## People's names dropped",
        "## Tagged as a person, counted as a word",
    ):
        assert heading in report
    assert "maria gonzalez" in report
    assert "Reviews with no keywords: 1 of 3" in report


def test_rare_keywords_dropped_and_listed(nlp: Language) -> None:
    store = run(nlp, min_reviews=2)
    kept = set(store.read_table()["keyword"])

    assert "chocolate" in kept and "plum" in kept
    assert "geisha" not in kept
    assert "| geisha | rare |" in store.report_markdown


def test_progress_counts_texts(nlp: Language) -> None:
    progress = RecordingProgress()
    run(nlp, progress=progress)

    assert progress.calls[0] == ("start", 9)
    assert progress.calls.count(("advance", "text")) == 9
    assert progress.calls[-1] == ("finish", None)


def test_missing_clean_layer(nlp: Language) -> None:
    with pytest.raises(CleanLayerMissingError):
        run(nlp, clean=InMemoryCleanStore())


def test_summary_line(nlp: Language) -> None:
    keywords = InMemoryKeywordsStore()
    result = run_keywords(
        clean=clean_store(),
        keywords=keywords,
        nlp=nlp,
        min_reviews=1,
        batch_size=8,
        stopwords=frozenset({"coffee"}),
        allowed_names=frozenset(),
        filler_heads=frozenset(),
        progress=RecordingProgress(),
    )
    rows = keywords.read_table().height
    words = keywords.read_table()["keyword"].n_unique()

    assert result.report.summary() == (
        f"keywords: {words:,} keywords · 2 of 3 reviews have one · {rows:,} rows"
    )


def test_a_contract_break_writes_nothing(
    nlp: Language, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        keywords_module,
        "keyword_frame",
        lambda found: keyword_frame(found).drop("kind"),
    )

    with pytest.raises(KeywordsContractError):
        run(nlp)
