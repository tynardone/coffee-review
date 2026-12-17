import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="Which coffees cost more, or less, than typical?")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import plotly.graph_objects as go
    import polars as pl
    import statsmodels.api as sm

    from coffee_review.analysis.value_map import extremes, origin_label, value_map
    from coffee_review.dashboard.queries import connect

    return Path, connect, extremes, go, mo, np, origin_label, os, pl, sm, value_map


@app.cell
def _(mo):
    mo.md(r"""
    # Which coffees cost more, or less, than typical?

    Every review gives a rating and, since 2010, usually a price. This
    notebook asks of each coffee on its own (not its roaster): is it dearer
    or cheaper than is typical? Two views:

    1. **Against rating.** Typical for a coffee of this rating, in a bag of
       this size.
    2. **Against origin.** Typical for a coffee from this country, at this
       rating and bag size.

    **Method.** Prices are real US dollars per 100 g (inflation-adjusted to
    one year), so there is no separate adjustment for the year. "Typical" is
    a *median* regression of log price: half of comparable coffees cost more,
    half less, and a handful of extreme prices can't drag the line. Rating
    enters as a curve (rating and its square); bag size as bands (under 30 g for
    sample vials, 30–100 g, 100–200 g, ..., 600 g and over), because the
    robustness checks found that
    neither is a straight line. A coffee's distance from typical is
    `price / typical − 1`: +45% means it costs 45% more than typical.

    Every number in the text is computed from the gold tables. Titles and
    roasters appear; review text never does.
    """)


@app.cell
def _(Path, connect, os, value_map):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    value = value_map(_con)
    _countries = _con.sql("select slug, roaster_country from reviews").pl()
    _con.close()
    coffees = value.coffees.join(_countries, on="slug", how="left")
    return coffees, value


@app.cell
def _(mo):
    mo.md(r"""
    ## 1. Why bag size is held fixed

    **Why.** Small bags cost more per gram whatever is in them. If "typical"
    knew only the rating, the dearest coffees would mostly be the smallest
    bags, and the list would be about packaging.

    **Method.** Fit the median line on rating alone, take the 100 coffees
    furthest above and below it, and compare their bag sizes with all
    coffees'.
    """)


@app.cell
def _(coffees, mo, np, pl, sm):
    _rating = coffees["rating"].to_numpy()
    _x = _rating - _rating.mean()
    _design = np.column_stack([np.ones_like(_x), _x, _x**2])
    _log_price = np.log(coffees["price"].to_numpy())
    _fit = sm.QuantReg(_log_price, _design).fit(q=0.5, max_iter=5000)
    _naive = coffees.with_columns(gap=pl.Series(_log_price - _design @ _fit.params))
    _dear = _naive.sort("gap", descending=True).head(100)
    _cheap = _naive.sort("gap").head(100)

    def _small(frame: pl.DataFrame) -> float:
        return float((frame["grams"] < 150).mean())

    def _large(frame: pl.DataFrame) -> float:
        return float((frame["grams"] >= 450).mean())

    mo.md(f"""
    **Result.** Judged on rating alone, {_small(_dear):.0%} of the 100
    dearest coffees come in bags under 150 g, against {_small(coffees):.0%}
    of all coffees. Of the 100 cheapest, {_small(_cheap):.0%} are under
    150 g and {_large(_cheap):.0%} come in bags of 450 g or more (all
    coffees: {_large(coffees):.0%}). So both views below compare each coffee
    with coffees in the same bag-size band.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 2. The typical price at each rating

    **Why.** Before the lists, the line they're measured from.

    **Method.** The rating view's median line, drawn for the commonest bag
    band. Every coffee is a dot; the y axis is logarithmic, so equal
    distances are equal percentages.
    """)


@app.cell
def _(coffees, go, value):
    _figure = go.Figure()
    _figure.add_trace(
        go.Scattergl(
            x=coffees["rating"],
            y=coffees["price"],
            mode="markers",
            marker={"size": 4, "opacity": 0.35},
            name="Coffees",
        )
    )
    _figure.add_trace(
        go.Scatter(
            x=value.line["rating"],
            y=value.line["typical"],
            mode="lines",
            name=f"Typical, {value.band} bag",
        )
    )
    _figure.update_layout(
        template="plotly_white",
        xaxis_title="Rating",
        yaxis_title="Real price per 100 g (US$)",
        yaxis_type="log",
    )
    _figure


