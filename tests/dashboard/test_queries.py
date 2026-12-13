"""Tests for the dashboard's queries, over gold built from the fixture data."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import pytest

from coffee_review.dashboard.queries import (
    SCORES,
    Overview,
    connect,
    correlations,
    median_price_by_year,
    most_expensive,
    overview,
    price_and_scores,
    reviews_per_year,
    score_values,
    suspect_agtron_count,
    top_origins,
    top_roasters,
    unplaced_origins,
)
from coffee_review.pipeline.gold import run_gold
from tests.gold_fixture import (
    SMALLEST_PACK_GRAMS,
    write_fixture_enriched,
    write_fixture_keywords,
)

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


def test_overview_counts(con: duckdb.DuckDBPyConnection) -> None:
    assert overview(con) == Overview(
        reviews=6,
        green_reviews=1,
        roasters=3,
        countries=3,
        first_year=2020,
        last_year=2021,
        latest_month=date(2021, 9, 1),
        reference_year=2025,
    )


def test_reviews_per_year(con: duckdb.DuckDBPyConnection) -> None:
    assert reviews_per_year(con).rows() == [(2020, 3), (2021, 3)]


def test_top_origins_skip_unplaced(con: duckdb.DuckDBPyConnection) -> None:
    top = top_origins(con)

    assert top["origin_country"].to_list() == ["Ethiopia", "Colombia", "Kenya"]
    ethiopia = top.row(0, named=True)
    assert ethiopia["reviews"] == 2
    assert ethiopia["median_rating"] == 90.5
    assert ethiopia["median_price_per_100g"] == pytest.approx(9.675)


def test_unplaced_origins(con: duckdb.DuckDBPyConnection) -> None:
    assert unplaced_origins(con) == {"unknown": 1, "Multiple": 1}


def test_top_roasters(con: duckdb.DuckDBPyConnection) -> None:
    top = top_roasters(con)

    assert top["roaster"].to_list() == ["B Roaster", "A Roaster", "C Roaster"]
    assert top["reviews"].to_list() == [3, 2, 1]


def test_most_expensive_is_raw_and_has_pack_size(
    con: duckdb.DuckDBPyConnection,
) -> None:
    top = most_expensive(con, n=1)

    assert top.columns == [
        "title",
        "roaster",
        "review_year",
        "price_grams",
        "price_per_100g_real",
        "url",
    ]
    assert top["price_grams"][0] == SMALLEST_PACK_GRAMS
    assert top["title"][0] == "C Geisha Sample"


def test_median_price_by_year_uses_converted_prices_by_weight(
    con: duckdb.DuckDBPyConnection,
) -> None:
    assert median_price_by_year(con).rows() == [(2020, 7.35, 1), (2021, 40.0, 3)]


def test_score_values_drop_nulls_and_suspect_agtron(
    con: duckdb.DuckDBPyConnection,
) -> None:
    counts = dict(score_values(con).group_by("score").len().rows())

    assert counts["rating"] == 6
    assert counts["acidity"] == 5
    assert counts["agtron_ground"] == 5
    assert counts["agtron_whole"] == 5
    assert "with_milk" not in counts
    assert 689 not in score_values(con)["value"].to_list()


def test_suspect_agtron_count(con: duckdb.DuckDBPyConnection) -> None:
    assert suspect_agtron_count(con) == 1


def test_price_and_scores_only_converted_prices_by_weight(
    con: duckdb.DuckDBPyConnection,
) -> None:
    frame = price_and_scores(con)

    assert frame.height == 4
    assert frame.columns == ["price_per_100g_real", *SCORES]
    assert frame["agtron_ground"].null_count() == 1  # the suspect reading


def test_correlations_count_pairs(con: duckdb.DuckDBPyConnection) -> None:
    table = {row["score"]: row for row in correlations(con).iter_rows(named=True)}

    assert table["rating"]["reviews"] == 4
    assert table["rating"]["spearman"] == pytest.approx(0.0)
    assert table["acidity"]["reviews"] == 3
    assert table["agtron_ground"]["reviews"] == 3
    assert table["with_milk"]["reviews"] == 0
    assert table["with_milk"]["spearman"] is None
