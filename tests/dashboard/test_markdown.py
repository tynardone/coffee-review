"""Tests for the dashboard's Markdown tables: scraped text must show as written."""

from __future__ import annotations

import polars as pl

from coffee_review.dashboard.markdown import escape, markdown_table


def test_markdown_punctuation_shows_as_written() -> None:
    assert escape("Sh*t #She_Builds") == r"Sh\*t \#She\_Builds"


def test_html_is_not_passed_through() -> None:
    assert escape("<b>Bold</b> & co") == "&lt;b&gt;Bold&lt;/b&gt; &amp; co"


def test_table_cells() -> None:
    frame = pl.DataFrame(
        {
            "title": ["A [b] | c"],
            "url": ["https://www.coffeereview.com/review/a/"],
            "price": [1234.5],
            "grams": [None],
        },
        schema_overrides={"grams": pl.Float64},
    )

    table = markdown_table(
        frame,
        {"title": "Coffee", "price": "Price", "grams": "Pack (g)"},
        links={"title": "url"},
    )

    assert table.splitlines() == [
        "| Coffee | Price | Pack (g) |",
        "|---|---|---|",
        r"| [A \[b\] \| c](https://www.coffeereview.com/review/a/) | 1,234.50 | – |",
    ]


def test_table_decimals_per_column() -> None:
    frame = pl.DataFrame({"lift": [6.7], "price": [1.5]})

    table = markdown_table(
        frame, {"lift": "Lift", "price": "Price"}, decimals={"lift": 1}
    )

    assert "| 6.7 | 1.50 |" in table
