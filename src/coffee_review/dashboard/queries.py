"""The dashboard's numbers: one function per chart, over the gold tables.

The Quarto document in ``dashboard/`` only calls these and draws. Every
function takes a read-only DuckDB connection to the gold file and returns
Polars. The rules for honest charts live here:

- prices are ``price_per_100g_real`` (reference-year US dollars per 100 g),
  only where the price was converted and is by weight;
- missing values are dropped per chart, never shown as zero, and the counts
  say how many reviews a figure covers;
- Agtron readings flagged ``agtron_suspect`` are left out;
- ``Multiple`` (blends) and unknown origins aren't countries.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import duckdb
import polars as pl

from coffee_review.transforms.lookup_tables import load_country_codes

if TYPE_CHECKING:
    from datetime import date
    from pathlib import Path

SCORES = (
    "rating",
    "aroma",
    "acidity",
    "body",
    "flavor",
    "aftertaste",
    "with_milk",
    "agtron_whole",
    "agtron_ground",
)
AGTRON = ("agtron_whole", "agtron_ground")
ROAST_LEVELS = ("Light", "Medium-Light", "Medium", "Medium-Dark", "Dark", "Very Dark")
BLEND = "Multiple"

# Thresholds the charts use; captions read these rather than repeat them.
MIN_YEAR_REVIEWS = 50  # a year with fewer reviews isn't charted on its own
TOP_RATING = 93  # "rated 93 or higher"
BEST_VALUE_YEARS = 5  # best value looks at the latest this many review years
MIN_PRICED_AT_RATING = 20  # a rating needs this many priced reviews to chart
MIN_ROASTER_REVIEWS = 10  # a roaster needs this many reviews to be ranked
MIN_LIFT_REVIEWS = 100  # a keyword needs this many rated reviews to be ranked
PAIR_TOP = 50  # keyword pairs are looked for among this many commonest keywords
PAIR_MIN_BOTH = 20  # and must be found together in at least this many reviews

# Reviews whose price can go on a per-100 g chart.
PRICED = "price_conversion = 'converted' and price_per_100g_real is not null"
# An origin that's a country (not unknown, not a blend).
PLACED = f"origin_country is not null and origin_country <> '{BLEND}'"

# Ratings rose over the years, so groups are compared on each review's rating
# minus the mean rating of its review year (rated reviews with a year only).
_ABOVE_YEAR = """
    above_year as (
        select
            slug,
            rating - avg(rating) over (partition by review_year) as above
        from reviews
        where rating is not null and review_year is not null
    )
"""


@dataclass(frozen=True)
class Overview:
    """The headline numbers.

    Attributes:
        reviews: Roasted reviews.
        green_reviews: Green-coffee reviews.
        roasters: Roasters with at least one roasted review.
        countries: Origin countries (blends and unknown origins left out).
        first_year: The first review's year.
        last_year: The latest review's year.
        latest_month: The latest review's month.
        reference_year: The year whose dollars prices are in.
    """

    reviews: int
    green_reviews: int
    roasters: int
    countries: int
    first_year: int
    last_year: int
    latest_month: date
    reference_year: int


def connect(path: Path) -> duckdb.DuckDBPyConnection:
    """A read-only connection to the gold DuckDB file."""
    return duckdb.connect(str(path), read_only=True)


def _frame(con: duckdb.DuckDBPyConnection, sql: str) -> pl.DataFrame:
    frame: pl.DataFrame = con.sql(sql).pl()
    return frame


def overview(con: duckdb.DuckDBPyConnection) -> Overview:
    """The headline numbers for the Overview page."""
    row = _frame(
        con,
        f"""
        select
            count(*)::integer as reviews,
            (select count(*) from green_reviews)::integer as green_reviews,
            (select count(*) from roasters)::integer as roasters,
            (count(distinct origin_country) filter (where {PLACED}))::integer
                as countries,
            min(review_year) as first_year,
            max(review_year) as last_year,
            max(review_month) as latest_month,
            max(price_reference_year) as reference_year
        from reviews
        """,
    ).row(0, named=True)
    return Overview(**row)


def reviews_per_year(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Roasted reviews per year: ``review_year, reviews``."""
    return _frame(
        con,
        """
        select review_year, count(*)::integer as reviews
        from reviews
        where review_year is not null
        group by review_year
        order by review_year
        """,
    )


