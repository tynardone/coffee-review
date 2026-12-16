import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="What carries a price premium?")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import plotly.express as px
    import polars as pl

    from coffee_review.analysis.flavour import (
        load_structure_words,
        load_tasting_keywords,
    )
    from coffee_review.analysis.price_stats import (
        FDR,
        MIN_KEYWORD_REVIEWS,
        heldout_r2,
        joint_keyword_premiums,
        keyword_indicators,
        keyword_premiums,
        metric_premiums,
        origin_premiums,
        origin_test,
        solid_keywords,
    )
    from coffee_review.analysis.price_trend import (
        ALL_CONTROLS,
        interval_reading,
        load_priced,
        model_table,
        year_index,
    )
    from coffee_review.dashboard.queries import connect

    return (
        ALL_CONTROLS,
        FDR,
        MIN_KEYWORD_REVIEWS,
        Path,
        connect,
        heldout_r2,
        interval_reading,
        joint_keyword_premiums,
        keyword_indicators,
        keyword_premiums,
        load_priced,
        load_structure_words,
        load_tasting_keywords,
        metric_premiums,
        mo,
        model_table,
        np,
        origin_premiums,
        origin_test,
        os,
        pl,
        px,
        solid_keywords,
        year_index,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # What carries a price premium?

    The price notebook (`price_over_time.py`) asked whether coffee got
    dearer, and found that it did, like for like. This one asks a different
    question: **which origins, which measurable features and which
    tasting-note words go with a higher price**, once everything else is held
    fixed, and by how much.

    Every premium here comes from one model, which we'll call M:

    - **What it predicts:** the log of the inflation-adjusted price per
      100 g.
    - **What it holds fixed:** the year of the review, the origin, the roaster's
      country, pack size and whether it is a sample, the variety and process
      flags (Geisha, anaerobic and so on), roast level and the rating.
    - **Margins of error** allow for coffees from the same roaster being
      priced alike, because they are "clustered by roaster".

    A premium of +20% means coffees with that feature cost 20% more than
    otherwise similar coffees without it. Because we test many premiums at
    once, a few would look real by luck alone. So each family of premiums is
    corrected for that (the Benjamini–Hochberg method), and only what survives
    the correction is called a finding.

    Each section says why we're looking, what the method does, shows the
    evidence, says what it shows, and says what that justifies next. Every
    number in the text is computed from the gold tables. Only aggregates,
    keywords, titles and roaster names appear: review text never does.
    """)
    return


@app.cell
def _(Path, connect, load_priced, load_tasting_keywords, model_table, os):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    priced = load_priced(_con)
    pairs = load_tasting_keywords(_con)
    _con.close()
    table = model_table(priced)
    return pairs, table


@app.cell
def _(ALL_CONTROLS, interval_reading, mo, pl, table, year_index):
    _index = year_index(table, ALL_CONTROLS)
    _last = _index.row(-1, named=True)
    _first = _index.row(0, named=True)
    _median = (
        table.group_by("year")
        .agg(pl.col("log_price").exp().median().alias("median"))
        .sort("year")
    )
    _raw_rise = _median["median"][-1] / _median["median"][0] - 1
    _like_rise = _last["index"] / 100 - 1
    roasters = table["roaster"].n_unique()
    _reading = {
        "above": "So, like for like, coffee did get dearer.",
        "includes": "The interval includes no change at all. Like for like, "
        "there is no clear rise: the rise in the median comes from *which* "
        "coffees were reviewed, not from the same coffee costing more.",
        "below": "Like for like, coffee got slightly cheaper: the rise in the "
        "median comes from *which* coffees were reviewed.",
    }[interval_reading(_last["low"], _last["high"])]

    mo.md(rf"""
    ## 1. The rise, briefly

    **Why we're looking.** Year is in every model below, so it helps to
    recall what it carries.

    **The evidence.** We have {table.height:,} priced reviews from
    {roasters:,} roasters, from {_first["year"]} to {_last["year"]}. The
    median real price per 100 g changed by **{_raw_rise:+.0%}** over that
    time. Like for like, holding all of M's other features fixed, the change
    is **{_like_rise:+.0%}** (95% interval {_last["low"] / 100 - 1:+.1%} to
    {_last["high"] / 100 - 1:+.1%}). {_reading}

    **So next.** The price notebook takes that rise apart. Here, year is
    simply held fixed, so that every premium below is measured within the
    same year.
    """)
    return (roasters,)


@app.cell
def _(mo, origin_test, table):
    wald, wald_df, wald_p = origin_test(table)
    origin_matters = wald_p <= 0.05
    _p_text = "< 0.001" if wald_p < 0.001 else f"= {wald_p:.3f}"

    mo.md(rf"""
    ## 2. Does origin matter at all?

    **Why we're looking.** Before reading any one country's premium, ask
    whether origin as a whole moves price once everything else is held fixed.
    If it doesn't, the single premiums are noise.

    **The method.** A Wald test asks whether all the origin coefficients in M
    are zero together. It uses the roaster-clustered margins of error.

    **What it shows.** The statistic is {wald:,.0f} on {wald_df} degrees of
    freedom, p {_p_text}. {
        "Origin clearly matters to price, like for like."
        if origin_matters
        else "We can't tell origin apart from noise, so the premiums below "
        "are described, not claimed."
    }

    **So next.** Which origins, and by how much.
    """)
    return origin_matters, wald_p


@app.cell
def _(origin_premiums, pl, table):
    origins = origin_premiums(table)
    within = origin_premiums(table, roaster_effects=True)
    _multi = (
        table.group_by("roaster")
        .agg(pl.col("origin").n_unique().alias("n"))
        .filter(pl.col("n") > 1)
        .height
    )
    multi_origin_roasters = _multi
    return multi_origin_roasters, origins, within


@app.cell
def _(FDR, mo, multi_origin_roasters, origin_matters, origins, pl, px, roasters, within):
    _both = origins.select("origin", "premium", "low", "high", "p_adjusted").join(
        within.select(
            "origin",
            pl.col("premium").alias("w_premium"),
            pl.col("p_adjusted").alias("w_p"),
        ),
        on="origin",
    )
    _named = origins.filter(~pl.col("pooled"))
    _found = _named.filter(pl.col("p_adjusted") <= FDR) if origin_matters else _named.head(0)
    _above = _found.filter(pl.col("premium") > 0).sort("premium", descending=True)
    _below = _found.filter(pl.col("premium") < 0).sort("premium")
    _comparable = _both.filter(
        pl.col("premium").is_not_nan() & pl.col("w_premium").is_not_nan()
    )
    _agree = _comparable.filter(
        (pl.col("premium") > 0) == (pl.col("w_premium") > 0)
    ).height
    _lost = ", ".join(
        _both.filter(
            pl.col("origin").is_in(_found["origin"].to_list())
            & ~(pl.col("w_p") <= FDR)
        )["origin"].to_list()
    )
    _top_four = ", ".join(
        f"{r['origin']} ({r['premium']:+.0%})"
        for r in _above.head(4).iter_rows(named=True)
    )
    _cheapest = ", ".join(
        f"{r['origin']} ({r['premium']:+.0%})"
        for r in _below.head(3).iter_rows(named=True)
    )
    _named_below = _named.filter(pl.col("premium") < 0).height

    _chart_rows = pl.concat(
        [
            origins.select("origin", "premium", "low", "high").with_columns(
                version=pl.lit("like for like")
            ),
            within.select("origin", "premium", "low", "high").with_columns(
                version=pl.lit("within roaster")
            ),
        ]
    ).with_columns(
        (pl.col("high") - pl.col("premium")).alias("plus"),
        (pl.col("premium") - pl.col("low")).alias("minus"),
    )
    _order = origins.sort("premium")["origin"].to_list()
    _fig = px.scatter(
        _chart_rows.to_pandas(),
        x="premium",
        y="origin",
        color="version",
        error_x="plus",
        error_x_minus="minus",
        category_orders={"origin": _order[::-1]},
        labels={"premium": "premium over the average origin", "origin": ""},
        height=720,
    )
    _fig.update_xaxes(tickformat="+.0%")
    _fig.add_vline(x=0, line_dash="dot")

    _table = mo.ui.table(
        _both.select(
            "origin",
            pl.col("premium").round(3).alias("like for like"),
            pl.col("low").round(3),
            pl.col("high").round(3),
            pl.col("p_adjusted").round(4),
            pl.col("w_premium").round(3).alias("within roaster"),
            pl.col("w_p").round(4).alias("within p_adjusted"),
        ).sort("like for like", descending=True),
        selection=None,
        page_size=30,
    )

    mo.vstack(
        [
            mo.md(rf"""
    ## 3. Origin premiums

    **Why we're looking.** Origin is the most quoted reason for a coffee's
    price. Here is how much each one is worth once year, rating, variety,
    process, pack and roaster country are held fixed.

    **The method.** Each origin's premium is measured against the *average
    origin*: the plain average of the named countries' effects. `Other`
    (countries with fewer than 30 priced reviews) and `Blend or unknown`
    are pools, not countries, so they are shown but left out of the
    average. An origin counts as a finding when the test in section 2
    rejects and its corrected p-value is at most {FDR:.2f}.

    A second version adds a term for each roaster, so it compares origins
    *within* the same roaster. Only roasters that sell more than one origin
    can tell origins apart that way: {multi_origin_roasters:,} of the
    {roasters:,}.

    **The evidence.**
    """),
            _fig,
            _table,
            mo.md(rf"""
    **What it shows.** {_above.height} named origins carry a premium that
    survives the correction, and {_below.height} carry a discount. The dearest
    are {_top_four or "none"}. The cheapest are {_cheapest or "none"}.

    {_named_below} of the {_named.height} named origins sit below the
    average. {
        "That is less odd than it sounds. A few origins are far dearer than "
        "the rest, and they pull the plain average up."
        if _named_below > _named.height / 2
        else ""
    }

    The within-roaster version agrees in sign for {_agree} of the
    {_comparable.height} origins it can estimate. {
        "When the same roaster sells two origins, the premium "
        + ("stays" if _agree == _both.height else "mostly stays")
        + ". So the premium isn't just dear roasters choosing dear origins."
        if _agree >= 0.8 * _both.height
        else "Within a roaster the order changes a good deal. Part of the "
        "like-for-like premiums is which roasters sell which origins."
    } {
        f"Not every finding survives the within-roaster check, though: "
        f"{_lost} no longer {'clears' if ',' not in _lost else 'clear'} "
        "the correction."
        if _lost
        else "Every origin finding also clears the correction within roasters."
    }

    **So next.** Each premium is measured with everything else held fixed.
    The next section asks how much of each origin's raw premium the other
    features explain, and which ones.
    """),
        ]
    )
    return


@app.cell
def _(FDR, mo, origin_premiums, origins, pl, px, table):
    _steps = {
        "year only": ("origin",),
        "+ rating": ("origin", "rating"),
        "+ pack size": ("origin", "rating", "pack"),
        "+ roaster country, roast": (
            "origin",
            "rating",
            "pack",
            "roaster_country",
            "roast",
        ),
        "+ variety, process": (
            "origin",
            "rating",
            "pack",
            "roaster_country",
            "roast",
            "variety_process",
        ),
    }
    _labels = list(_steps)
    steps = pl.concat(
        [
            origin_premiums(table, controls=_controls)
            .select("origin", "premium")
            .with_columns(step=pl.lit(_label))
            for _label, _controls in _steps.items()
        ]
    )
    _wide = steps.pivot(on="step", index="origin", values="premium")

    _dear = (
        origins.filter(
            ~pl.col("pooled") & (pl.col("p_adjusted") <= FDR) & (pl.col("premium") > 0.25)
        )
        .sort("premium", descending=True)["origin"]
        .to_list()
    )
    _big = (
        table.group_by("origin").len().sort("len", descending=True)["origin"].head(4)
    )
    _shown = _dear + [o for o in _big.to_list() if o not in _dear and o not in ("Blend or unknown", "Other")]

    _grams = table.group_by("origin").agg(
        pl.col("log_grams").exp().median().alias("grams"),
        pl.col("geisha").mean().alias("geisha_share"),
        pl.len().alias("reviews"),
    )
    _overall_grams = table["log_grams"].exp().median()
    _info = _wide.join(_grams, on="origin")
    _row = {r["origin"]: r for r in _info.iter_rows(named=True)}

    _pack_lines = "; ".join(
        f"{o} from {_row[o]['+ rating']:+.0%} to {_row[o]['+ pack size']:+.0%}"
        f" (median pack {_row[o]['grams']:.0f} g)"
        for o in _dear
    )
    def _biggest_step(o: str) -> str:
        _values = [_row[o][_label] for _label in _labels]
        _changes = [abs(b - a) for a, b in zip(_values, _values[1:], strict=False)]
        return _labels[1 + _changes.index(max(_changes))]

    _pack_biggest = [o for o in _dear if _biggest_step(o) == "+ pack size"]
    _variety_drop = (
        _info.filter(pl.col("origin").is_in(_dear))
        .with_columns(
            drop=pl.col("+ roaster country, roast") - pl.col("+ variety, process")
        )
        .sort("drop", descending=True)
    )
    _top_drop = _variety_drop.row(0, named=True) if _variety_drop.height else None
    _others_moved = (
        _variety_drop.filter(pl.col("drop").abs() > 0.15).height - 1
        if _top_drop
        else 0
    )

    _non_geisha = None
    if _top_drop and _top_drop["drop"] > 0.15:
        _ng = origin_premiums(table.filter(pl.col("geisha") == 0)).filter(
            pl.col("origin") == _top_drop["origin"]
        )
        if _ng.height:
            _non_geisha = _ng.row(0, named=True)

    _same_country = (
        table.filter(pl.col("origin").is_in(_dear))
        .group_by("origin")
        .agg((pl.col("roaster_country") == pl.col("origin")).mean().alias("share"))
        .filter(pl.col("share") > 0.8)
    )

    _fig = px.line(
        steps.filter(pl.col("origin").is_in(_shown)).to_pandas(),
        x="step",
        y="premium",
        color="origin",
        markers=True,
        category_orders={"step": _labels},
        labels={"premium": "premium over the average origin", "step": "controls"},
        height=440,
    )
    _fig.update_yaxes(tickformat="+.0%")
    _fig.add_hline(y=0, line_dash="dot")
    _table = mo.ui.table(
        _info.select(
            "origin",
            "reviews",
            *(pl.col(_label).round(3) for _label in _labels),
            pl.col("grams").round(0).alias("median grams"),
            pl.col("geisha_share").round(2).alias("Geisha share"),
        ).sort("+ variety, process", descending=True),
        selection=None,
        page_size=30,
    )

    if _top_drop and _top_drop["drop"] > 0.15:
        _variety_text = (
            f"Variety and process matter most for {_top_drop['origin']}: its "
            f"premium falls from {_top_drop['+ roaster country, roast']:+.0%} to "
            f"{_top_drop['+ variety, process']:+.0%}, and "
            f"{_top_drop['geisha_share']:.0%} of its reviews are Geishas. "
            + (
                "For the other dear origins the step barely moves the premium."
                if _others_moved <= 0
                else f"{_others_moved} other dear origin(s) also move by more "
                "than 15 points."
            )
        )
    else:
        _variety_text = (
            "Adding variety and process barely moves any dear origin's "
            "premium: their prices don't come from Geishas or experimental "
            "processing."
        )
    if _non_geisha:
        _excludes = _non_geisha["low"] > 0 or _non_geisha["high"] < 0
        _variety_text += (
            f" Even with the Geisha flag held fixed, {_top_drop['origin']} stays "
            f"{_top_drop['+ variety, process']:+.0%}, which means its Geishas "
            f"cost more than Geishas from elsewhere. Leave the Geishas out "
            f"altogether, and its {_non_geisha['reviews']} other coffees are "
            f"{_non_geisha['premium']:+.0%} ({_non_geisha['low']:+.0%} to "
            f"{_non_geisha['high']:+.0%}): "
            + (
                "still clearly dearer than average."
                if _excludes and _non_geisha["premium"] > 0
                else "not clearly different from average. Its premium is "
                "really a premium for its Geishas."
            )
        )
    _confounded = ", ".join(_same_country["origin"].to_list())

    mo.vstack(
        [
            mo.md(r"""
    ## 4. What's behind the origin premiums?

    **Why we're looking.** An origin's raw price gap mixes the origin with
    everything that comes with it: the scores it gets, the bag sizes it is
    sold in, the roasters who sell it, and the varieties and processes it is
    grown with. Adding the controls one group at a time shows which of them
    explain each premium.

    **The method.** The same origin premiums as section 3, refitted five
    times with more controls each time. Year is always held fixed. The last
    step is the full model M, so its numbers are section 3's.
    """),
            _fig,
            _table,
            mo.md(rf"""
    **What it shows.** {
        (
            "Pack size is the biggest single step for every dear origin. "
            if len(_pack_biggest) == len(_dear)
            else f"Pack size is the biggest single step for "
            f"{len(_pack_biggest)} of the {len(_dear)} dear origins. "
        )
        + "Adding it moves each premium like this: "
        + _pack_lines
        + f". The median pack overall is {_overall_grams:.0f} g, and small "
        "bags cost more per gram."
        if _dear
        else "No origin carries a large premium, so there is little to "
        "explain."
    }

    {_variety_text}

    {
        f"Almost all coffees from {_confounded} are roasted there too, so for "
        "them origin and roaster country can't be told apart."
        if _confounded
        else ""
    }

    **So next.** Origin is one feature among several. The other features in
    M have prices too.
    """),
        ]
    )
    return


@app.cell
def _(FDR, metric_premiums, mo, pl, px, table):
    metrics = metric_premiums(table)
    _reference_roast = table["roast"].mode().sort()[0]
    _reference_country = table["roaster_country"].mode().sort()[0]

    def _label(name: str) -> str:
        if name == "rating":
            return "one rating point"
        if name.startswith("roast="):
            return f"{name.removeprefix('roast=')} roast (vs {_reference_roast})"
        if name.startswith("roaster_country="):
            _country = name.removeprefix("roaster_country=")
            return f"roaster in {_country} (vs {_reference_country})"
        if name == "sample":
            return "sample-size pack"
        if name == "doubling pack size":
            return name
        return name.replace("_", " ")

    metrics_shown = metrics.with_columns(
        label=pl.col("metric").map_elements(_label, return_dtype=pl.String),
        finding=pl.col("p_adjusted") <= FDR,
    ).sort("premium")
    _row = {r["metric"]: r for r in metrics.iter_rows(named=True)}
    _rating = _row["rating"]
    _double = _row["doubling pack size"]
    _found = metrics_shown.filter("finding")
    _fig = px.scatter(
        metrics_shown.with_columns(
            (pl.col("high") - pl.col("premium")).alias("plus"),
            (pl.col("premium") - pl.col("low")).alias("minus"),
        ).to_pandas(),
        x="premium",
        y="label",
        color="finding",
        error_x="plus",
        error_x_minus="minus",
        labels={"premium": "premium, like for like", "label": ""},
        height=520,
    )
    _fig.update_xaxes(tickformat="+.0%")
    _fig.add_vline(x=0, line_dash="dot")
    _table = mo.ui.table(
        metrics_shown.select(
            "label",
            pl.col("premium").round(3),
            pl.col("low").round(3),
            pl.col("high").round(3),
            pl.col("p_adjusted").round(4),
            "finding",
        ).sort("premium", descending=True),
        selection=None,
        page_size=20,
    )
    _rest = ", ".join(
        f"{r['label']} ({r['premium']:+.0%})"
        for r in _found.filter(
            ~pl.col("metric").is_in(["rating", "doubling pack size"])
        ).iter_rows(named=True)
    )

    mo.vstack(
        [
            mo.md(rf"""
    ## 5. What the other features are worth

    **Why we're looking.** M already holds a price for each feature. Read
    together, they say what a buyer pays for.

    **The method.** The same model as section 3, read off feature by
    feature. Pack size is shown as the change in price per 100 g when the
    pack doubles. The {metrics.height} features are corrected as one family.
    """),
            _fig,
            _table,
            mo.md(rf"""
    **What it shows.** One more rating point goes with
    **{_rating["premium"]:+.1%}** per 100 g ({_rating["low"]:+.1%} to
    {_rating["high"]:+.1%}). Doubling the pack changes the price per 100 g
    by {_double["premium"]:+.0%}: {
        "bigger bags are cheaper by the gram"
        if _double["high"] < 0
        else "bigger bags are dearer by the gram"
        if _double["low"] > 0
        else "no clear difference by the gram"
    }.
    {"The other findings: " + _rest + "." if _rest else "No other feature survives the correction."}
    The features not named here could be zero.

    **So next.** These are the measurable features. The tasting notes might
    carry something they miss.
    """),
        ]
    )
    return (metrics,)


@app.cell
def _(keyword_indicators, keyword_premiums, pairs, table):
    indicators, keywords, _counts = keyword_indicators(table, pairs)
    single = keyword_premiums(table, indicators, keywords)
    year_only = keyword_premiums(table, indicators, keywords, controls=())
    return indicators, keywords, single, year_only


@app.cell
def _(FDR, MIN_KEYWORD_REVIEWS, keywords, load_structure_words, mo, pl, px, single, year_only):
    _structure = load_structure_words()
    _significant = single.filter("significant")
    _raw = single.filter(pl.col("p") < 0.05).height
    _chance = 0.05 * len(keywords)
    _year_sig = year_only.filter("significant").height
    _shown = (
        (_significant if _significant.height else single.sort("p").head(15))
        .with_columns(
            kind=pl.when(pl.col("keyword").is_in(list(_structure)))
            .then(pl.lit("structure"))
            .otherwise(pl.lit("flavour"))
        )
        .sort("premium")
    )
    _fig = px.scatter(
        _shown.with_columns(
            (pl.col("high") - pl.col("premium")).alias("plus"),
            (pl.col("premium") - pl.col("low")).alias("minus"),
        ).to_pandas(),
        x="premium",
        y="keyword",
        color="kind",
        error_x="plus",
        error_x_minus="minus",
        labels={"premium": "premium on top of M", "keyword": ""},
        height=480,
    )
    _fig.update_xaxes(tickformat="+.0%")
    _fig.add_vline(x=0, line_dash="dot")
    _best = single.sort("p").row(0, named=True)

    mo.vstack(
        [
            mo.md(rf"""
    ## 6. Tasting-note words, one at a time

    **Why we're looking.** The reviewer's words describe the cup. If some
    words go with a higher price even after the rating, the words know
    something the score doesn't.

    **The method.** Each tasting-note keyword that appears in at least
    {MIN_KEYWORD_REVIEWS} priced reviews, and is missing from at least
    {MIN_KEYWORD_REVIEWS}, is added to M on its own, as a yes or no.
    That is {len(keywords)} keywords, so {len(keywords)} tests, corrected
    together at a false discovery rate of {FDR:.0%}.

    **The evidence.** {
        f"The {_significant.height} keywords that survive the correction:"
        if _significant.height
        else "No keyword survives the correction. The chart shows the 15 "
        "with the smallest uncorrected p-values, the nearest misses:"
    }
    """),
            _fig,
            mo.md(rf"""
    **What it shows.** {_significant.height} of {len(keywords)} keywords
    carry a premium or discount that survives the correction. Before the correction,
    {_raw} have p < 0.05, where chance alone would give about {_chance:.0f}.
    {
        "So there is a little more signal than chance, but no single word "
        "is clear of it."
        if _raw > _chance and not _significant.height
        else ""
    } The strongest is *{_best["keyword"]}*, at {_best["premium"]:+.0%}
    (corrected p = {_best["p_adjusted"]:.2f}).

    {
        f"Why so little? Hold only the year fixed, and {_year_sig} keywords "
        "carry a premium or discount that survives the same correction. The "
        "words do follow price, but through the things M already holds "
        "fixed. A word that marks a Kenyan or a Geisha, or a high score, is "
        "priced as the origin, the variety or the score."
        if _year_sig > 2 * max(_significant.height, 1)
        else f"With only the year held fixed, {_year_sig} keywords survive "
        "the same correction, so the controls don't explain the words' "
        "premiums away."
    }

    **So next.** One at a time, each word is tested against the controls,
    but not against the other words. The next section puts them all in at
    once.
    """),
            mo.accordion(
                {
                    f"Every keyword tested ({len(keywords)}), with its count": mo.ui.table(
                        single.select(
                            "keyword",
                            "reviews",
                            pl.col("premium").round(3),
                            pl.col("low").round(3),
                            pl.col("high").round(3),
                            pl.col("p").round(4),
                            pl.col("p_adjusted").round(4),
                            "significant",
                        ).sort("p"),
                        selection=None,
                        page_size=25,
                    )
                }
            ),
        ]
    )
    return


@app.cell
def _(indicators, joint_keyword_premiums, keywords, mo, pl, single, solid_keywords, table):
    joint = joint_keyword_premiums(table, indicators, keywords)
    solid = solid_keywords(single, joint)
    _n_solid = solid.filter("solid").height
    _estimable = joint.filter(pl.col("premium").is_not_nan()).height
    _clear = joint.filter((pl.col("low") > 0) | (pl.col("high") < 0)).height
    _list = ", ".join(
        f"*{r['keyword']}* ({r['premium']:+.0%})"
        for r in solid.filter("solid").sort("premium").iter_rows(named=True)
    )

    mo.md(rf"""
    ## 7. All the words at once

    **Why we're looking.** Words come in groups (*cocoa* with *chocolate*,
    *jasmine* with *floral*). One at a time, a word can take credit for its
    neighbours. All together, each word is measured on top of the others.

    **The method.** M plus all {len(keywords)} keywords in one model. A
    keyword is *solid* if it survives the correction one at a time, has the
    same sign here, and has a 95% interval here that excludes zero.

    **What it shows.** {_estimable} of {len(keywords)} keywords can be
    estimated together. {_clear} have an interval that excludes zero. With
    that many intervals, about {0.05 * _estimable:.0f} would by chance.
    {
        f"{_n_solid} keywords are solid: {_list}."
        if _n_solid
        else "None is solid. That is no surprise, since none survived the "
        "correction one at a time."
        if single.filter("significant").height == 0
        else "None is solid: every keyword that survived one at a time loses "
        "its sign or its clear interval once the other words are in."
    }

    **So next.** One last test, which doesn't depend on p-values at all:
    do the words help predict prices for coffees the model hasn't seen?
    """)
    return


@app.cell
def _(heldout_r2, indicators, mo, px, table):
    heldout = heldout_r2(table, indicators)
    _mean_base = heldout["r2_base"].mean()
    _mean_words = heldout["r2_keywords"].mean()
    _gain = _mean_words - _mean_base
    _better = (heldout["r2_keywords"] > heldout["r2_base"]).sum()
    if _gain > 0.01:
        _reading = (
            "The words help: they add information about price that the "
            "features miss."
        )
    elif _gain < -0.01:
        _reading = (
            "The words make predictions *worse*. With hundreds of yes-or-no "
            "columns, the model learns the training roasters' quirks, and "
            "those quirks don't carry over. Beyond the features, the words "
            "carry no price information that generalises."
        )
    else:
        _reading = "The words add about nothing beyond the features."
    _fig = px.bar(
        heldout.unpivot(index="fold", variable_name="model", value_name="r2")
        .with_columns(
            model=heldout.unpivot(index="fold")["variable"].replace(
                {"r2_base": "M", "r2_keywords": "M + keywords"}
            )
        )
        .to_pandas(),
        x="fold",
        y="r2",
        color="model",
        barmode="group",
        labels={"r2": "held-out R²", "fold": "fold (roasters held out)"},
        height=360,
    )

    mo.vstack(
        [
            mo.md(r"""
    ## 8. Do the words help predict price?

    **Why we're looking.** p-values can mislead in both directions. A
    plainer test: fit the model on some roasters, then predict prices for
    roasters it has never seen.

    **The method.** The roasters are split into five groups. Each group in
    turn is held out, and M is fitted on the rest with and without all the
    keywords. Then we measure how much of the held-out price variation each
    version explains (R², where 1 is perfect and 0 is no better than the
    average).
    """),
            _fig,
            mo.md(rf"""
    **What it shows.** M alone explains {_mean_base:.0%} of the held-out
    variation on average. With the keywords it explains {_mean_words:.0%},
    a change of {_gain * 100:+.1f} percentage points, and it does better in {_better} of
    {heldout.height} folds. {_reading}
    """),
        ]
    )
    return (heldout,)


@app.cell
def _(FDR, heldout, metrics, mo, origin_matters, origins, pl, single, wald_p):
    _p = wald_p
    _named = (
        origins.filter(~pl.col("pooled") & (pl.col("p_adjusted") <= FDR))
        if origin_matters
        else origins.head(0)
    )
    _top = (
        origins.filter(~pl.col("pooled") & pl.col("premium").is_not_nan())
        .sort("premium", descending=True)
        .row(0, named=True)
    )
    _metrics = {r["metric"]: r for r in metrics.iter_rows(named=True)}

    def _clear(name: str) -> bool:
        return bool(_metrics[name]["p_adjusted"] <= FDR)
    _gain = heldout["r2_keywords"].mean() - heldout["r2_base"].mean()
    _n_sig = single.filter("significant").height

    mo.md(rf"""
    ## 9. What we learned, and what's still open

    **Findings.**

    - **Origin {"matters" if origin_matters else "can't be told from noise"}.**
      The test in section 2 gives p
      {"< 0.001" if _p < 0.001 else f"= {_p:.3f}"}. {_named.height} named
      origins carry a premium or discount that survives the correction.
      The dearest is {_top["origin"]}, at {_top["premium"]:+.0%} over the
      average origin{"" if origin_matters else ", described rather than claimed"}.
    - **Rating is {"priced" if _clear("rating") else "not clearly priced"}.**
      Each rating point is worth {_metrics["rating"]["premium"]:+.1%} per
      100 g, like for like.
    - **Pack size is {"priced" if _clear("doubling pack size") else "not clearly priced"}.**
      Doubling the pack changes the price per 100 g by
      {_metrics["doubling pack size"]["premium"]:+.0%}.
    - **The tasting words add {"little" if _n_sig < 5 and _gain <= 0.01 else "something"}.**
      {_n_sig} keywords survive the correction. Adding them all changes
      held-out R² by {_gain * 100:+.1f} percentage points. {
        "Origin, variety and rating already carry most of what the words "
        "say about price."
        if _n_sig < 5 and _gain <= 0.01
        else "Some of what the words say about price is not in the features."
    }

    **Limits.**

    - These are associations, not causes. A premium says what goes with a
      higher price, not what makes one.
    - The notes are written alongside the score, so every keyword premium
      is measured on top of rating, not instead of it.
    - Prices are list prices in the roaster's currency, converted and
      adjusted for inflation, so exchange rates add noise.
    - The keywords inherit the extraction's choices: a phrase split
      differently would count differently.
    - Within roasters, origin premiums come only from roasters that sell
      more than one origin.
    """)
    return


if __name__ == "__main__":
    app.run()
