import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="How much do the price findings depend on the model?")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import polars as pl
    import plotly.express as px

    from coffee_review.analysis.flavour import load_tasting_keywords
    from coffee_review.analysis.price_robustness import (
        PACK_EDGES,
        WATCHED,
        curvature,
        heldout_r2_ridge,
        median_regression_check,
        origin_seller_jackknife,
        pack_bins,
        robustness_table,
        slope_at,
    )
    from coffee_review.analysis.price_stats import (
        heldout_r2,
        keyword_indicators,
        metric_premiums,
    )
    from coffee_review.analysis.price_trend import (
        FIRST_YEAR,
        interval_reading,
        load_priced,
        model_table,
    )
    from coffee_review.dashboard.queries import connect

    return (
        FIRST_YEAR,
        PACK_EDGES,
        Path,
        WATCHED,
        connect,
        curvature,
        heldout_r2,
        heldout_r2_ridge,
        interval_reading,
        keyword_indicators,
        load_priced,
        load_tasting_keywords,
        median_regression_check,
        metric_premiums,
        mo,
        model_table,
        origin_seller_jackknife,
        os,
        pack_bins,
        pl,
        px,
        robustness_table,
        slope_at,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # How much do the price findings depend on the model?

    The price analyses (`price_over_time.py` and `price_statistics.py`) rest
    on one regression, the base model: log real price per 100 g on year,
    origin, roaster country, pack size, variety and process, roast and
    rating, with errors clustered by roaster. Every finding is a number from
    that model, so every finding inherits its choices.

    This notebook changes those choices one at a time and asks whether the
    findings survive:

    - **What is held fixed.** Is rating a fair thing to hold fixed? What if
      prices are compared only within each roaster?
    - **Which reviews count.** Without exchange-rate movement, without sample
      packs, without the biggest roasters.
    - **The shape of the effects.** The model treats pack size and rating as
      straight lines. Are they?
    - **The tails.** Prices have heavy tails; does a median tell the same story
      as a mean?
    - **The words.** Is "tasting words add nothing" an artefact of overfitting?

    Every number in the text is computed from the gold tables. Only
    aggregates and roaster names appear here: review text never does.
    """)


@app.cell
def _(Path, connect, load_priced, load_tasting_keywords, model_table, os):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    table = model_table(load_priced(_con))
    pairs = load_tasting_keywords(_con)
    _con.close()
    last_year = int(table["year"].max())
    return last_year, pairs, table


@app.cell
def _(mo):
    mo.md(r"""
    ## 1. The headline numbers under each check

    **Why.** A finding that moves a lot when one reasonable choice changes is
    a finding about the choice, not about coffee.

    **Method.** `robustness_table` refits the base model under each check and
    reports the headline numbers again: the last year's like-for-like price
    index (the first year = 100, with its 95% interval), Geisha's premium,
    and the premiums of the four dearest origins. The checks:

    - *Rating not held fixed*: the model without the rating control.
    - *Within roaster*: a dummy per roaster, so each comparison is between
      coffees from the same roaster.
    - *US-dollar prices only*: no price converted from another currency, so
      exchange rates can't move a price.
    - *Sample packs dropped*: no packs under 100 g.
    - *Without* each of the three roasters with the most reviews.
    """)


@app.cell
def _(WATCHED, robustness_table, table):
    checks = robustness_table(table)
    checks_shown = checks.select(
        "check",
        "reviews",
        "index",
        "low",
        "high",
        "geisha",
        *WATCHED,
    )
    checks_shown
    return (checks,)


@app.cell
def _(FIRST_YEAR, checks, interval_reading, last_year, mo, pl, px):
    _readings = [
        interval_reading(r["low"], r["high"]) for r in checks.iter_rows(named=True)
    ]
    _words = {"below": "cheaper", "includes": "no clear change", "above": "dearer"}
    _counts = {w: _readings.count(k) for k, w in _words.items()}
    _published = checks.row(0, named=True)
    _figure = px.scatter(
        checks.with_columns(
            minus=pl.col("index") - pl.col("low"), plus=pl.col("high") - pl.col("index")
        ),
        x="index",
        y="check",
        error_x="plus",
        error_x_minus="minus",
        labels={"index": f"{last_year} index, like for like ({FIRST_YEAR} = 100)", "check": ""},
        template="plotly_white",
    )
    _figure.add_vline(x=100, line_dash="dot")
    _summary = ", ".join(f"{n} {w}" for w, n in _counts.items() if n)
    mo.vstack(
        [
            _figure,
            mo.md(f"""
    **What it shows.** Across the {checks.height} checks, the {last_year}
    index runs from {checks["index"].min():.0f} to {checks["index"].max():.0f}
    (published: {_published["index"]:.0f}). Read against 100, the checks say:
    {_summary}. No check shows a clear *rise*, so "the rise in the median is
    in which coffees were reviewed" holds whatever the choice. Whether like
    for like prices are flat or slightly lower depends on the choice: the
    published interval ends at {_published["high"]:.1f}, close to 100.

    Geisha's premium runs from {checks["geisha"].min():+.0%} to
    {checks["geisha"].max():+.0%}: it survives every check.
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 2. Is rating a fair thing to hold fixed?

    **Why.** Holding a variable fixed is right when it is a feature of the
    coffee that also drives price. It is wrong when it is a result of
    something else we care about. Ratings rose a lot over the years. If the
    coffee got better, holding rating fixed rightly compares like with like.
    If reviewers simply grew more generous, holding it fixed removes part of
    a real price change, and the index comes out too low.
    """)


@app.cell
def _(FIRST_YEAR, checks, last_year, metric_premiums, mo, pl, table):
    _ratings = (
        table.filter(pl.col("year").is_in([FIRST_YEAR, last_year]))
        .group_by("year")
        .agg(pl.col("rating").mean())
        .sort("year")["rating"]
        .to_list()
    )
    _per_point = metric_premiums(table).filter(pl.col("metric") == "rating")["premium"][0]
    _held, _free = checks.row(0, named=True), checks.row(1, named=True)
    _gap = _free["index"] / _held["index"] - 1
    mo.md(f"""
    **What it shows.** The average rating went from {_ratings[0]:.1f} in
    {FIRST_YEAR} to {_ratings[1]:.1f} in {last_year}, a change of
    {_ratings[1] - _ratings[0]:+.1f} points. At {_per_point:+.1%} per point,
    holding rating fixed takes that much quality change out of the index.

    Without the rating control the {last_year} index is
    {_free["index"]:.0f} ({_free["low"]:.0f} to {_free["high"]:.0f}),
    against {_held["index"]:.0f} with it: {_gap:+.0%} apart. Geisha's
    premium goes from {_held["geisha"]:+.0%} to {_free["geisha"]:+.0%},
    because Geishas also rate higher, so part of their premium runs through
    the rating.

    **What it justifies.** Report both. The published index assumes the
    rising ratings are better coffee. Which is right is a separate question
    (are the same roasters' and farms' coffees rated higher over time?) that
    this data could answer.
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 3. Within roaster: Hawaii's premium halves

    **Why.** An origin premium could be a roaster premium in disguise: if
    one dear roaster sells most of an origin, its prices become the origin's.
    Comparing only within roasters removes that.
    """)


@app.cell
def _(checks, mo, origin_seller_jackknife, pl, table):
    _held, _within = checks.row(0, named=True), checks.row(2, named=True)
    hawaii = origin_seller_jackknife(table, "Hawaii")
    _hawaii_rows = table.filter(pl.col("origin") == "Hawaii")
    _top = hawaii["reviews_dropped"].sum()
    _mix = (
        table.filter(
            pl.col("roaster").is_in(_hawaii_rows["roaster"].unique().to_list())
        )
        .group_by("roaster")
        .agg(share=(pl.col("origin") == "Hawaii").mean(), hawaii=(pl.col("origin") == "Hawaii").sum())
    )
    _specialists = _mix.filter(pl.col("share") >= 0.9)
    mo.vstack(
        [
            hawaii,
            mo.md(f"""
    **What it shows.** Within roasters, Hawaii's premium is
    {_within["Hawaii"]:+.0%} against {_held["Hawaii"]:+.0%} as published;
    Taiwan's is {_within["Taiwan"]:+.0%} against {_held["Taiwan"]:+.0%}.
    Panama's barely moves ({_within["Panama"]:+.0%} against
    {_held["Panama"]:+.0%}).

    Hawaii is sold by few roasters: the four biggest sell {_top} of its
    {_hawaii_rows.height} reviews. Dropping each of them in turn (the table)
    moves its premium between {hawaii["premium"].min():+.0%} and
    {hawaii["premium"].max():+.0%}. {_specialists.height} of the
    {_mix.height} roasters selling Hawaiian coffee sell almost nothing else
    (90% or more of their reviews), and they account for
    {_specialists["hawaii"].sum()} of its {_hawaii_rows.height} reviews.
    Within roasters, their coffees can't be compared with any other origin,
    so Hawaii's premium is measured only through the roasters that sell it
    alongside other origins.

    **What it justifies.** Hawaii's premium comes largely from specialist
    roasters. Hawaii is clearly dear, but by how much depends on whether
    its specialist roasters' prices count as Hawaii's{"" if _within["Hawaii"] > 0 else " (and within roasters, it isn't clearly dear at all)"}.
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 4. Exchange rates and sample packs

    **Why.** Prices in another currency are converted at the review day's
    rate, then adjusted for US inflation, so a currency swing looks like a
    price change. And packs under 100 g are rare and very dear per gram.
    """)


@app.cell
def _(checks, last_year, mo, pl, table):
    _held = checks.row(0, named=True)
    _usd = checks.filter(pl.col("check") == "US-dollar prices only").row(0, named=True)
    _samples = checks.filter(pl.col("check") == "Sample packs dropped").row(0, named=True)
    _taiwan_usd = table.filter(
        (pl.col("origin") == "Taiwan") & (pl.col("price_currency") == "USD")
    ).height
    _taiwan = table.filter(pl.col("origin") == "Taiwan").height
    mo.md(f"""
    **What it shows.** With US-dollar prices only ({_usd["reviews"]:,} of
    {_held["reviews"]:,} reviews), the {last_year} index is
    {_usd["index"]:.0f} ({_usd["low"]:.0f} to {_usd["high"]:.0f}). The
    origin premiums move by a few points, except Taiwan's
    ({_usd["Taiwan"]:+.0%}). That one says nothing about exchange rates:
    only {_taiwan_usd} of the {_taiwan} Taiwan-origin coffees are priced in
    US dollars.

    Without the {_held["reviews"] - _samples["reviews"]} sample packs, every
    headline number moves by a few points at most (index {_samples["index"]:.0f},
    Geisha {_samples["geisha"]:+.0%}).
    """)
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 5. Pack size isn't a straight line

    **Why.** The base model says each doubling of the pack changes the price
    per 100 g by the same percentage. If the real effect is a curve, that
    single number misleads at both ends.

    **Method.** Two checks. `curvature` adds the squared pack size to the
    model: zero means a straight line fits. `pack_bins` replaces the pack
    controls with a dummy per size band, so the effect can take any shape,
    each band against the commonest one.
    """)


