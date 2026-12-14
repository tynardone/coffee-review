"""Variety and process flags for the price analysis.

A flag is set when one of its terms appears, as whole words, in a review's
title or in one of its notes-field keywords. The terms live in
``lookups/price_flags.csv`` (``flag, term, exclude``). Matching is
case-insensitive and treats hyphens as spaces. The title and each keyword are
checked on their own, so a term never spans two keywords. A term's
``exclude`` phrases (``;``-separated) are removed from a text before that term
is looked for: "pulp natural" is the honey process, so it must not also count
as "natural".

The tasting note and bottom line are never used: there "honey" and "natural"
describe flavour, not how the coffee was processed.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from importlib.resources import files
from typing import TYPE_CHECKING

import polars as pl

if TYPE_CHECKING:
    from collections.abc import Sequence

FLAGS: tuple[str, ...] = (
    "geisha",
    "other_rare_variety",
    "natural",
    "washed",
    "honey_process",
    "anaerobic",
    "experimental",
)


@dataclass(frozen=True)
class FlagTerm:
    """One term that sets a flag, with the phrases that stop it matching."""

    flag: str
    term: str
    exclude: tuple[str, ...]


def load_price_flags() -> tuple[FlagTerm, ...]:
    """The flag terms from ``price_flags.csv``."""
    text = (
        files("coffee_review.analysis.lookups")
        .joinpath("price_flags.csv")
        .read_text(encoding="utf-8")
    )
    return tuple(
        FlagTerm(
            flag=row["flag"].strip(),
            term=_normalise(row["term"]),
            exclude=tuple(
                _normalise(phrase) for phrase in row["exclude"].split(";") if phrase
            ),
        )
        for row in csv.DictReader(text.splitlines())
    )


def price_flags(
    frame: pl.DataFrame, terms: Sequence[FlagTerm] | None = None
) -> pl.DataFrame:
    """Add one Boolean column per name in ``FLAGS``.

    Args:
        frame: Needs ``title`` (string) and ``notes_keywords`` (list of
            strings); nulls count as empty.
        terms: The flag terms; defaults to ``load_price_flags()``.

    Returns:
        The frame with the flag columns added.
    """
    terms = load_price_flags() if terms is None else terms
    title = _normalised(pl.col("title").fill_null(""))
    keywords = pl.col("notes_keywords").fill_null([])
    columns = []
    for flag in FLAGS:
        matches = [
            _matches(title, term)
            | keywords.list.eval(_matches(_normalised(pl.element()), term)).list.any()
            for term in terms
            if term.flag == flag
        ]
        columns.append(pl.any_horizontal(matches).fill_null(value=False).alias(flag))
    return frame.with_columns(columns)


def _normalise(text: str) -> str:
    return " ".join(text.lower().replace("-", " ").split())


def _normalised(text: pl.Expr) -> pl.Expr:
    return text.str.to_lowercase().str.replace_all("-", " ", literal=True)


def _pattern(phrase: str) -> str:
    words = (re.escape(word) for word in phrase.split())
    return r"\b" + r"\s+".join(words) + r"\b"


def _matches(text: pl.Expr, term: FlagTerm) -> pl.Expr:
    for phrase in term.exclude:
        text = text.str.replace_all(_pattern(phrase), " ")
    return text.str.contains(_pattern(term.term))
