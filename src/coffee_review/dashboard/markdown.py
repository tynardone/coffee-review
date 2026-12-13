"""Markdown tables for the dashboard, with scraped text shown exactly as written.

Titles and roaster names come from scraped pages. Put into Markdown as they
are, ``#She_Builds`` turns into emphasis and ``<...>`` passes through as HTML
on a public page, so every text cell is escaped.
"""

from __future__ import annotations

import html
import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import polars as pl

# Punctuation Markdown (Pandoc) gives a meaning to; a backslash makes it literal.
_MARKDOWN = re.compile(r"([\\`*_{}\[\]()#+\-.!|~^$])")


def escape(text: str) -> str:
    """``text`` as literal Markdown: HTML escaped, Markdown punctuation backslashed."""
    return _MARKDOWN.sub(r"\\\1", html.escape(text, quote=False))


def markdown_table(
    frame: pl.DataFrame,
    headers: dict[str, str],
    *,
    links: dict[str, str] | None = None,
    decimals: dict[str, int] | None = None,
) -> str:
    """A Markdown table of ``frame``'s columns named in ``headers``.

    Args:
        frame: The rows to show.
        headers: Column name → header text (ours, not escaped), in order.
        links: Text column → URL column; that column's text links to the URL.
        decimals: Column → decimal places for its floats (default two).

    Returns:
        The table: text escaped, floats as ``1,234.50``, nulls as ``–``.
    """
    links = links or {}
    decimals = decimals or {}
    lines = [
        "| " + " | ".join(headers.values()) + " |",
        "|" + "---|" * len(headers),
    ]
    for row in frame.iter_rows(named=True):
        cells = []
        for name in headers:
            cell = _cell(row[name], decimals.get(name, 2))
            if name in links and row[name] is not None:
                url = str(row[links[name]]).replace(")", "%29").replace(" ", "%20")
                cell = f"[{cell}]({url})"
            cells.append(cell)
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _cell(value: object, places: int = 2) -> str:
    if value is None:
        return "–"
    if isinstance(value, float):
        return f"{value:,.{places}f}"
    return escape(str(value))
