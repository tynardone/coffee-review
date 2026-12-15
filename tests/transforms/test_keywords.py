"""Tests for keyword extraction: sentences in, one row per review, field and keyword."""

from __future__ import annotations

import csv
from importlib.resources import files
from typing import TYPE_CHECKING

import polars as pl
import pytest
import spacy

from coffee_review.transforms.keywords import (
    extract_keywords,
    keep_common,
    resolve_phrases,
    settle_names,
    strip_links,
    words_tagged_as_people,
)
from coffee_review.transforms.lookup_tables import (
    load_keyword_filler_heads,
    load_keyword_stopwords,
)

if TYPE_CHECKING:
    from spacy.language import Language


@pytest.fixture(scope="module")
def nlp() -> Language:
    return spacy.load("en_core_web_sm")


def found(
    nlp: Language,
    text: str | None,
    *,
    field: str = "blind_assessment",
    stopwords: frozenset[str] = frozenset(),
    allowed_names: frozenset[str] = frozenset(),
) -> pl.DataFrame:
    texts = pl.DataFrame(
        {"slug": ["s"], "field": [field], "text": [text]},
        schema={"slug": pl.String, "field": pl.String, "text": pl.String},
    )
    return extract_keywords(
        texts,
        nlp,
        stopwords=stopwords,
        allowed_names=allowed_names,
        filler_heads=load_keyword_filler_heads(),
    )


def keywords(frame: pl.DataFrame) -> set[str]:
    return set(frame["keyword"].to_list())


def counted(frame: pl.DataFrame) -> set[str]:
    """Keywords counted in their own right (not a phrase's held-back words)."""
    return keywords(
        frame.filter(pl.col("drop_reason").is_null() & pl.col("part_of").is_null())
    )


def parts(frame: pl.DataFrame) -> dict[str, set[str]]:
    """Each phrase's held-back words."""
    out: dict[str, set[str]] = {}
    for keyword, phrase in (
        frame.filter(pl.col("part_of").is_not_null())
        .select("keyword", "part_of")
        .iter_rows()
    ):
        out.setdefault(phrase, set()).add(keyword)
    return out


def reasons(frame: pl.DataFrame) -> dict[str, str | None]:
    return dict(zip(frame["keyword"], frame["drop_reason"], strict=True))


def kinds(frame: pl.DataFrame) -> dict[str, str]:
    return dict(zip(frame["keyword"], frame["kind"], strict=True))


def test_tasting_list(nlp: Language) -> None:
    frame = found(
        nlp, "Honey, flowers (lavender, lilac), blood oranges, juicy acidity."
    )

    assert {
        ("honey", "noun"),
        ("lavender", "noun"),
        ("blood orange", "phrase"),
        ("juicy acidity", "phrase"),
    } <= set(kinds(frame).items())
    assert not {"orange", "juicy", "acidity"} & counted(frame)


def test_prose_notes(nlp: Language) -> None:
    frame = found(nlp, "This Geisha variety was dried as a natural.", field="notes")

    assert {"geisha variety", "natural"} <= keywords(frame)
    assert parts(frame)["geisha variety"] == {"variety"}
    assert set(frame["field"]) == {"notes"}


def test_lemmas_and_case(nlp: Language) -> None:
    assert {"cherry", "plum"} <= keywords(found(nlp, "Cherries and Plums"))


def test_negation_dropped(nlp: Language) -> None:
    frame = found(nlp, "No bitterness, without any harshness; not sweet.")

    assert reasons(frame)["bitterness"] == "negated"
    assert reasons(frame)["harshness"] == "negated"
    assert reasons(frame)["sweet"] == "negated"


def test_negated_but_also_said_plainly(nlp: Language) -> None:
    frame = found(nlp, "No bitterness. A gentle bitterness.")
    own = frame.filter(pl.col("part_of").is_null())
    held = frame.filter(pl.col("part_of") == "gentle bitterness")

    # The plain mention is the phrase; its held-back word isn't negated, so
    # if the phrase is too rare to keep, bitterness still counts.
    assert reasons(own)["gentle bitterness"] is None
    assert reasons(own)["bitterness"] == "negated"
    assert reasons(held)["bitterness"] is None


def test_stopword_is_exact(nlp: Language) -> None:
    frame = found(nlp, "Coffee cherry and coffee.", stopwords=frozenset({"coffee"}))

    assert reasons(frame)["coffee"] == "stopword"
    assert reasons(frame)["coffee cherry"] is None


def test_person_dropped_place_and_variety_kept(nlp: Language) -> None:
    frame = found(
        nlp, "Produced by Maria Gonzalez in Huila from Geisha.", field="notes"
    )

    assert reasons(frame)["maria gonzalez"] == "person"
    assert {"huila", "geisha"} <= counted(frame)


