"""Keywords from review text: noun phrases, and nouns and adjectives on their own.

The text is parsed with a spaCy pipeline the caller loads and passes in, so
this module stays pure: text in, one row per review, field and keyword out.
Every keyword found is returned, with ``drop_reason`` saying why it isn't
counted (``stopword``, ``person``, ``negated``; ``keep_common`` adds ``rare``)
or null when it is. A keyword counts in a field if any of its mentions there
survives, so "No bitterness. A gentle bitterness." counts ``bitterness``.

A noun phrase counts once, as itself: "dark chocolate" is ``dark chocolate``,
not also ``dark`` and ``chocolate``. Adverbs are left out of it ("lightly
syrupy mouthfeel" → ``syrupy mouthfeel``) and filler nouns are dropped from
its end ("floral notes" → ``floral``). A phrase that is really a list ("floral
and crisp") isn't one: its words count separately. Each phrase also carries
the words it would split into (``part_of`` names the phrase), so
:func:`resolve_phrases` can split a phrase too rare to keep.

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
    "part_of": pl.String,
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
    filler_heads: frozenset[str],
    batch_size: int = 256,
    on_text: Callable[[], None] | None = None,
) -> pl.DataFrame:
    """Every keyword in every text, once per review and field.

    Args:
        texts: ``slug``, ``field`` and ``text`` (null or empty gives nothing).
        nlp: A loaded spaCy pipeline with a parser, lemmatiser and NER.
        stopwords: Keywords never counted (exact matches).
        allowed_names: Keywords tagged as a person that are counted anyway.
        filler_heads: Nouns dropped from the end of a phrase.
        batch_size: Texts per spaCy batch.
        on_text: Called once per row of ``texts``, for progress.

    Returns:
        ``slug, field, keyword, kind, drop_reason, part_of``, one row per
        ``(slug, field, keyword, part_of)``. ``part_of`` is null for a
        keyword in its own right, or names the phrase a held-back word
        belongs to.
    """
    rows = list(texts.select("slug", "field", "text").iter_rows())
    lemma = _lemmatiser(nlp)
    found: dict[tuple[str, str, str, str | None], tuple[int, str | None]] = {}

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
            for keyword, rank, reason, part_of in _doc_keywords(
                doc,
                lemma,
                stopwords=stopwords,
                allowed_names=allowed_names,
                filler_heads=filler_heads,
            ):
                key = (slug, field, keyword, part_of)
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
            (slug, field, keyword, KINDS[rank], reason, part_of)
            for (slug, field, keyword, part_of), (rank, reason) in found.items()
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
    # Held-back words of a phrase (``part_of``) are judged by the verdict but
    # don't vote on it: most are dropped later with their phrase, and they
    # mustn't tip a name into being a word.
    own = _own_rows(found)
    person = pl.col("drop_reason") == "person"
    as_person = pl.col("slug").filter(person & own).n_unique().over("keyword")
    counted = pl.col("slug").filter(pl.col("drop_reason").is_null() & own).n_unique()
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
    found = found.filter(_own_rows(found))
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


def resolve_phrases(found: pl.DataFrame, min_reviews: int) -> pl.DataFrame:
    """Keep each common phrase whole and split each rare one into its words.

    A phrase is common if at least ``min_reviews`` reviews count it. Its
    held-back words (``part_of`` the phrase) are dropped. A rare phrase's
    words become keywords in their own right, so its mentions aren't lost,
    and the phrase itself is marked ``rare``. Rows that then share a review,
    field and keyword merge: the earliest kind wins, and the keyword counts
    if any of its rows does.

    Returns:
        ``found`` without ``part_of``, one row per ``(slug, field, keyword)``.
    """
    own = pl.col("part_of").is_null()
    counted_phrase = (
        own & (pl.col("kind") == "phrase") & pl.col("drop_reason").is_null()
    )
    reviews = (
        found.filter(counted_phrase)
        .group_by("keyword")
        .agg(pl.col("slug").n_unique().alias("reviews"))
    )
    common = set(reviews.filter(pl.col("reviews") >= min_reviews)["keyword"].to_list())
    kept = found.filter(own | ~pl.col("part_of").is_in(list(common))).with_columns(
        pl.when(counted_phrase & ~pl.col("keyword").is_in(list(common)))
        .then(pl.lit("rare"))
        .otherwise(pl.col("drop_reason"))
        .alias("drop_reason")
    )
    rank = pl.col("kind").replace_strict(
        {kind: i for i, kind in enumerate(KINDS)}, return_dtype=pl.Int64
    )
    merged = (
        kept.with_row_index("order")
        .with_columns(rank=rank)
        .group_by("slug", "field", "keyword", maintain_order=True)
        .agg(
            pl.col("rank").min(),
            pl.when(pl.col("drop_reason").is_null().any())
            .then(pl.lit(None, pl.String))
            .otherwise(pl.col("drop_reason").drop_nulls().first())
            .first()
            .alias("drop_reason"),
        )
    )
    return merged.select(
        "slug",
        "field",
        "keyword",
        pl.col("rank")
        .replace_strict(dict(enumerate(KINDS)), return_dtype=pl.String)
        .alias("kind"),
        "drop_reason",
    )


def _own_rows(found: pl.DataFrame) -> pl.Expr:
    """Rows that are keywords in their own right, not a phrase's held-back words."""
    if "part_of" in found.columns:
        return pl.col("part_of").is_null()
    return pl.lit(value=True)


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
    filler_heads: frozenset[str],
) -> Iterator[tuple[str, int, str | None, str | None]]:
    people = {token.i for ent in doc.ents if ent.label_ == "PERSON" for token in ent}

    def judged(
        tokens: list[Token], rank: int, start: Token, part_of: str | None = None
    ) -> Iterator[tuple[str, int, str | None, str | None]]:
        keyword = _joined(tokens, lemma)
        if not _usable(keyword):
            return
        reason: str | None = None
        if keyword in stopwords:
            reason = "stopword"
        elif keyword not in allowed_names and any(
            t.i in people and lemma(t) not in allowed_names for t in tokens
        ):
            # One name in a phrase makes the phrase a name ("farmer juan
            # pérez"), unless the word tagged as a person is an allowed one
            # ("geisha variety").
            reason = "person"
        elif _negated(tokens, start):
            reason = "negated"
        yield keyword, rank, reason, part_of

    claimed: set[int] = set()
    for chunk in doc.noun_chunks:
        tokens = _trimmed(chunk)
        if not tokens or _is_list(chunk, tokens):
            # A list's words count on their own, from the loop below.
            continue
        claimed.update(t.i for t in tokens)
        words = [t for t in tokens if t.pos_ != "ADV"]
        if len(words) > 1 and _joined(words, lemma) in stopwords:
            # A stopword phrase stays dropped even when it ends in a filler
            # head ("fine quality coffee"): stripping mustn't get round it.
            yield from judged(words, 0, chunk[0])
            continue
        while len(words) > 1 and lemma(words[-1]) in filler_heads:
            words.pop()
        if len(words) > 1:
            phrase = _joined(words, lemma)
            own = list(judged(words, 0, chunk[0]))
            yield from own
            negated = any(reason == "negated" for _, _, reason, _ in own)
            # The words the phrase would split into, held back in case it's
            # too rare to keep: its last word as a noun, and the nouns and
            # adjectives before it. They share the phrase's negation ("no
            # big bold dark chocolate" negates chocolate too).
            held = [(words[-1], 1)] + [
                (token, 1 if token.pos_ in {"NOUN", "PROPN"} else 2)
                for token in words[:-1]
                if (token.pos_ in {"NOUN", "PROPN"} and token.dep_ != "compound")
                or token.pos_ == "ADJ"
            ]
            for token, rank in held:
                for keyword, kind, reason, part_of in judged(
                    [token], rank, token, phrase
                ):
                    if negated and reason is None:
                        reason = "negated"
                    yield keyword, kind, reason, part_of
        elif words and words[0].pos_ in {"NOUN", "PROPN"}:
            yield from judged(words, 1, words[0])
        elif words and words[0].pos_ == "ADJ":
            yield from judged(words, 2, words[0])
    for token in doc:
        if token.i in claimed:
            continue
        # Head nouns the noun-phrase finder missed ("No bitterness" parsed as
        # an adverbial); a noun inside a compound ("blood" in "blood orange")
        # isn't a head.
        if token.pos_ in {"NOUN", "PROPN"} and token.dep_ != "compound":
            yield from judged([token], 1, token)
        elif token.pos_ == "ADJ":
            yield from judged([token], 2, token)


def _joined(tokens: list[Token], lemma: Callable[[Token], str]) -> str:
    return " ".join(w for w in (lemma(token) for token in tokens) if w)


def _is_list(chunk: Span, tokens: list[Token]) -> bool:
    """Whether a conjunction or comma sits between the phrase's first and last word."""
    inside = chunk.doc[tokens[0].i : tokens[-1].i + 1]
    return any(t.pos_ == "CCONJ" or t.text == "," for t in inside)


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