@app.cell
def _(PACK_EDGES, curvature, metric_premiums, mo, pack_bins, pl, px, table):
    bins = pack_bins(table, PACK_EDGES)
    _curve = curvature(table, "log_grams")
    _doubling = metric_premiums(table).filter(pl.col("metric") == "doubling pack size")[
        "premium"
    ][0]
    _reference = bins.filter(pl.col("reference")).row(0, named=True)
    _rest = bins.filter(~pl.col("reference"))
    _clear = _rest.filter((pl.col("low") > 0) | (pl.col("high") < 0))
    _figure = px.scatter(
        bins.with_columns(
            minus=pl.col("premium") - pl.col("low"), plus=pl.col("high") - pl.col("premium")
        ),
        x="bin",
        y="premium",
        error_y="plus",
        error_y_minus="minus",
        hover_data=["reviews"],
        log_y=False,
        labels={"bin": "Pack size", "premium": f"Price per 100 g against {_reference['bin']}"},
        template="plotly_white",
    )
    _figure.update_yaxes(tickformat="+.0%")
    import math as _math

    def _middle(label):
        _numbers = [float(n) for n in __import__("re").findall(r"\d+", label)]
        return _math.sqrt(_numbers[0] * _numbers[1]) if len(_numbers) == 2 else None

    _ref_mid = _middle(_reference["bin"])
    _line = [
        (r["bin"], r["premium"], (_middle(r["bin"]) / _ref_mid) ** _math.log2(1 + _doubling) - 1)
        for r in _rest.iter_rows(named=True)
        if _middle(r["bin"]) and _ref_mid
    ]
    mo.vstack(
        [
            _figure,
            bins,
            mo.md(f"""
    **What it shows.** The squared term is {_curve["estimate"]:+.3f}
    ({_curve["low"]:+.3f} to {_curve["high"]:+.3f}, p = {_curve["p"]:.1g}):
    {"clearly not zero" if _curve["low"] > 0 or _curve["high"] < 0 else "not clearly different from zero"}.
    Read through the bands, against {_reference["bin"]} bags
    ({_reference["reviews"]:,} reviews): {
        "; ".join(f"{r['bin']} {r['premium']:+.0%} ({r['reviews']:,} reviews)" for r in _rest.iter_rows(named=True))
    }. {_clear.height} of {_rest.height} bands differ clearly.

    So the effect is a curve. The published "doubling the pack:
    {_doubling:+.0%}" is a straight line through it. Taken at each band's
    middle, that line predicts {
        "; ".join(f"{b} {line:+.0%} (measured {measured:+.0%})" for b, measured, line in _line)
    }.
    """),
        ]
    )
    return (bins,)