@app.cell
def _(mo, value):
    def _at(rating: int) -> float:
        _row = value.line.filter(value.line["rating"] == rating)
        return float(_row["typical"][0])

    mo.md(f"""
    **Result.** For a {value.band} bag, the typical price is
    ${_at(88):.2f} per 100 g at 88 points, ${_at(92):.2f} at 92 and
    ${_at(96):.2f} at 96: {_at(96) / _at(88) - 1:+.0%} from 88 to 96.
    Four points from 88 to 92 add {_at(92) / _at(88) - 1:+.0%}; four from
    92 to 96 add {_at(96) / _at(92) - 1:+.0%}. {"The line steepens at the top" if _at(96) / _at(92) > _at(92) / _at(88) else "The line flattens at the top"},
    which is why rating enters as a curve.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 3. Dearer and cheaper than typical for their rating

    **Method.** The ten coffees furthest above and below the rating view's
    typical price, each against coffees of its own rating and bag size.
    """)


@app.cell
def _(coffees, extremes, pl):
    _shown = (
        "title",
        "roaster",
        "year",
        "origin",
        "rating",
        pl.col("grams").round(0),
        pl.col("price").round(2),
        pl.col("typical_rating").round(2).alias("typical"),
        pl.col("vs_rating").round(2).alias("vs typical"),
    )
    rating_above, rating_below = extremes(coffees, "vs_rating", 10)
    rating_above.select(_shown), rating_below.select(_shown)
    return rating_above, rating_below


@app.cell
def _(coffees, mo, pl, rating_above, rating_below):
    _top = rating_above.row(0, named=True)
    _bottom = rating_below.row(0, named=True)
    _geisha = rating_above.filter(pl.col("title").str.contains("(?i)geisha|gesha")).height
    _civet = rating_above.filter(pl.col("title").str.contains("(?i)civet")).height
    _nitro = coffees.filter(
        pl.col("title").str.contains("(?i)nitro") & (pl.col("price") < 3)
    ).height
    _cheapest = coffees.sort("vs_rating").head(100)
    _taiwan_cheap = float((_cheapest["roaster_country"] == "Taiwan").mean())
    _taiwan_all = float((coffees["roaster_country"] == "Taiwan").mean())
    mo.md(f"""
    **Result.** The dearest for its rating is {_top["title"]} ({_top["roaster"]},
    {_top["year"]}): ${_top["price"]:.0f} per 100 g, {_top["vs_rating"]:+.0%}
    against typical. {_geisha} of the ten are Geishas and {_civet} are civet
    coffees; these are rarities whose price is about scarcity more than
    the cup.

    The cheapest for its rating is {_bottom["title"]}
    ({_bottom["vs_rating"]:+.0%}). The cheap end mixes three kinds of coffee:

    - Instant coffee, which really is cheap per gram.
    - Prices that read oddly. {_nitro} nitro cold brews cost under $3 per
      "100 g": they were priced per 12 oz can, and the pipeline reads
      "12 ounces" as beans. They are on the backlog to fix.
    - Coffees from Taiwanese roasters: {_taiwan_cheap:.0%} of the 100
      cheapest for their rating, against {_taiwan_all:.0%} of all coffees.
      Their prices as written are low for their rating.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 4. Dearer and cheaper than typical for their origin

    **Why.** Some origins are dear across the board (Hawaii, Panama, Yemen).
    Against rating alone, every Kona looks expensive; against its own
    origin, the question becomes "is this Kona dear *for a Kona*?"

    **Method.** The same median model with an origin term. Origins with
    fewer than 30 priced reviews are pooled as "Other (pooled)", and a coffee
    there is compared with that pool, not with its own country.
    """)


@app.cell
def _(coffees, extremes, origin_label, pl):
    _shown = (
        "title",
        "roaster",
        "year",
        pl.col("origin").map_elements(origin_label, return_dtype=pl.String),
        "rating",
        pl.col("grams").round(0),
        pl.col("price").round(2),
        pl.col("typical_origin").round(2).alias("typical"),
        pl.col("vs_origin").round(2).alias("vs typical"),
    )
    origin_above, origin_below = extremes(coffees, "vs_origin", 10)
    origin_above.select(_shown), origin_below.select(_shown)
    return origin_above, origin_below