def top_origins(con: duckdb.DuckDBPyConnection, n: int = 15) -> pl.DataFrame:
    """The ``n`` origin countries with the most reviews, with median rating and price.

    Columns: ``origin_country, reviews, median_rating, median_price_per_100g``.
    """
    return _frame(
        con,
        f"""
        select
            origin_country,
            count(*)::integer as reviews,
            median(rating)::double as median_rating,
            (median(price_per_100g_real) filter (where {PRICED}))::double
                as median_price_per_100g
        from reviews
        where {PLACED}
        group by origin_country
        order by reviews desc, origin_country
        limit {int(n)}
        """,
    )


def origin_map(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Every origin country, with its ISO 3166 alpha-3 code for a map.

    Columns: ``origin_country, iso3, reviews, median_rating,
    median_price_per_100g``; ``iso3`` is null for origins with no code
    (Hawaii, Saint Helena). Most reviews first.
    """
    frame = top_origins(con, n=1_000_000)
    codes = load_country_codes()
    return frame.with_columns(
        pl.col("origin_country")
        .replace_strict(codes, default=None, return_dtype=pl.String)
        .alias("iso3")
    ).select(
        "origin_country",
        "iso3",
        "reviews",
        "median_rating",
        "median_price_per_100g",
    )


def unplaced_origins(con: duckdb.DuckDBPyConnection) -> dict[str, int]:
    """How many reviews have no origin country (``unknown``) or a blend's."""
    row = _frame(
        con,
        f"""
        select
            (count(*) filter (where origin_country is null))::integer as unknown,
            (count(*) filter (where origin_country = '{BLEND}'))::integer as blend
        from reviews
        """,
    ).row(0, named=True)
    return {"unknown": row["unknown"], BLEND: row["blend"]}


def top_roasters(con: duckdb.DuckDBPyConnection, n: int = 20) -> pl.DataFrame:
    """The ``n`` roasters with the most reviews.

    Columns: ``roaster, reviews, mean_rating, median_price_per_100g_real``.
    """
    return _frame(
        con,
        f"""
        select roaster, reviews, mean_rating, median_price_per_100g_real
        from roasters
        order by reviews desc, roaster
        limit {int(n)}
        """,
    )


def roaster_standouts(
    con: duckdb.DuckDBPyConnection,
    *,
    min_reviews: int = MIN_ROASTER_REVIEWS,
    n: int = 20,
) -> pl.DataFrame:
    """Roasters whose coffees score most above their review year's average.

    Among roasters with at least ``min_reviews`` rated reviews. Columns:
    ``roaster, reviews, above_year, median_rating, top_share`` (share rated
    ``TOP_RATING`` or higher), highest ``above_year`` first.
    """
    return _frame(
        con,
        f"""
        with {_ABOVE_YEAR}
        select
            r.roaster,
            count(*)::integer as reviews,
            avg(a.above)::double as above_year,
            median(r.rating)::double as median_rating,
            (count(*) filter (where r.rating >= {TOP_RATING}) / count(*))::double
                as top_share
        from reviews r
        join above_year a using (slug)
        group by r.roaster
        having count(*) >= {int(min_reviews)}
        order by above_year desc, r.roaster
        limit {int(n)}
        """,
    )


def roaster_countries_by_year(
    con: duckdb.DuckDBPyConnection, *, top: int = 4
) -> pl.DataFrame:
    """Reviews by year and roaster country.

    The ``top`` roaster countries by review count keep their names; the
    others are ``Elsewhere`` and a missing country is ``Unknown``. Columns:
    ``review_year, roaster_country, reviews``.
    """
    return _frame(
        con,
        f"""
        with ranked as (
            select roaster_country
            from reviews
            where roaster_country is not null
            group by roaster_country
            order by count(*) desc, roaster_country
            limit {int(top)}
        )
        select
            r.review_year,
            case
                when r.roaster_country is null then 'Unknown'
                when r.roaster_country in (select roaster_country from ranked)
                    then r.roaster_country
                else 'Elsewhere'
            end as roaster_country,
            count(*)::integer as reviews
        from reviews r
        where r.review_year is not null
        group by all
        order by r.review_year, roaster_country
        """,
    )


def finder_rows(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Every roasted review for the coffee finder: names, scores and prices only.

    This is embedded whole in the public page, so it never holds review
    text. Columns: ``title, url, roaster, roaster_country, origin_country,
    roast_level, review_year, rating, price_grams, price_per_100g``
    (``price_per_100g`` rounded to cents, null unless the price is on the
    per-100 g scale). Highest rating first, then newest, then title.
    """
    return _frame(
        con,
        f"""
        select
            title,
            url,
            roaster,
            roaster_country,
            origin_country,
            roast_level,
            review_year,
            rating,
            price_grams,
            case when {PRICED} then round(price_per_100g_real, 2) end::double
                as price_per_100g
        from reviews
        order by rating desc nulls last, review_year desc, title, slug
        """,
    )


def most_expensive(con: duckdb.DuckDBPyConnection, n: int = 25) -> pl.DataFrame:
    """The ``n`` dearest coffees per 100 g, ranked raw (small samples included).

    Columns: ``title, roaster, review_year, price_grams, price_per_100g_real,
    url``. The pack size is there because 20 g samples top the list.
    """
    return _frame(
        con,
        f"""
        select title, roaster, review_year, price_grams, price_per_100g_real, url
        from reviews
        where {PRICED}
        order by price_per_100g_real desc, slug
        limit {int(n)}
        """,
    )


def median_price_by_year(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Median price per 100 g by year.

    Columns: ``review_year, median_price_per_100g, reviews``.
    """
    return _frame(
        con,
        f"""
        select
            review_year,
            median(price_per_100g_real)::double as median_price_per_100g,
            count(*)::integer as reviews
        from reviews
        where {PRICED}
        group by review_year
        order by review_year
        """,
    )


def rating_by_year(
    con: duckdb.DuckDBPyConnection, *, min_year_reviews: int = MIN_YEAR_REVIEWS
) -> pl.DataFrame:
    """Average rating, and the share rated ``TOP_RATING`` or higher, by year.

    Returns ``review_year, reviews, mean_rating, top_share``: ``reviews``
    counts the year's rated reviews. Years with fewer than
    ``min_year_reviews`` of them are left out.
    """
    return _frame(
        con,
        f"""
        select
            review_year,
            count(*)::integer as reviews,
            avg(rating)::double as mean_rating,
            (count(*) filter (where rating >= {TOP_RATING}) / count(*))::double
                as top_share
        from reviews
        where rating is not null and review_year is not null
        group by review_year
        having count(*) >= {int(min_year_reviews)}
        order by review_year
        """,
    )


def best_value(
    con: duckdb.DuckDBPyConnection,
    *,
    min_rating: int = TOP_RATING,
    years: int = BEST_VALUE_YEARS,
    n: int = 25,
) -> pl.DataFrame:
    """The cheapest coffees per 100 g rated ``min_rating`` or higher, lately.

    Only the latest ``years`` review years: older coffees aren't for sale.
    Columns: ``title, roaster, review_year, rating, price_grams,
    price_per_100g_real, url``, cheapest first.
    """
    return _frame(
        con,
        f"""
        select title, roaster, review_year, rating, price_grams,
            price_per_100g_real, url
        from reviews
        where {PRICED}
          and rating >= {int(min_rating)}
          and review_year > (select max(review_year) from reviews) - {int(years)}
        order by price_per_100g_real, slug
        limit {int(n)}
        """,
    )


def price_by_rating(
    con: duckdb.DuckDBPyConnection, *, min_priced: int = MIN_PRICED_AT_RATING
) -> pl.DataFrame:
    """Price per 100 g at each overall rating.

    Returns ``rating, priced, median_price, p25_price, p75_price`` for ratings
    with at least ``min_priced`` priced reviews, lowest rating first.
    """
    return _frame(
        con,
        f"""
        select
            rating,
            count(*)::integer as priced,
            median(price_per_100g_real)::double as median_price,
            quantile_cont(price_per_100g_real, 0.25)::double as p25_price,
            quantile_cont(price_per_100g_real, 0.75)::double as p75_price
        from reviews
        where {PRICED} and rating is not null
        group by rating
        having count(*) >= {int(min_priced)}
        order by rating
        """,
    )


def _score_columns() -> str:
    """Every score, with Agtron readings of suspect rows set to null."""
    return ", ".join(
        f"case when agtron_suspect then null else {name} end::double as {name}"
        if name in AGTRON
        else f"{name}::double as {name}"
        for name in SCORES
    )


def score_values(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Every score value, long: ``score, value`` (nulls and suspect Agtron dropped)."""
    wide = _frame(con, f"select {_score_columns()} from reviews")
    return (
        wide.unpivot(on=list(SCORES), variable_name="score", value_name="value")
        .drop_nulls("value")
        .select("score", "value")
    )


def suspect_agtron_count(con: duckdb.DuckDBPyConnection) -> int:
    """How many reviews' Agtron readings are left out as suspect."""
    [(count,)] = con.sql("select count(*) from reviews where agtron_suspect").fetchall()
    return int(count)


def price_and_scores(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Price per 100 g and every score, for reviews with a price on that scale.

    Columns: ``price_per_100g_real`` then ``SCORES``; scores may be null.
    """
    return _frame(
        con,
        f"select price_per_100g_real, {_score_columns()} from reviews where {PRICED}",
    )


def roast_values(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Rating and ground Agtron of every review with a roast level.

    Columns: ``roast_level, rating, agtron_ground``; ``agtron_ground`` is
    null when missing or suspect, ``rating`` when missing.
    """
    return _frame(
        con,
        """
        select
            roast_level,
            rating::double as rating,
            case when agtron_suspect then null else agtron_ground end::double
                as agtron_ground
        from reviews
        where roast_level is not null
        """,
    )


def correlations(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Spearman correlation of each score with price per 100 g.

    Columns: ``score, spearman, reviews``; ``reviews`` counts the reviews
    with both values, and ``spearman`` is null when there are fewer than two.
    Spearman (ranks) suits ratings that bunch together and skewed prices.
    """
    frame = price_and_scores(con)
    rows = []
    for score in SCORES:
        pairs = frame.select("price_per_100g_real", score).drop_nulls()
        spearman = (
            pairs.select(
                pl.corr("price_per_100g_real", score, method="spearman")
            ).item()
            if pairs.height >= 2
            else None
        )
        rows.append({"score": score, "spearman": spearman, "reviews": pairs.height})
    return pl.DataFrame(
        rows, schema={"score": pl.String, "spearman": pl.Float64, "reviews": pl.Int64}
    )


# --- keywords (the review_keywords table; ``field`` is blind_assessment for the
# tasting note, notes, or bottom_line)


def keyword_share(
    con: duckdb.DuckDBPyConnection, field: str, n: int = 30
) -> pl.DataFrame:
    """The ``n`` commonest keywords in ``field``: ``keyword, reviews, share``.

    ``share`` is of all roasted reviews.
    """
    return _frame(
        con,
        f"""
        select
            keyword,
            count(distinct slug)::integer as reviews,
            count(distinct slug) / (select count(*) from reviews) as share
        from review_keywords
        where field = '{_field(field)}'
        group by keyword
        order by reviews desc, keyword
        limit {int(n)}
        """,
    )


def keywords_covered(con: duckdb.DuckDBPyConnection) -> int:
    """How many reviews have at least one keyword."""
    [(count,)] = con.sql(
        "select count(distinct slug)::integer from review_keywords"
    ).fetchall()
    return int(count)


def keyword_min_reviews(con: duckdb.DuckDBPyConnection) -> int:
    """The fewest reviews any keyword is found in (all fields together)."""
    [(count,)] = con.sql(
        """
        select coalesce(min(reviews), 0)::integer
        from (
            select count(distinct slug) as reviews
            from review_keywords
            group by keyword
        )
        """
    ).fetchall()
    return int(count)


def keyword_share_by_year(
    con: duckdb.DuckDBPyConnection,
    keywords: list[str],
    *,
    min_year_reviews: int = MIN_YEAR_REVIEWS,
) -> pl.DataFrame:
    """Each tasting-note keyword's share of a year's reviews.

    Returns ``year, keyword, reviews, year_reviews, share``: ``year_reviews``
    is how many reviews the year has. Years with fewer than
    ``min_year_reviews`` reviews are left out: one review in 1997 is 100%.
    No keywords give no rows.
    """
    listed = ", ".join(f"'{_quoted(k)}'" for k in keywords) or "null"
    nothing = "" if keywords else "where false"
    return _frame(
        con,
        f"""
        with years as (
            select review_year as year, count(*) as total
            from reviews
            where review_year is not null
            group by review_year
            having count(*) >= {int(min_year_reviews)}
        ),
        words as (select unnest([{listed}]) as keyword)
        select
            y.year,
            w.keyword,
            count(distinct k.slug)::integer as reviews,
            y.total::integer as year_reviews,
            count(distinct k.slug) / y.total as share
        from years y
        cross join words w
        left join reviews r on r.review_year = y.year
        left join review_keywords k
            on k.slug = r.slug
            and k.keyword = w.keyword
            and k.field = 'blind_assessment'
        {nothing}
        group by y.year, w.keyword, y.total
        order by w.keyword, y.year
        """,
    )


def keyword_pairs(
    con: duckdb.DuckDBPyConnection,
    top: int = PAIR_TOP,
    n: int = 20,
    min_both: int = PAIR_MIN_BOTH,
) -> pl.DataFrame:
    """Tasting-note keywords found together more often than chance.

    Among the ``top`` commonest tasting-note keywords, pairs in at least
    ``min_both`` reviews, ranked by lift: how many times more often they
    appear together than if they were unrelated. A phrase is never paired
    with one of its own words (``juicy acidity`` and ``acidity``), and a
    review doesn't count for two words that came from one phrase in it.

    Returns:
        ``keyword_a, keyword_b, both, lift``.
    """
    return _frame(
        con,
        f"""
        with tasting as (
            select distinct slug, keyword
            from review_keywords
            where field = 'blind_assessment'
        ),
        common as (
            select keyword, count(*) as reviews
            from tasting
            group by keyword
            order by reviews desc, keyword
            limit {int(top)}
        ),
        total as (select count(*) as n from reviews),
        phrases as (
            select slug, keyword
            from review_keywords
            where field = 'blind_assessment' and kind = 'phrase'
        )
        select
            a.keyword as keyword_a,
            b.keyword as keyword_b,
            count(*)::integer as "both",
            (count(*) / total.n) / ((ca.reviews / total.n) * (cb.reviews / total.n))
                as lift
        from tasting a
        join tasting b on a.slug = b.slug and a.keyword < b.keyword
        join common ca on ca.keyword = a.keyword
        join common cb on cb.keyword = b.keyword
        cross join total
        where not (' ' || a.keyword || ' ' like '% ' || b.keyword || ' %')
          and not (' ' || b.keyword || ' ' like '% ' || a.keyword || ' %')
          -- Not when one phrase in the review holds both words ("black
          -- cherry" gives black and cherry): that's one mention, not a pair.
          and not exists (
              select 1 from phrases p
              where p.slug = a.slug
                and ' ' || p.keyword || ' ' like '% ' || a.keyword || ' %'
                and ' ' || p.keyword || ' ' like '% ' || b.keyword || ' %'
          )
        group by a.keyword, b.keyword, ca.reviews, cb.reviews, total.n
        having count(*) >= {int(min_both)}
        order by lift desc, "both" desc, keyword_a, keyword_b
        limit {int(n)}
        """,
    )


def keyword_rating_price(
    con: duckdb.DuckDBPyConnection, field: str, n: int = 20
) -> pl.DataFrame:
    """Median rating and price of reviews with and without each common keyword.

    For the ``n`` commonest keywords in ``field``. Prices are converted, per
    100 g, in reference-year dollars; ``priced_*`` say how many reviews each
    median covers (null when none).

    Returns:
        ``keyword, with_reviews, rating_with, rating_without, priced_with,
        price_with, priced_without, price_without``.
    """
    return _frame(
        con,
        f"""
        with common as (
            select keyword, count(distinct slug) as reviews
            from review_keywords
            where field = '{_field(field)}'
            group by keyword
            order by reviews desc, keyword
            limit {int(n)}
        ),
        marked as (
            select
                c.keyword,
                c.reviews,
                r.rating,
                case when {PRICED} then r.price_per_100g_real end as price,
                exists (
                    select 1 from review_keywords k
                    where k.slug = r.slug
                      and k.keyword = c.keyword
                      and k.field = '{_field(field)}'
                ) as has
            from common c
            cross join reviews r
        )
        select
            keyword,
            reviews::integer as with_reviews,
            median(rating) filter (where has)::double as rating_with,
            median(rating) filter (where not has)::double as rating_without,
            count(price) filter (where has)::integer as priced_with,
            median(price) filter (where has)::double as price_with,
            count(price) filter (where not has)::integer as priced_without,
            median(price) filter (where not has)::double as price_without
        from marked
        group by keyword, reviews
        order by reviews desc, keyword
        """,
    )


def keyword_rating_lift(
    con: duckdb.DuckDBPyConnection,
    field: str,
    *,
    min_reviews: int = MIN_LIFT_REVIEWS,
    n: int = 10,
) -> pl.DataFrame:
    """Keywords whose reviews score most above, and most below, their year's average.

    Among keywords in ``field`` found in at least ``min_reviews`` rated
    reviews with a year: the ``n`` highest and the ``n`` lowest (no keyword
    twice). Returns ``keyword, reviews, above_year``, highest first.
    """
    return _frame(
        con,
        f"""
        with {_ABOVE_YEAR},
        found as (
            select distinct slug, keyword
            from review_keywords
            where field = '{_field(field)}'
        ),
        lift as (
            select
                f.keyword,
                count(*)::integer as reviews,
                avg(a.above)::double as above_year
            from found f
            join above_year a using (slug)
            group by f.keyword
            having count(*) >= {int(min_reviews)}
        ),
        ranked as (
            select
                *,
                row_number() over (order by above_year desc, keyword) as high,
                row_number() over (order by above_year, keyword desc) as low
            from lift
        )
        select keyword, reviews, above_year
        from ranked
        where high <= {int(n)} or low <= {int(n)}
        order by above_year desc, keyword
        """,
    )


def _field(field: str) -> str:
    if field not in {"blind_assessment", "notes", "bottom_line"}:
        msg = f"unknown keyword field: {field}"
        raise ValueError(msg)
    return field


def _quoted(text: str) -> str:
    return text.replace("'", "''")
