"""Tests for loading the flavour analysis's data, over gold from the fixture."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from coffee_review.analysis.flavour import load_context, load_tasting_keywords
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


def test_load_tasting_keywords_uses_the_blind_assessment_only(
    con: duckdb.DuckDBPyConnection,
) -> None:
    pairs = load_tasting_keywords(con)
    assert set(pairs["slug"]) == {"a", "b", "c", "f"}
    assert "geisha" not in set(pairs["keyword"])  # a notes keyword
    assert "sweet" not in set(pairs["keyword"])  # a bottom-line keyword


def test_load_context_has_every_review_and_price_only_when_converted(
    con: duckdb.DuckDBPyConnection,
) -> None:
    context = load_context(con)
    assert sorted(context["slug"]) == ["a", "b", "c", "d", "e", "f"]
    prices = dict(context.select("slug", "price_per_100g_real").iter_rows())
    assert prices["d"] is None
    assert prices["e"] is None
    assert prices["a"] is not None
    notes = dict(context.select("slug", "notes_keywords").iter_rows())
    assert notes["c"] == ["geisha", "natural"]
