"""Tests for loading priced reviews, over gold built from the fixture data."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from coffee_review.analysis.price_trend import load_priced
from coffee_review.dashboard.queries import connect
from coffee_review.pipeline.gold import run_gold
from tests.gold_fixture import write_fixture_enriched, write_fixture_keywords

if TYPE_CHECKING:
    from collections.abc import Iterator

    import duckdb

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def con(
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[duckdb.DuckDBPyConnection]:
    data = tmp_path_factory.mktemp("data")
    write_fixture_enriched(data)
    write_fixture_keywords(data)
    path = data / "gold" / "coffee.duckdb"
    run_gold(
        enriched_dir=data / "enriched",
        keywords_dir=data / "keywords",
        gold_path=path,
        base_year=2025,
    )
    connection = connect(path)
    yield connection
    connection.close()


def test_load_priced_keeps_priced_reviews_from_2010(
    con: duckdb.DuckDBPyConnection,
) -> None:
    # d has no price; e is a pod (converted, but no per-100 g price).
    assert sorted(load_priced(con)["slug"]) == ["a", "b", "c", "f"]


def test_load_priced_gathers_notes_keywords_only(
    con: duckdb.DuckDBPyConnection,
) -> None:
    keywords = dict(load_priced(con).select("slug", "notes_keywords").iter_rows())
    assert keywords["c"] == ["geisha", "natural"]
    assert keywords["b"] == ["natural"]
    # a has only tasting-note and bottom-line keywords.
    assert keywords["a"] == []
