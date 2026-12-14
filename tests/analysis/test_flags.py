"""Tests for the variety and process flags built from titles and notes keywords."""

from __future__ import annotations

import polars as pl

from coffee_review.analysis.flags import FLAGS, load_price_flags, price_flags


def _flags(title: str, keywords: list[str]) -> dict[str, bool]:
    frame = pl.DataFrame(
        {"title": [title], "notes_keywords": [keywords]},
        schema={"title": pl.String, "notes_keywords": pl.List(pl.String)},
    )
    row: dict[str, bool] = price_flags(frame).select(FLAGS).row(0, named=True)
    return row


def test_title_matches_ignore_case_and_hyphens() -> None:
    flags = _flags("Panama GESHA Red-Honey", [])
    assert flags["geisha"] is True
    assert flags["honey_process"] is True


def test_lemmatised_notes_phrases_match() -> None:
    flags = _flags("A Coffee", ["black honey method", "sl28 and sl34 variety"])
    assert flags["honey_process"] is True
    assert flags["other_rare_variety"] is True


def test_whole_words_only() -> None:
    assert _flags("A Coffee", ["washington"])["washed"] is False


def test_pulp_natural_is_honey_not_natural() -> None:
    flags = _flags("A Coffee", ["pulp natural method"])
    assert flags["honey_process"] is True
    assert flags["natural"] is False


def test_flavour_honey_is_not_a_process() -> None:
    assert _flags("A Coffee", ["honey"])["honey_process"] is False


def test_no_match_across_keyword_boundaries() -> None:
    assert _flags("A Coffee", ["honey", "method"])["honey_process"] is False


def test_one_review_can_carry_several_flags() -> None:
    flags = _flags("A Coffee", ["anaerobic wash method"])
    assert flags["anaerobic"] is True
    assert flags["washed"] is True


def test_no_keywords_still_uses_title() -> None:
    assert _flags("Ethiopia Natural", [])["natural"] is True


def test_load_price_flags_covers_every_flag() -> None:
    terms = load_price_flags()
    assert {t.flag for t in terms} == set(FLAGS)
    assert any(t.term == "natural" and t.exclude == ("pulp natural",) for t in terms)


def test_hyphen_inside_a_term_still_matches() -> None:
    assert _flags("Laura's Reserve SL-28", [])["other_rare_variety"] is True
    assert _flags("Gesha Co-Fermented", [])["experimental"] is True
