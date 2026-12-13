"""Keywords from review text: noun phrases, their head nouns and adjectives.

The text is parsed with a spaCy pipeline the caller loads and passes in, so
this module stays pure: text in, one row per review, field and keyword out.
Every keyword found is returned, with ``drop_reason`` saying why it isn't
counted (``stopword``, ``person``, ``negated``; ``keep_common`` adds ``rare``)
or null when it is. A keyword counts in a field if any of its mentions there
survives, so "No bitterness. A gentle bitterness." counts ``bitterness``.

Keywords are lemmas in lower case ("Blood Oranges" → ``blood orange``). Proper
nouns are lemmatised as common nouns once lower-cased, so a capitalised
"Plums" still becomes ``plum``.
"""

from __future__ import annotations

import re
from functools import cache
from typing import TYPE_CHECKING, Literal

import polars as pl
from spacy.tokens import Doc

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from spacy.language import Language
    from spacy.tokens import Span, Token

type KeywordKind = Literal["phrase", "noun", "adjective"]
type DropReason = Literal["stopword", "negated", "person", "rare"]

# How a keyword was found, in order of precedence: a keyword found more than
# one way in a field keeps the first.
KINDS: tuple[KeywordKind, ...] = ("phrase", "noun", "adjective")

KEYWORD_SCHEMA = {
    "slug": pl.String,
    "field": pl.String,
    "keyword": pl.String,
    "kind": pl.String,
    "drop_reason": pl.String,
}

_LINK = re.compile(
    # a URL, without trailing punctuation
    r"(?:https?://|www\.)\S+?(?=[.,;:!?)]*(?:\s|$))"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.\w+"  # an e-mail address
)
# Lemmas that negate what follows them in the same sentence ("no bitterness",
# "without any harshness", "lacked sweetness"); "n't" is lemmatised as "not".
_NEGATION_CUES = frozenset({"no", "not", "without", "never", "neither", "nor", "lack"})
_NEGATION_WINDOW = 3
# A keyword in one of these roles is negated when the word it hangs off is
# ("the cup isn't bitter", "it doesn't have sweetness").
_GOVERNED = frozenset({"acomp", "attr", "dobj", "nsubj", "oprd", "pobj"})
# Punctuation trimmed from either end of a word ("floral-", "review‘").
_EDGE_PUNCTUATION = "-‐–—'\"“”‘’.,;:!?()[]/*"
# Words trimmed from the start of a noun phrase.
_LEADING_FILLER = frozenset({"no", "any", "some", "such", "much", "more", "most"})
_TRIMMED_POS = frozenset({"DET", "PRON", "PUNCT", "SYM", "CCONJ", "ADP"})


def strip_links(text: str) -> str:
    """``text`` without URLs and e-mail addresses (retail boilerplate in notes)."""
    return _LINK.sub("", text)


def extract_keywords(
    texts: pl.DataFrame,
    nlp: Language,
    *,
    stopwords: frozenset[str],
    allowed_names: frozenset[str],
    batch_size: int = 256,
    on_text: Callable[[], None] | None = None,
) -> pl.DataFrame:
    """Every keyword in every text, once per review and field.

    Args:
        texts: ``slug``, ``field`` and ``text`` (null or empty gives nothing).
        nlp: A loaded spaCy pipeline with a parser, lemmatiser and NER.
        stopwords: Keywords never counted (exact matches).
        allowed_names: Keywords tagged as a person that are counted anyway.
        batch_size: Texts per spaCy batch.
        on_text: Called once per row of ``texts``, for progress.

    Returns:
        ``slug, field, keyword, kind, drop_reason``, one row per
        ``(slug, field, keyword)``.
    """
    rows = list(texts.select("slug", "field", "text").iter_rows())
    lemma = _lemmatiser(nlp)
    found: dict[tuple[str, str, str], tuple[int, str | None]] = {}

    def parsed() -> Iterator[tuple[Doc | None, tuple[str, str]]]:
        to_parse = ((strip_links(t), (s, f)) for s, f, t in rows if t and t.strip())
        docs = nlp.pipe(to_parse, as_tuples=True, batch_size=batch_size)
        for slug, field, text in rows:
            if text and text.strip():
                yield next(docs)
            else:
                yield None, (slug, field)

    for doc, (slug, field) in parsed():
        if doc is not None:
            for keyword, rank, reason in _doc_keywords(
                doc, lemma, stopwords=stopwords, allowed_names=allowed_names
            ):
                key = (slug, field, keyword)
                if key in found:
                    old_rank, old_reason = found[key]
                    reason = (
                        None if reason is None or old_reason is None else old_reason
                    )
                    rank = min(rank, old_rank)
                found[key] = (rank, reason)
        if on_text is not None:
            on_text()

    return pl.DataFrame(
        [
            (slug, field, keyword, KINDS[rank], reason)
            for (slug, field, keyword), (rank, reason) in found.items()
        ],
        schema=KEYWORD_SCHEMA,
        orient="row",
    )


