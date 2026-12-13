"""Tests for the dashboard's queries, over gold built from the fixture data."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import polars as pl
import pytest

from coffee_review.dashboard.queries import (
    ROAST_LEVELS,
    SCORES,
    Overview,
    best_value,
    connect,
    correlations,
    finder_rows,
    keyword_min_reviews,
    keyword_pairs,
    keyword_rating_lift,
    keyword_rating_price,
    keyword_share,
    keyword_share_by_year,
    keywords_covered,
    median_price_by_year,
    most_expensive,
    origin_map,
    overview,
    price_and_scores,
    price_by_rating,
    rating_by_year,
    reviews_per_year,
    roast_values,
    roaster_countries_by_year,
    roaster_standouts,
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
    from pathlib import Path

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


# --- keywords (fixture: chocolate in a, b, c, f; blood orange and orange in
# b, c; juicy in a, b; geisha in c and natural in b, c (notes); sweet in a, d
# (bottom line); six reviews, e has no keywords)


def test_keyword_share(con: duckdb.DuckDBPyConnection) -> None:
    share = keyword_share(con, "blind_assessment")

    assert share.row(0, named=True) == {
        "keyword": "chocolate",
        "reviews": 4,
        "share": pytest.approx(4 / 6),
    }
    assert keyword_share(con, "notes", n=1)["keyword"].to_list() == ["natural"]


def test_keywords_covered(con: duckdb.DuckDBPyConnection) -> None:
    assert keywords_covered(con) == 5


def test_keyword_share_by_year(con: duckdb.DuckDBPyConnection) -> None:
    assert keyword_share_by_year(con, ["chocolate"]).is_empty()  # years < 50

    by_year = keyword_share_by_year(con, ["chocolate"], min_year_reviews=1)

    assert by_year.select("year", "reviews", "year_reviews", "share").rows() == [
        (2020, 1, 3, pytest.approx(1 / 3)),
        (2021, 3, 3, pytest.approx(1.0)),
    ]


def test_keyword_share_by_year_with_no_keywords(con: duckdb.DuckDBPyConnection) -> None:
    by_year = keyword_share_by_year(con, [], min_year_reviews=1)

    assert by_year.is_empty()
    assert by_year.columns == ["year", "keyword", "reviews", "year_reviews", "share"]


def test_keyword_pairs(con: duckdb.DuckDBPyConnection) -> None:
    pairs = keyword_pairs(con, top=50, min_both=2)
    found = {(a, b): (both, lift) for a, b, both, lift in pairs.iter_rows()}

    assert found[("blood orange", "chocolate")] == (2, pytest.approx(1.5))
    assert ("blood orange", "orange") not in found  # a phrase and its own word
    assert all(both >= 2 for both, _ in found.values())


def test_keyword_rating_price(con: duckdb.DuckDBPyConnection) -> None:
    rows = keyword_rating_price(con, "blind_assessment")
    chocolate = rows.filter(pl.col("keyword") == "chocolate").row(0, named=True)

    assert chocolate == {
        "keyword": "chocolate",
        "with_reviews": 4,
        "rating_with": 91.5,
        "rating_without": 93.0,
        "priced_with": 4,
        "price_with": 26.0,
        "priced_without": 0,
        "price_without": None,
    }


def test_keyword_min_reviews(con: duckdb.DuckDBPyConnection) -> None:
    assert keyword_min_reviews(con) == 1  # geisha: review c only


def test_a_keyword_in_every_review(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path, every_review=True)
    path = tmp_path / "gold" / "coffee.duckdb"
    run_gold(
        enriched_dir=tmp_path / "enriched",
        keywords_dir=tmp_path / "keywords",
        gold_path=path,
        base_year=2025,
    )
    with connect(path) as connection:
        share = keyword_share(connection, "blind_assessment").filter(
            pl.col("keyword") == "sweetness"
        )
        row = (
            keyword_rating_price(connection, "blind_assessment")
            .filter(pl.col("keyword") == "sweetness")
            .row(0, named=True)
        )

    assert share["share"].item() == 1.0
    assert row["rating_without"] is None
    assert row["price_without"] is None
    assert row["priced_without"] == 0


def test_a_field_with_no_keywords(tmp_path: Path) -> None:
    write_fixture_enriched(tmp_path)
    write_fixture_keywords(tmp_path, bottom_line=False)
    path = tmp_path / "gold" / "coffee.duckdb"
    run_gold(
        enriched_dir=tmp_path / "enriched",
        keywords_dir=tmp_path / "keywords",
        gold_path=path,
        base_year=2025,
    )
    with connect(path) as connection:
        assert keyword_share(connection, "bottom_line").is_empty()
        assert keyword_rating_price(connection, "bottom_line").is_empty()


def test_keyword_pairs_skip_words_of_one_phrase() -> None:
    import duckdb as db

    with db.connect() as connection:
        connection.sql("create table reviews as select unnest(['x', 'y', 'z']) as slug")
        connection.sql(
            """
            create table review_keywords as
            select * from (values
                ('x', 'blind_assessment', 'black cherry', 'phrase'),
                ('x', 'blind_assessment', 'black', 'adjective'),
                ('x', 'blind_assessment', 'cherry', 'noun'),
                ('y', 'blind_assessment', 'black', 'adjective'),
                ('y', 'blind_assessment', 'cherry', 'noun')
            ) as t(slug, field, keyword, kind)
            """
        )
        pairs = keyword_pairs(connection, top=50, min_both=1)

    found = {(a, b): both for a, b, both, _ in pairs.iter_rows()}
    assert found[("black", "cherry")] == 1  # only y: in x they're one phrase


def test_rating_by_year(con: duckdb.DuckDBPyConnection) -> None:
    rows = rating_by_year(con, min_year_reviews=1).rows(named=True)

    assert rows == [
        {"review_year": 2020, "reviews": 3, "mean_rating": 93.0, "top_share": 1.0},
        {
            "review_year": 2021,
            "reviews": 3,
            "mean_rating": 91.0,
            "top_share": pytest.approx(1 / 3),
        },
    ]


def test_rating_by_year_leaves_out_small_years(
    con: duckdb.DuckDBPyConnection,
) -> None:
    assert rating_by_year(con, min_year_reviews=4).is_empty()


def test_best_value(con: duckdb.DuckDBPyConnection) -> None:
    # a (7.35) then b (40.0); d has no price and e is a pod.
    frame = best_value(con)

    assert frame.select("review_year", "rating", "price_per_100g_real").rows() == [
        (2020, 93, 7.35),
        (2021, 95, 40.0),
    ]
    assert best_value(con, min_rating=94)["rating"].to_list() == [95]
    assert best_value(con, years=1)["review_year"].to_list() == [2021]


def test_price_by_rating(con: duckdb.DuckDBPyConnection) -> None:
    frame = price_by_rating(con, min_priced=1)

    assert frame["rating"].to_list() == [88, 90, 93, 95]
    assert frame["median_price"].to_list() == [12.0, 2000.0, 7.35, 40.0]
    assert frame["priced"].to_list() == [1, 1, 1, 1]
    assert price_by_rating(con, min_priced=2).is_empty()


def test_roast_values(con: duckdb.DuckDBPyConnection) -> None:
    frame = roast_values(con)

    assert frame.height == 5  # d has no roast level
    light = frame.filter(pl.col("roast_level") == "Light")
    assert light["agtron_ground"].to_list() == [None]  # f's reading is suspect
    assert frame.filter(pl.col("roast_level") == "Dark")["rating"].to_list() == [90]
    assert set(frame["roast_level"]) <= set(ROAST_LEVELS)


def test_roaster_standouts(con: duckdb.DuckDBPyConnection) -> None:
    # Points above the year's average: a 0, d 0, e 0 (2020: 93); b +4,
    # c -1, f -3 (2021: 91).
    rows = roaster_standouts(con, min_reviews=1).rows(named=True)

    assert [r["roaster"] for r in rows] == ["A Roaster", "B Roaster", "C Roaster"]
    assert [r["above_year"] for r in rows] == pytest.approx([2.0, -1 / 3, -3.0])
    assert rows[0]["median_rating"] == 94.0
    assert rows[1]["top_share"] == pytest.approx(2 / 3)
    assert roaster_standouts(con, min_reviews=2)["roaster"].to_list() == [
        "A Roaster",
        "B Roaster",
    ]


def test_roaster_countries_by_year(con: duckdb.DuckDBPyConnection) -> None:
    frame = roaster_countries_by_year(con, top=1)

    assert frame.sort("review_year", "roaster_country").rows() == [
        (2020, "United States", 3),
        (2021, "Elsewhere", 1),
        (2021, "United States", 2),
    ]


def test_origin_map(con: duckdb.DuckDBPyConnection) -> None:
    rows = {r["origin_country"]: r for r in origin_map(con).rows(named=True)}

    assert set(rows) == {"Ethiopia", "Kenya", "Colombia"}
    assert rows["Ethiopia"]["iso3"] == "ETH"
    assert rows["Ethiopia"]["reviews"] == 2
    assert rows["Ethiopia"]["median_rating"] == 90.5
    assert rows["Ethiopia"]["median_price_per_100g"] == pytest.approx(9.675)


def test_keyword_rating_lift(con: duckdb.DuckDBPyConnection) -> None:
    # Points above the year's average: a 0, b +4, c -1, f -3.
    frame = keyword_rating_lift(con, "blind_assessment", min_reviews=2)

    assert frame["keyword"].to_list() == [
        "juicy",
        "blood orange",
        "orange",
        "chocolate",
    ]
    assert frame["above_year"].to_list() == pytest.approx([2.0, 1.5, 1.5, 0.0])
    assert frame["reviews"].to_list() == [2, 2, 2, 4]


def test_keyword_rating_lift_highest_and_lowest(
    con: duckdb.DuckDBPyConnection,
) -> None:
    frame = keyword_rating_lift(con, "blind_assessment", min_reviews=2, n=1)

    assert frame["keyword"].to_list() == ["juicy", "chocolate"]


def test_keyword_rating_lift_needs_enough_reviews(
    con: duckdb.DuckDBPyConnection,
) -> None:
    assert keyword_rating_lift(con, "notes", min_reviews=5).is_empty()
    with pytest.raises(ValueError, match="unknown keyword field"):
        keyword_rating_lift(con, "title")


def test_finder_rows(con: duckdb.DuckDBPyConnection) -> None:
    frame = finder_rows(con)

    assert frame.columns == [
        "title",
        "url",
        "roaster",
        "roaster_country",
        "origin_country",
        "roast_level",
        "review_year",
        "rating",
        "price_grams",
        "price_per_100g",
    ]
    assert frame.height == 6
    assert frame["rating"].to_list() == [95, 93, 93, 93, 90, 88]
    assert frame["price_per_100g"].null_count() == 2  # d unpriced, e a pod
    colombia = frame.filter(pl.col("origin_country") == "Colombia")
    assert colombia["price_per_100g"].item() == 2000.0


def test_finder_rows_hold_no_review_text(con: duckdb.DuckDBPyConnection) -> None:
    text = {"blind_assessment", "notes", "bottom_line"}

    assert not text & set(finder_rows(con).columns)