@app.cell
def _(coffees, mo, origin_above, origin_below, origin_label, pl, rating_above):
    _top = origin_above.row(0, named=True)
    _bottom = origin_below.row(0, named=True)
    _shared = len(set(origin_above["slug"]) & set(rating_above["slug"]))
    _panama = coffees.filter(pl.col("origin") == "Panama")
    _geisha = float(_panama["title"].str.contains("(?i)geisha|gesha").mean())
    _cheap_panama = origin_below.filter(pl.col("origin") == "Panama").height
    mo.md(f"""
    **Result.** The dearest for its origin is {_top["title"]}
    ({origin_label(_top["origin"])}, {_top["vs_origin"]:+.0%}). {_shared} of
    the ten are also in the rating view's ten: extreme prices are extreme
    either way. The difference shows lower down and at the cheap end, where
    {_bottom["title"]} ({origin_label(_bottom["origin"])}) is
    {_bottom["vs_origin"]:+.0%} against coffees from its origin.
    {_cheap_panama} of the ten cheapest for their origin are Panamas: against
    other Panamas, {_geisha:.0%} of which are Geishas by their title, a
    Panama that isn't a Geisha looks cheap.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 5. How far coffees stray from typical

    **Why.** The lists are the tails. How wide is the middle?

    **Method.** The share of coffees within 25% of typical, and beyond 50%
    either way, in each view.
    """)


@app.cell
def _(coffees, mo, pl):
    def _shares(column: str) -> tuple[float, float, float]:
        _vs = coffees[column]
        return (
            float((_vs.abs() <= 0.25).mean()),
            float((_vs > 0.5).mean()),
            float((_vs < -0.5 / 1.5).mean()),
        )

    _r = _shares("vs_rating")
    _o = _shares("vs_origin")
    _wide = coffees.select(
        (pl.col("vs_rating").abs() - pl.col("vs_origin").abs()).median()
    ).item()
    mo.md(f"""
    **Result.** Against rating, {_r[0]:.0%} of coffees are within 25% of
    typical; {_r[1]:.0%} cost more than 1.5 times typical and {_r[2]:.0%}
    less than two thirds of it. Against origin, the middle is
    {"wider" if _o[0] > _r[0] else "narrower"}: {_o[0]:.0%} within 25%,
    {_o[1]:.0%} above 1.5 times, {_o[2]:.0%} below two thirds. Knowing the
    origin {"narrows" if _wide > 0 else "barely narrows"} the spread.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 6. Which origins sit above their rating's typical price

    **Why.** The step from view 1 to view 2: how much of "dear for its
    rating" is just where the coffee is from?

    **Method.** The median distance from the rating view's typical price,
    for each origin with at least 30 priced coffees.
    """)


@app.cell
def _(coffees, pl):
    by_origin = (
        coffees.group_by("origin")
        .agg(pl.len().alias("coffees"), pl.col("vs_rating").median().alias("median vs typical"))
        .filter(pl.col("coffees") >= 30)
        .sort("median vs typical", descending=True)
    )
    by_origin
    return (by_origin,)


@app.cell
def _(by_origin, mo, origin_label):
    _top = by_origin.row(0, named=True)
    _bottom = by_origin.row(-1, named=True)
    mo.md(f"""
    **Result.** The typical {origin_label(_top["origin"])} coffee costs
    {_top["median vs typical"]:+.0%} against typical for its rating and bag;
    the typical {origin_label(_bottom["origin"])} coffee
    {_bottom["median vs typical"]:+.0%}. That's the gap the origin view takes
    out: in it, a coffee is only dear if it's dear for where it comes from.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 7. What this can't say

    - **One reviewer's selection.** These are coffees Coffee Review chose to
      review, not the market.
    - **List price at review time,** converted to US dollars and inflation-
      adjusted. A Taiwanese roaster's price is what it charged at home, not
      what a US buyer would pay.
    - **Typical isn't fair.** A coffee far above typical may be rare, or an
      auction lot, or simply dear; the model only knows rating, bag size and
      origin.
    - **Some prices are wrong.** Nitro cans read as bags are the known case;
      an extreme price is worth checking before quoting.
    - **Pooled origins** are compared with each other, not with their own
      country.
    """)


if __name__ == "__main__":
    app.run()