def test_allowed_name_kept(nlp: Language) -> None:
    text = "Café de Huila; Sidama."  # the model tags "Café de Huila" a person

    assert reasons(found(nlp, text))["café de huila"] == "person"
    allowed = found(nlp, text, allowed_names=frozenset({"café de huila"}))
    assert reasons(allowed)["café de huila"] is None


def test_phrase_with_an_allowed_name_kept(nlp: Language) -> None:
    # The model tags "Geisha" a person; it's an allowed variety, so the
    # phrase around it counts. A real name in the phrase still drops it.
    text = "This Geisha variety was dried as a natural."
    allowed = frozenset({"geisha"})

    assert reasons(found(nlp, text, allowed_names=allowed))["geisha variety"] is None
    other = "Produced by Maria Gonzalez Geisha."
    assert "person" in set(found(nlp, other, allowed_names=allowed)["drop_reason"])


def test_links_stripped() -> None:
    assert strip_links("Visit www.example.com or a@b.co now") == "Visit  or  now"
    assert strip_links("see https://x.org/a?b=1.") == "see ."


def test_null_and_empty_text(nlp: Language) -> None:
    assert found(nlp, None).is_empty()
    assert found(nlp, "").is_empty()


def test_accents_and_punctuation(nlp: Language) -> None:
    frame = found(nlp, "Café de Huila; Sidama—Bensa; Geisha/Gesha.")

    assert all(any(c.isalnum() for c in k) for k in keywords(frame))
    assert not any(k[0] in "/—-;" for k in keywords(frame))
    assert any("é" in k for k in keywords(frame))


def test_numbers_and_single_chars_dropped(nlp: Language) -> None:
    frame = found(nlp, "A 1,200 masl lot, grade 1, a b c.")

    assert not any(k.replace(",", "").isdigit() for k in keywords(frame))
    assert not any(len(k) == 1 for k in keywords(frame))


def test_once_per_field_first_kind_wins(nlp: Language) -> None:
    frame = found(nlp, "Chocolate. Chocolate and more chocolate.")

    assert frame.filter(pl.col("keyword") == "chocolate").height == 1
    assert kinds(frame)["chocolate"] == "noun"


def test_one_row_per_field(nlp: Language) -> None:
    texts = pl.DataFrame(
        {
            "slug": ["s", "s"],
            "field": ["blind_assessment", "notes"],
            "text": ["Chocolate.", "Chocolate."],
        }
    )
    frame = extract_keywords(
        texts,
        nlp,
        stopwords=frozenset(),
        allowed_names=frozenset(),
        filler_heads=frozenset(),
    )

    assert sorted(frame["field"].to_list()) == ["blind_assessment", "notes"]


def test_on_text_called_per_row(nlp: Language) -> None:
    calls: list[None] = []
    texts = pl.DataFrame(
        {"slug": ["a", "b"], "field": ["notes", "notes"], "text": ["Plum.", None]}
    )
    extract_keywords(
        texts,
        nlp,
        stopwords=frozenset(),
        allowed_names=frozenset(),
        filler_heads=frozenset(),
        on_text=lambda: calls.append(None),
    )

    assert len(calls) == 2


def test_keep_common_threshold() -> None:
    found_rows = pl.DataFrame(
        {
            "slug": [f"r{i}" for i in range(20)] + [f"r{i}" for i in range(19)],
            "field": ["notes"] * 39,
            "keyword": ["kept"] * 20 + ["rare"] * 19,
            "kind": ["noun"] * 39,
            "drop_reason": [None] * 39,
        },
        schema_overrides={"drop_reason": pl.String},
    )

    out = reasons(keep_common(found_rows, 20).unique("keyword"))

    assert out == {"kept": None, "rare": "rare"}


def test_keep_common_counts_reviews_not_fields() -> None:
    rows = pl.DataFrame(
        {
            "slug": ["a", "a", "b"],
            "field": ["notes", "blind_assessment", "notes"],
            "keyword": ["x", "x", "x"],
            "kind": ["noun"] * 3,
            "drop_reason": [None] * 3,
        },
        schema_overrides={"drop_reason": pl.String},
    )

    assert keep_common(rows, 3)["drop_reason"].to_list() == ["rare"] * 3
    assert keep_common(rows, 2)["drop_reason"].to_list() == [None] * 3


def test_keep_common_leaves_other_reasons() -> None:
    rows = pl.DataFrame(
        {
            "slug": ["a"],
            "field": ["notes"],
            "keyword": ["x"],
            "kind": ["noun"],
            "drop_reason": ["person"],
        }
    )

    assert keep_common(rows, 5)["drop_reason"].to_list() == ["person"]