@app.cell
def _(mo):
    mo.md(r"""
    ## 6. Each rating point is worth more at the top

    **Why.** The published "+5% per rating point" is a straight line too.
    """)


@app.cell
def _(curvature, mo, slope_at, table):
    _curve = curvature(table, "rating")
    slopes = slope_at(table, "rating", (88.0, 91.0, 94.0, 96.0))
    _rows = list(slopes.iter_rows(named=True))
    mo.vstack(
        [
            slopes,
            mo.md(f"""
    **What it shows.** The squared rating term is {_curve["estimate"]:+.4f}
    ({_curve["low"]:+.4f} to {_curve["high"]:+.4f}). One more point is worth
    {_rows[0]["premium"]:+.1%} at {_rows[0]["at"]:.0f} and
    {_rows[-1]["premium"]:+.1%} at {_rows[-1]["at"]:.0f}
    ({_rows[0]["low"]:+.1%} to {_rows[0]["high"]:+.1%}, and
    {_rows[-1]["low"]:+.1%} to {_rows[-1]["high"]:+.1%}). {
        "The two intervals overlap, so the curve is gentle: the single published number is a fair summary, slightly low for the best-rated coffees."
        if _rows[0]["high"] >= _rows[-1]["low"]
        else "The two intervals don't overlap: the single published number misleads at the ends."
    }
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 7. Do the extremes drive the findings?

    **Why.** The model's errors have heavy tails: a few coffees cost far more
    than the model expects. A mean (OLS) follows the extremes more than a
    median does, so if the two disagree, the extremes are driving the
    findings.
    """)


@app.cell
def _(median_regression_check, mo, pl, table):
    medians = median_regression_check(
        table, ("geisha", "rating", "log_grams", "sample", "natural", "anaerobic")
    )
    _gap = medians.with_columns(gap=(pl.col("median") - pl.col("ols")).abs())
    _worst = _gap.sort("gap", descending=True).row(0, named=True)
    mo.vstack(
        [
            medians,
            mo.md(f"""
    **What it shows.** On the log scale, the median-regression effects sit
    close to OLS. The largest gap is {_worst["metric"]}
    ({_worst["ols"]:+.3f} against {_worst["median"]:+.3f}). The findings
    describe the typical coffee, not the outliers. One wording point: a
    premium of exp(b) − 1 applies to the typical (geometric-mean) price, not
    to the average price.
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 8. Are the tasting words really useless, or just overfitted?

    **Why.** The published held-out test adds every eligible tasting word to
    the model at once, fitted by plain least squares. With hundreds of extra
    columns, that model can do worse on new roasters simply by overfitting,
    whether or not the words carry information.

    **Method.** `heldout_r2_ridge` repeats the test with ridge regression,
    which shrinks coefficients and chooses how much on the training folds
    alone. If the words carry a signal, ridge should find it.
    """)


@app.cell
def _(heldout_r2, heldout_r2_ridge, keyword_indicators, mo, pairs, table):
    _indicators, _words, _ = keyword_indicators(table, pairs)
    _ols = heldout_r2(table, _indicators)
    _ridge = heldout_r2_ridge(table, _indicators)
    _ols_base, _ols_words = _ols["r2_base"].mean(), _ols["r2_keywords"].mean()
    _ridge_base, _ridge_words = _ridge["r2_base"].mean(), _ridge["r2_keywords"].mean()
    mo.md(f"""
    **What it shows.** With {len(_words)} words, held-out R² by least
    squares goes from {_ols_base:.1%} to {_ols_words:.1%} when the words are
    added; by ridge, from {_ridge_base:.1%} to {_ridge_words:.1%}.
    {"Even fitted carefully, the words don't improve predictions for new roasters." if _ridge_words <= _ridge_base + 0.005 else "Fitted carefully, the words add a little; the published finding should say so."}
    """)
    return


@app.cell
def _(WATCHED, bins, checks, interval_reading, mo, pl):
    _readings = {
        interval_reading(r["low"], r["high"]) for r in checks.iter_rows(named=True)
    }
    # US-dollar prices only leaves Taiwan with a handful of reviews (section 4).
    _comparable = checks.filter(pl.col("check") != "US-dollar prices only")
    _published = checks.row(0, named=True)
    _swing = {o: (_comparable[o].min(), _comparable[o].max()) for o in WATCHED}
    _widest = max(_swing, key=lambda o: _swing[o][1] - _swing[o][0])
    _moves_index = (
        checks.with_columns(gap=(pl.col("index") - _published["index"]).abs())
        .sort("gap", descending=True)
        .row(0, named=True)
    )
    _furthest = _comparable.with_columns(
        gap=(pl.col(_widest) - _published[_widest]).abs()
    ).sort("gap", descending=True).row(0, named=True)
    _big = bins.filter(~pl.col("reference") & (pl.col("bin").str.contains("400")))
    mo.md(f"""
    ## 9. What changes

    - **Prices didn't clearly rise, like for like:**
      {"robust. No check shows a clear rise." if "above" not in _readings else "not robust: some check shows a clear rise."}
      {"Whether they stayed flat or fell a little depends on the choices." if len(_readings) > 1 else ""}
      The check that moves the index most is "{_moves_index["check"]}"
      ({_moves_index["index"]:.0f} against {_published["index"]:.0f}).
    - **Geisha's premium:** between {checks["geisha"].min():+.0%} and
      {checks["geisha"].max():+.0%} across every check.
    - **Origin premiums:** {_widest} moves most, from
      {_swing[_widest][0]:+.0%} to {_swing[_widest][1]:+.0%} across the
      checks (leaving out US-dollar prices only); the furthest from the
      published {_published[_widest]:+.0%} is "{_furthest["check"]}", at
      {_furthest[_widest]:+.0%}.
    - **Pack size and rating are curves.** The single numbers are averages
      over them; the pack-size one fits small bags fairly well and misses
      big ones{f" (400–600 g measured {_big['premium'][0]:+.0%})" if _big.height else ""}.
    - **Tasting words:** see section 8 for the regularised test.
    """)
    return


if __name__ == "__main__":
    app.run()
