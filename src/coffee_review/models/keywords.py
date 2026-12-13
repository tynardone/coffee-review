"""The keywords stage's contract: one row per review, text field and keyword.

``slug`` joins to the reviews; ``field`` names the text the keyword came from;
``kind`` says how it was found (a noun phrase, a head noun, or an adjective,
the first that applies). The review text itself is never in this table.
"""

from __future__ import annotations

import pandera.polars as pa
import polars as pl
from pandera.errors import SchemaErrors

KEYWORD_FIELDS: tuple[str, ...] = ("blind_assessment", "notes", "bottom_line")
KEYWORD_KINDS: tuple[str, ...] = ("phrase", "noun", "adjective")

KeywordField = pl.Enum(KEYWORD_FIELDS)
KeywordKindType = pl.Enum(KEYWORD_KINDS)

KEYWORDS_SCHEMA = pa.DataFrameSchema(
    {
        "slug": pa.Column(pl.String, description="The review."),
        "field": pa.Column(KeywordField, description="The text it came from."),
        "keyword": pa.Column(
            pl.String,
            checks=pa.Check.str_length(min_value=1),
            description="Lemmatised, lower-case keyword.",
        ),
        "kind": pa.Column(KeywordKindType, description="How it was found."),
    },
    unique=["slug", "field", "keyword"],
    strict=True,
    ordered=True,
    name="review keywords",
)


class KeywordsContractError(Exception):
    """The keyword table broke its contract: a bug in the keywords stage."""


def keyword_frame(frame: pl.DataFrame) -> pl.DataFrame:
    """``frame``'s four keyword columns, with ``field`` and ``kind`` as enums.

    Raises:
        KeywordsContractError: If a ``field`` or ``kind`` isn't one of the
            listed values.
    """
    enums = {"field": KeywordField, "kind": KeywordKindType}
    for column, dtype in enums.items():
        unknown = frame.filter(pl.col(column).cast(dtype, strict=False).is_null())
        if not unknown.is_empty():
            values = ", ".join(sorted(set(unknown[column].cast(pl.String))))
            msg = f"review keywords broke their contract:\n  {column}: unknown {values}"
            raise KeywordsContractError(msg)
    return frame.select(
        pl.col("slug"),
        pl.col("field").cast(KeywordField),
        pl.col("keyword"),
        pl.col("kind").cast(KeywordKindType),
    )


def validate_keywords(frame: pl.DataFrame) -> pl.DataFrame:
    """Check the keyword table against its contract; return it unchanged.

    Raises:
        KeywordsContractError: If any check fails; the message lists each one.
    """
    try:
        KEYWORDS_SCHEMA.validate(frame, lazy=True)
    except SchemaErrors as errors:
        cases = errors.failure_cases.select("column", "check").unique(
            maintain_order=True
        )
        lines = [
            f"  {column or 'table'}: {check}" for column, check in cases.iter_rows()
        ]
        raise KeywordsContractError(
            "review keywords broke their contract:\n" + "\n".join(lines)
        ) from None
    return frame
