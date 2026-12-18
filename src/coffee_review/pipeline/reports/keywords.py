"""The keywords report: what was kept, and what was dropped and why.

It exists to judge and tune the extraction: the top keywords per field show
whether they look like coffee words; the dropped lists show what the
stopword list, the people's-names rule and the rarity threshold removed.
"""

from __future__ import annotations

from dataclasses import dataclass

import polars as pl

from coffee_review.models.keywords import KEYWORD_FIELDS
from coffee_review.pipeline.reports.markdown import cell

FIELD_NAMES = {
    "blind_assessment": "tasting note",
    "notes": "notes",
    "bottom_line": "bottom line",
}
DROP_REASONS = {
    "stopword": "in keyword_stopwords.csv",
    "negated": 'only ever negated ("no bitterness")',
    "person": "a person's name (add to keyword_allowed_names.csv if it isn't)",
    "rare": "in too few reviews",
}
TOP_KEPT = 50
TOP_DROPPED = 30


@dataclass(frozen=True)
class KeywordsReport:
    """What a keywords run kept and dropped.

    Attributes:
        reviews: Roasted reviews read.
        covered: Reviews with at least one kept keyword.
        rows: Rows in the keyword table.
        keywords: Distinct kept keywords.
        min_reviews: The rarity threshold used.
        top: Per field, the commonest kept keywords and their review counts.
        dropped: The commonest dropped keywords: keyword, reason, reviews.
        people: People's names dropped, with review counts.
        named_words: Keywords tagged as a person somewhere but counted as
            words: keyword, reviews tagged, reviews counted.
    """

    reviews: int
    covered: int
    rows: int
    keywords: int
    min_reviews: int
    top: dict[str, list[tuple[str, int]]]
    dropped: list[tuple[str, str, int]]
    people: list[tuple[str, int]]
    named_words: list[tuple[str, int, int]]

    def summary(self) -> str:
        """One line for the log."""
        return (
            f"keywords: {self.keywords:,} keywords · {self.covered:,} of"
            f" {self.reviews:,} reviews have one · {self.rows:,} rows"
        )


def build_keywords_report(
    found: pl.DataFrame,
    *,
    reviews: int,
    min_reviews: int,
    named_words: list[tuple[str, int, int]] | None = None,
) -> KeywordsReport:
    """Count what was kept and dropped.

    Args:
        found: Every keyword found, with ``drop_reason`` (null when kept).
        reviews: How many reviews were read.
        min_reviews: The rarity threshold used.
        named_words: From ``words_tagged_as_people``, before names are settled.
    """
    kept = found.filter(pl.col("drop_reason").is_null())
    dropped = found.filter(pl.col("drop_reason").is_not_null())

    def counts(frame: pl.DataFrame, by: list[str]) -> pl.DataFrame:
        return (
            frame.group_by(by)
            .agg(pl.col("slug").n_unique().alias("reviews"))
            .sort(["reviews", *by], descending=[True, *([False] * len(by))])
        )

    top = {
        field: [
            (k, n)
            for k, n in counts(kept.filter(pl.col("field") == field), ["keyword"])
            .head(TOP_KEPT)
            .iter_rows()
        ]
        for field in KEYWORD_FIELDS
    }
    dropped_rows = [
        (k, reason, n)
        for reason in DROP_REASONS
        for k, n in counts(
            # A keyword dropped for this reason somewhere and counted nowhere.
            dropped.filter(
                (pl.col("drop_reason") == reason)
                & ~pl.col("keyword").is_in(kept["keyword"].implode())
            ),
            ["keyword"],
        )
        .head(TOP_DROPPED)
        .iter_rows()
    ]
    people = [
        (k, n)
        for k, n in counts(
            dropped.filter(pl.col("drop_reason") == "person"), ["keyword"]
        ).iter_rows()
    ]
    return KeywordsReport(
        reviews=reviews,
        covered=kept["slug"].n_unique(),
        rows=kept.height,
        keywords=kept["keyword"].n_unique(),
        min_reviews=min_reviews,
        top=top,
        dropped=dropped_rows,
        people=people,
        named_words=named_words or [],
    )


def render_keywords_report(report: KeywordsReport) -> str:
    """The full report as Markdown."""
    sections = [
        [
            "# Keywords report",
            "",
            (
                f"{report.summary()}. Kept: keywords in at least {report.min_reviews:,}"
                " reviews. The review text itself is never stored."
            ),
        ]
    ]
    for field in KEYWORD_FIELDS:
        rows = report.top[field]
        sections.append(
            [
                f"## Top keywords: {FIELD_NAMES[field]}",
                "",
                *(
                    ["| Keyword | Reviews |", "|---|---|"]
                    + [f"| {cell(k)} | {n:,} |" for k, n in rows]
                    if rows
                    else ["None."]
                ),
            ]
        )
    sections.append(
        [
            "## Reviews with no keywords",
            "",
            (
                f"Reviews with no keywords: {report.reviews - report.covered:,}"
                f" of {report.reviews:,}."
            ),
        ]
    )
    sections.append(
        [
            "## Dropped keywords",
            "",
            (
                "The commonest keywords never counted, by reason (up to"
                f" {TOP_DROPPED} each)."
            ),
            "",
            *(f"- **{r}**: {about}" for r, about in DROP_REASONS.items()),
            "",
            "| Keyword | Reason | Reviews |",
            "|---|---|---|",
            *(f"| {cell(k)} | {r} | {n:,} |" for k, r, n in report.dropped),
        ]
    )
    sections.append(
        [
            "## People's names dropped",
            "",
            (
                "Keywords judged to be people's names: tagged as a person in at"
                " least as many reviews as they'd count in. A variety or place"
                " among them belongs in `keyword_allowed_names.csv`."
            ),
            "",
            *(
                ["| Keyword | Reviews |", "|---|---|"]
                + [f"| {cell(k)} | {n:,} |" for k, n in report.people]
                if report.people
                else ["None."]
            ),
        ]
    )
    sections.append(
        [
            "## Tagged as a person, counted as a word",
            "",
            (
                "Keywords the name recogniser tagged as a person in some reviews"
                " but that count, being counted in more. Most are flavours or"
                " places; a real name among them belongs in"
                " `keyword_stopwords.csv`."
            ),
            "",
            *(
                ["| Keyword | Tagged as a person | Counted |", "|---|---|---|"]
                + [f"| {cell(k)} | {p:,} | {n:,} |" for k, p, n in report.named_words]
                if report.named_words
                else ["None."]
            ),
        ]
    )
    return "\n\n".join("\n".join(lines) for lines in sections) + "\n"