def test_lookup_lists_are_lower_case_without_duplicates() -> None:
    assert "coffee" in load_keyword_stopwords()
    lookups = files("coffee_review.transforms.lookups")
    for name in ("keyword_stopwords.csv", "keyword_allowed_names.csv"):
        rows = list(csv.DictReader(lookups.joinpath(name).read_text().splitlines()))
        words = [row["keyword"] for row in rows]
        assert len(words) == len(set(words)), name
        assert all(word == word.lower().strip() and word for word in words), name


def test_settle_names_keeps_words_mostly_counted_elsewhere() -> None:
    rows = pl.DataFrame(
        {
            "slug": ["a", "b", "c", "d", "e", "f"],
            "field": ["blind_assessment"] * 6,
            "keyword": ["apricot", "apricot", "apricot", "ken", "ken", "apricot"],
            "kind": ["noun"] * 6,
            "drop_reason": [None, None, "person", "person", "person", "negated"],
        }
    )

    out = reasons_by_slug(settle_names(rows))

    assert out == {
        "a": None,
        "b": None,
        "c": None,
        "d": "person",
        "e": "person",
        "f": "negated",
    }


def test_settle_names_drops_a_name_everywhere() -> None:
    rows = pl.DataFrame(
        {
            "slug": ["a", "b", "c"],
            "field": ["notes"] * 3,
            "keyword": ["perry"] * 3,
            "kind": ["noun"] * 3,
            "drop_reason": [None, "person", "person"],
        }
    )

    assert reasons_by_slug(settle_names(rows)) == {
        "a": "person",
        "b": "person",
        "c": "person",
    }


def reasons_by_slug(frame: pl.DataFrame) -> dict[str, str | None]:
    return dict(zip(frame["slug"], frame["drop_reason"], strict=True))


def test_proper_nouns_ending_in_us_keep_their_ending(nlp: Language) -> None:
    assert "narcissus" in keywords(found(nlp, "Narcissus and Plums."))


@pytest.mark.parametrize(
    ("text", "negated"),
    [
        ("The cup isn't bitter.", "bitter"),
        ("It wasn't harsh at all.", "harsh"),
        ("It lacked sweetness.", "sweetness"),
        ("Without harshness or astringency.", "astringency"),
        ("Neither bitter nor sour.", "sour"),
    ],
)
def test_more_negations(nlp: Language, text: str, negated: str) -> None:
    assert reasons(found(nlp, text)).get(negated, "negated") == "negated"


def test_punctuation_trimmed_from_keywords(nlp: Language) -> None:
    frame = found(nlp, "Floral- and cocoa-toned. The world’s finest; the world's best.")
    words = keywords(frame)
    assert not {k for k in words if k[0] in "-‘’'" or k[-1] in "-‘’'."}
    assert "floral" in words
    assert not {k for k in words if "’" in k or "'s" in k}


def test_phrase_holding_a_person_is_dropped(nlp: Language) -> None:
    frame = found(nlp, "Produced by farmer Juan Pérez in Huila.", field="notes")
    assert not {k for k in counted(frame) if "juan" in k or "pérez" in k}


def test_words_tagged_as_people_lists_what_settle_names_keeps() -> None:
    rows = pl.DataFrame(
        {
            "slug": ["a", "b", "c", "d", "e"],
            "field": ["notes"] * 5,
            "keyword": ["jose", "jose", "jose", "perry", "perry"],
            "kind": ["noun"] * 5,
            "drop_reason": [None, None, "person", "person", None],
        }
    )

    assert words_tagged_as_people(rows) == [("jose", 1, 2)]


def test_words_every_review_shares_are_stopwords() -> None:
    # Every review is of a roasted coffee, many are tested as espresso, and
    # acidity is a scored part of the cup: none tells one coffee from another.
    assert {"roasted", "espresso", "acidity"} <= load_keyword_stopwords()


def test_review_and_retail_boilerplate_are_stopwords() -> None:
    # One from each group: the with-milk test, the roaster's retail text,
    # the processing paragraphs, generic praise.
    assert {"three part milk", "wholesale", "fruit skin", "exceptional coffee"} <= (
        load_keyword_stopwords()
    )


def test_phrase_counts_once_as_itself(nlp: Language) -> None:
    frame = found(nlp, "Dark chocolate, cocoa nib and brisk acidity.")

    assert {"dark chocolate", "cocoa nib", "brisk acidity"} <= counted(frame)
    assert not {"dark", "chocolate", "nib", "brisk"} & counted(frame)
    assert parts(frame)["dark chocolate"] == {"chocolate", "dark"}


def test_degree_words_dropped_from_phrases(nlp: Language) -> None:
    frame = found(nlp, "A lightly syrupy mouthfeel and a very full body.")

    assert "syrupy mouthfeel" in counted(frame)
    assert not any("lightly" in k or "very" in k for k in keywords(frame))


def test_filler_heads_stripped(nlp: Language) -> None:
    frame = found(nlp, "Floral notes and a chocolate tone.")

    assert {"floral", "chocolate"} <= counted(frame)
    assert not any(k.endswith((" note", " tone")) for k in keywords(frame))


