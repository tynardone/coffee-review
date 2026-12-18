"""The keywords stage: the clean roasted reviews' text in, keywords out.

Reads the three text fields of every roasted review from the clean layer,
finds keywords with spaCy (``transforms/keywords.py``), drops the rare ones,
and writes one row per review, field and keyword, with a report. The text
never leaves this stage.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl
import spacy

from coffee_review.models.keywords import (
    KEYWORD_FIELDS,
    keyword_frame,
    validate_keywords,
)
from coffee_review.pipeline.reports.keywords import (
    KeywordsReport,
    build_keywords_report,
    render_keywords_report,
)
from coffee_review.storage.silver.clean_store import open_clean_store
from coffee_review.storage.silver.keywords_store import open_keywords_store
from coffee_review.transforms.keywords import (
    extract_keywords,
    keep_common,
    resolve_phrases,
    settle_names,
    words_tagged_as_people,
)
from coffee_review.transforms.lookup_tables import (
    load_allowed_names,
    load_keyword_filler_heads,
    load_keyword_stopwords,
)

if TYPE_CHECKING:
    from collections.abc import Callable

    from spacy.language import Language

    from coffee_review.config import Settings
    from coffee_review.pipeline.progress import RunProgress
    from coffee_review.storage.silver.clean_store import CleanStore
    from coffee_review.storage.silver.keywords_store import KeywordsStore

logger = logging.getLogger(__name__)

SPACY_MODEL = "en_core_web_sm"


@dataclass(frozen=True)
class KeywordsRunResult:
    """What a keywords run produced.

    Attributes:
        report: The keywords report's contents.
        elapsed_seconds: How long the run took.
        report_location: Where the Markdown report was written.
    """

    report: KeywordsReport
    elapsed_seconds: float
    report_location: str


def keywords(settings: Settings, *, progress: RunProgress) -> KeywordsRunResult:
    """Find the keywords with the real stores and the pinned spaCy model."""
    clean = open_clean_store(settings)
    try:
        store = open_keywords_store(settings)
        try:
            return run_keywords(
                clean=clean,
                keywords=store,
                nlp=spacy.load(SPACY_MODEL),
                min_reviews=settings.keywords.min_reviews,
                batch_size=settings.keywords.batch_size,
                stopwords=load_keyword_stopwords(),
                allowed_names=load_allowed_names(),
                filler_heads=load_keyword_filler_heads(),
                progress=progress,
            )
        finally:
            store.close()
    finally:
        clean.close()


def run_keywords(
    *,
    clean: CleanStore,
    keywords: KeywordsStore,
    nlp: Language,
    min_reviews: int,
    batch_size: int,
    stopwords: frozenset[str],
    allowed_names: frozenset[str],
    filler_heads: frozenset[str],
    progress: RunProgress,
    clock: Callable[[], float] = time.monotonic,
) -> KeywordsRunResult:
    """Find, filter, check and write the keywords of every roasted review.

    Args:
        clean: Where to read the clean roasted table.
        keywords: Where to write the keyword table and report.
        nlp: A loaded spaCy pipeline.
        min_reviews: Keep keywords found in at least this many reviews.
        batch_size: Texts per spaCy batch.
        stopwords: Keywords never counted.
        allowed_names: Keywords tagged as people that are counted anyway.
        filler_heads: Nouns dropped from the end of a phrase.
        progress: Told about each text parsed.
        clock: Seconds counter for timing the run (tests pass a fake).

    Returns:
        The report, how long the run took, and where the report went.

    Raises:
        CleanLayerMissingError: If there's no clean data yet.
        KeywordsContractError: If the table breaks its contract.
    """
    started = clock()
    roasted = clean.read_table("roasted")
    texts = roasted.unpivot(
        index="slug", on=list(KEYWORD_FIELDS), variable_name="field", value_name="text"
    )
    progress.start(texts.height)
    try:
        found = extract_keywords(
            texts,
            nlp,
            stopwords=stopwords,
            allowed_names=allowed_names,
            filler_heads=filler_heads,
            batch_size=batch_size,
            on_text=lambda: progress.advance("text"),
        )
    finally:
        progress.finish()
    named_words = words_tagged_as_people(found)
    found = keep_common(resolve_phrases(settle_names(found), min_reviews), min_reviews)
    table = validate_keywords(
        keyword_frame(found.filter(pl.col("drop_reason").is_null())).sort(
            "slug", "field", "keyword"
        )
    )
    report = build_keywords_report(
        found,
        reviews=roasted.height,
        min_reviews=min_reviews,
        named_words=named_words,
    )
    keywords.write(table, render_keywords_report(report))
    elapsed = clock() - started
    logger.info("%s · in %.0fs", report.summary(), elapsed)
    return KeywordsRunResult(
        report=report,
        elapsed_seconds=elapsed,
        report_location=keywords.report_location(),
    )
