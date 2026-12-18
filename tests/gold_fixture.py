"""A small synthetic enriched layer for the gold layer's tests and CI.

No real reviews: every row is made up from the enriched contract tests' row,
changed just enough to cover what gold and the dashboard must handle: two
years, three roasters, a null origin and ``Multiple``, a review with no
price, a pod (converted, but no per-100 g price), a 20 g sample that tops
the price ranking, a suspect Agtron reading, missing sub-scores, and three roast levels
(one missing).
"""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import polars as pl

from coffee_review.models.enriched import year_columns
from coffee_review.models.keywords import keyword_frame
from coffee_review.storage.silver.enriched_store import ParquetEnrichedStore
from coffee_review.storage.silver.keywords_store import ParquetKeywordsStore
from tests.models.test_enriched_contract import enriched

if TYPE_CHECKING:
    from pathlib import Path

NO_PRICE: dict[str, object] = {
    "price_amount": None,
    "price_currency": None,
    "price_quantity": None,
    "price_unit": None,
    "price_grams": None,
    "price_usd": None,
    "price_usd_2025": None,
    "price_per_100g_usd_2025": None,
    "price_conversion": "no_price",
}
ROASTED: list[dict[str, object]] = [
    {"slug": "a"},
    {
        "slug": "b",
        "review_month": date(2021, 3, 1),
        "rating": 95,
        "origin_country": "Kenya",
        "origin_region": "Nyeri",
        "origin_growing_region": "Nyeri",
        "price_grams": 100.0,
        "price_per_100g_usd_2025": 40.0,
    },
    {
        "slug": "c",
        "title": "C Geisha Sample",
        "roaster": "B Roaster",
        "roast_level": "Dark",
        "review_month": date(2021, 9, 1),
        "rating": 90,
        "origin_country": "Colombia",
        "origin_region": "Huila",
        "origin_growing_region": "Huila",
        "price_grams": 20.0,
        "price_per_100g_usd_2025": 2000.0,
    },
    {
        "slug": "d",
        "roaster": "B Roaster",
        "roast_level": None,
        "origin_country": None,
        "origin_region": None,
        "origin_growing_region": None,
        **NO_PRICE,
    },
    {
        "slug": "e",
        "roaster": "B Roaster",
        "origin_country": "Multiple",
        "origin_region": None,
        "origin_growing_region": None,
        "price_unit": "pod",
        "price_quantity": 10.0,
        "price_grams": None,
        "price_per_100g_usd_2025": None,
    },
    {
        "slug": "f",
        "roaster": "C Roaster",
        "roast_level": "Light",
        "roaster_country": "Taiwan",
        "review_month": date(2021, 6, 1),
        "rating": 88,
        "agtron_ground": 689,
        "agtron_suspect": True,
        "acidity": None,
        "aftertaste": None,
        "price_per_100g_usd_2025": 12.0,
    },
]
ROASTED_FIXTURE_ROWS = len(ROASTED)
SMALLEST_PACK_GRAMS = 20.0


def write_fixture_enriched(
    data_dir: Path, *, base_year: int = 2025, green_rows: bool = True
) -> None:
    """Write the synthetic enriched tables under ``data_dir/enriched``.

    Args:
        data_dir: The data folder (the tables go in its ``enriched/``).
        base_year: The reference year the price columns are named for.
        green_rows: False writes an empty green table.
    """
    roasted = pl.concat([enriched("roasted", 2025, **row) for row in ROASTED])
    green = enriched("green")
    if not green_rows:
        green = green.clear()
    names = dict(zip(year_columns(2025), year_columns(base_year), strict=True))
    ParquetEnrichedStore(data_dir / "enriched").write(
        roasted.rename(names), green.rename(names), ""
    )


# Keywords for the fixture reviews a–f: (slug, field, keyword, kind). Chosen so
# each dashboard query has a hand-checkable answer: chocolate is the commonest
# tasting-note keyword (a, b, c, f); blood orange and its own word orange
# appear together (b, c); geisha and natural are notes keywords.
KEYWORD_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("a", "blind_assessment", "chocolate", "noun"),
    ("b", "blind_assessment", "chocolate", "noun"),
    ("c", "blind_assessment", "chocolate", "noun"),
    ("f", "blind_assessment", "chocolate", "noun"),
    ("b", "blind_assessment", "blood orange", "phrase"),
    ("c", "blind_assessment", "blood orange", "phrase"),
    ("b", "blind_assessment", "orange", "noun"),
    ("c", "blind_assessment", "orange", "noun"),
    ("a", "blind_assessment", "juicy", "adjective"),
    ("b", "blind_assessment", "juicy", "adjective"),
    ("c", "notes", "geisha", "noun"),
    ("b", "notes", "natural", "noun"),
    ("c", "notes", "natural", "noun"),
)
BOTTOM_LINE_ROWS: tuple[tuple[str, str, str, str], ...] = (
    ("a", "bottom_line", "sweet", "adjective"),
    ("d", "bottom_line", "sweet", "adjective"),
)
KEYWORD_FIXTURE_ROWS = len(KEYWORD_ROWS) + len(BOTTOM_LINE_ROWS)


def write_fixture_keywords(
    data_dir: Path, *, bottom_line: bool = True, every_review: bool = False
) -> None:
    """Write the synthetic keyword table under ``data_dir/keywords``.

    Args:
        data_dir: The data folder (the table goes in its ``keywords/``).
        bottom_line: False leaves out the bottom-line keywords.
        every_review: True adds ``sweetness`` to every review's tasting note.
    """
    rows = KEYWORD_ROWS + (BOTTOM_LINE_ROWS if bottom_line else ())
    if every_review:
        rows += tuple(
            (str(row["slug"]), "blind_assessment", "sweetness", "noun")
            for row in ROASTED
        )
    frame = keyword_frame(
        pl.DataFrame(rows, schema=["slug", "field", "keyword", "kind"], orient="row")
    )
    ParquetKeywordsStore(data_dir / "keywords").write(frame, "")