def settle_names(found: pl.DataFrame) -> pl.DataFrame:
    """Decide, across all reviews, whether each person-tagged keyword is a name.

    The name recogniser tags common words as people now and then ("Raspberry"
    at the start of a sentence). A keyword tagged as a person in fewer reviews
    than it's counted in is a word: those mentions count. Otherwise it's a
    name: every mention of it, tagged or not, becomes ``person``, so a name
    the recogniser missed once isn't published from that review.
    """
    person = pl.col("drop_reason") == "person"
    as_person = pl.col("slug").filter(person).n_unique().over("keyword")
    counted = pl.col("slug").filter(pl.col("drop_reason").is_null()).n_unique()
    is_name = (as_person > 0) & (as_person >= counted.over("keyword"))
    return found.with_columns(
        pl.when(person & ~is_name)
        .then(pl.lit(None, pl.String))
        .when(pl.col("drop_reason").is_null() & is_name)
        .then(pl.lit("person"))
        .otherwise(pl.col("drop_reason"))
        .alias("drop_reason")
    )


def words_tagged_as_people(found: pl.DataFrame) -> list[tuple[str, int, int]]:
    """Keywords tagged as a person somewhere that ``settle_names`` counts as words.

    For the report: a real name among them belongs in ``keyword_stopwords.csv``.

    Returns:
        ``(keyword, reviews tagged as a person, reviews counted)``, commonest
        first.
    """
    person = pl.col("drop_reason") == "person"
    counted = pl.col("drop_reason").is_null()
    return [
        (keyword, as_person, kept)
        for keyword, as_person, kept in found.group_by("keyword")
        .agg(
            pl.col("slug").filter(person).n_unique().alias("as_person"),
            pl.col("slug").filter(counted).n_unique().alias("counted"),
        )
        .filter((pl.col("as_person") > 0) & (pl.col("as_person") < pl.col("counted")))
        .sort(["counted", "keyword"], descending=[True, False])
        .iter_rows()
    ]


def keep_common(found: pl.DataFrame, min_reviews: int) -> pl.DataFrame:
    """``found`` with ``drop_reason = "rare"`` on counted keywords in too few reviews.

    Reviews are counted across all fields: a keyword in two fields of one
    review counts once.
    """
    counted = pl.col("drop_reason").is_null()
    reviews = pl.col("slug").filter(counted).n_unique().over("keyword")
    return found.with_columns(
        pl.when(counted & (reviews < min_reviews))
        .then(pl.lit("rare"))
        .otherwise(pl.col("drop_reason"))
        .alias("drop_reason")
    )