def test_word_alone_still_counts(nlp: Language) -> None:
    frame = found(nlp, "Dark chocolate. The cup is dark and rich.")

    assert {"dark chocolate", "dark"} <= counted(frame)


def test_lists_are_split(nlp: Language) -> None:
    frame = found(nlp, "A distinctive floral and crisp chocolaty cup.")

    assert not any(" and " in k for k in keywords(frame))
    assert {"floral", "crisp", "chocolaty"} <= counted(frame)


def test_stopword_phrases_stay_dropped(nlp: Language) -> None:
    frame = found(
        nlp, "Brewed with three parts milk.", stopwords=load_keyword_stopwords()
    )

    assert "three part milk" not in counted(frame)


def _rows(*rows: tuple[str, str, str, str | None, str | None]) -> pl.DataFrame:
    """``(slug, keyword, kind, drop_reason, part_of)`` rows in one field."""
    return pl.DataFrame(
        [(slug, "blind_assessment", k, kind, r, p) for slug, k, kind, r, p in rows],
        schema={
            "slug": pl.String,
            "field": pl.String,
            "keyword": pl.String,
            "kind": pl.String,
            "drop_reason": pl.String,
            "part_of": pl.String,
        },
        orient="row",
    )


def test_common_phrase_drops_its_parts() -> None:
    frame = _rows(
        *[(f"s{i}", "dark chocolate", "phrase", None, None) for i in range(3)],
        *[(f"s{i}", "dark", "adjective", None, "dark chocolate") for i in range(3)],
    )
    out = resolve_phrases(frame, 2)

    assert set(out["keyword"]) == {"dark chocolate"}
    assert "part_of" not in out.columns


def test_rare_phrase_split_into_its_words() -> None:
    phrase = "dark bittersweet chocolate"
    frame = _rows(
        ("s1", phrase, "phrase", None, None),
        ("s1", "chocolate", "noun", None, phrase),
        ("s1", "dark", "adjective", None, phrase),
    )
    out = resolve_phrases(frame, 2)

    assert dict(out.select("keyword", "drop_reason").iter_rows()) == {
        phrase: "rare",
        "chocolate": None,
        "dark": None,
    }


def test_split_part_merges_with_the_same_word_alone() -> None:
    phrase = "dark bittersweet chocolate"
    frame = _rows(
        ("s1", phrase, "phrase", None, None),
        ("s1", "dark", "adjective", "negated", phrase),
        ("s1", "dark", "adjective", None, None),
    )
    out = resolve_phrases(frame, 2)

    assert out.filter(pl.col("keyword") == "dark")["drop_reason"].to_list() == [None]


def test_negated_mention_parts_do_not_leak() -> None:
    # Extraction has already merged s0's plain and negated mentions of the
    # phrase into one counted row; the negated mention's part remains.
    frame = _rows(
        *[(f"s{i}", "dark chocolate", "phrase", None, None) for i in range(2)],
        ("s0", "dark", "adjective", "negated", "dark chocolate"),
    )
    out = resolve_phrases(frame, 2)

    assert "dark" not in set(out["keyword"])


def test_rare_phrase_with_a_name_keeps_the_name_dropped() -> None:
    frame = _rows(
        ("s1", "farmer juan", "phrase", "person", None),
        ("s1", "juan", "noun", "person", "farmer juan"),
        ("s1", "farmer", "noun", None, "farmer juan"),
    )
    out = resolve_phrases(frame, 2)

    assert dict(out.select("keyword", "drop_reason").iter_rows())["juan"] == "person"


def test_stopword_ending_in_a_filler_head_stays_dropped(nlp: Language) -> None:
    frame = found(nlp, "A fine quality coffee.", stopwords=load_keyword_stopwords())

    assert "fine quality" not in counted(frame)
    assert not counted(frame)


def test_negated_phrase_negates_its_held_back_words(nlp: Language) -> None:
    frame = found(nlp, "The cup has no big bold dark bitter chocolate.")
    held = frame.filter(pl.col("part_of").is_not_null())

    assert not held.is_empty()
    assert set(held["drop_reason"]) == {"negated"}


def test_held_back_words_do_not_decide_names() -> None:
    # "lexa" is tagged as a person in two reviews and counted alone in one;
    # five held-back words of a phrase mustn't tip it into being a word.
    frame = _rows(
        ("s1", "lexa", "noun", "person", None),
        ("s2", "lexa", "noun", "person", None),
        ("s3", "lexa", "noun", None, None),
        *[(f"p{i}", "lexa", "noun", None, "lexa focus") for i in range(5)],
    )
    settled = settle_names(frame)

    assert set(settled["drop_reason"]) == {"person"}
    assert words_tagged_as_people(frame) == []