def _doc_keywords(
    doc: Doc,
    lemma: Callable[[Token], str],
    *,
    stopwords: frozenset[str],
    allowed_names: frozenset[str],
) -> Iterator[tuple[str, int, str | None]]:
    people = {token.i for ent in doc.ents if ent.label_ == "PERSON" for token in ent}

    def judged(
        tokens: list[Token], rank: int, start: Token
    ) -> Iterator[tuple[str, int, str | None]]:
        keyword = " ".join(w for w in (lemma(token) for token in tokens) if w)
        if not _usable(keyword):
            return
        reason: str | None = None
        if keyword in stopwords:
            reason = "stopword"
        elif keyword not in allowed_names and any(t.i in people for t in tokens):
            # One name in a phrase makes the phrase a name ("farmer juan pérez").
            reason = "person"
        elif _negated(tokens, start):
            reason = "negated"
        yield keyword, rank, reason

    for chunk in doc.noun_chunks:
        tokens = _trimmed(chunk)
        if not tokens:
            continue
        if len(tokens) > 1:
            yield from judged(tokens, 0, chunk[0])
        if chunk.root in tokens:
            yield from judged([chunk.root], 1, chunk[0])
    for token in doc:
        # Head nouns the noun-phrase finder missed ("No bitterness" parsed as
        # an adverbial); a noun inside a compound ("blood" in "blood orange")
        # isn't a head.
        if token.pos_ in {"NOUN", "PROPN"} and token.dep_ != "compound":
            yield from judged([token], 1, token)
        elif token.pos_ == "ADJ":
            yield from judged([token], 2, token)


def _trimmed(chunk: Span) -> list[Token]:
    # Possessive endings go too: "the world's finest" is "world finest".
    tokens = [t for t in chunk if t.pos_ not in {"PUNCT", "SYM"} and t.dep_ != "case"]
    while tokens and (
        tokens[0].pos_ in _TRIMMED_POS or tokens[0].lower_ in _LEADING_FILLER
    ):
        tokens.pop(0)
    return tokens


def _negated(tokens: list[Token], start: Token) -> bool:
    return _cue_before(start) or any(_governed(token) for token in tokens)


def _is_cue(token: Token) -> bool:
    return token.lower_ in _NEGATION_CUES or token.lemma_.lower() in _NEGATION_CUES


def _cue_before(start: Token) -> bool:
    if _is_cue(start):
        return True
    # Look back a few words, but not past punctuation, a conjunction or the
    # sentence's start: "no sugar, chocolate" doesn't negate chocolate.
    for back in range(1, _NEGATION_WINDOW + 1):
        i = start.i - back
        if i < start.sent.start:
            return False
        token = start.doc[i]
        if _is_cue(token):
            return True
        if token.pos_ in {"PUNCT", "CCONJ"}:
            return False
    return False


def _governed(token: Token, depth: int = 0) -> bool:
    if any(child.dep_ == "neg" for child in token.children):
        return True
    head = token.head
    head_negated = _is_cue(head) or any(c.dep_ == "neg" for c in head.children)
    if head is not token and token.dep_ in _GOVERNED and head_negated:
        return True
    # "without harshness or astringency": the second word shares the first's
    # negation.
    if token.dep_ == "conj" and head is not token and depth < 5:
        return _cue_before(head) or _governed(head, depth + 1)
    return False


def _usable(keyword: str) -> bool:
    bare = keyword.replace(",", "").replace(".", "").replace(" ", "")
    return len(keyword) > 1 and any(c.isalpha() for c in keyword) and not bare.isdigit()


def _lemmatiser(nlp: Language) -> Callable[[Token], str]:
    """A token's lemma in lower case, proper nouns lemmatised as common nouns."""
    lemmatizer = nlp.get_pipe("lemmatizer")

    @cache
    def as_noun(word: str) -> str:
        if word.endswith("us"):  # "narcissus" isn't a plural
            return word
        doc = lemmatizer(Doc(nlp.vocab, words=[word], pos=["NOUN"]))
        return doc[0].lemma_.lower() or word

    def lemma(token: Token) -> str:
        text = token.lemma_
        if token.pos_ == "PROPN" or text != text.lower():
            text = as_noun(token.lower_)
        return text.strip(_EDGE_PUNCTUATION)

    return lemma
