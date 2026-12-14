import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="Why did coffee prices rise?")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import plotly.express as px
    import polars as pl

    from coffee_review.analysis.flags import FLAGS
    from coffee_review.analysis.price_trend import (
        ALL_CONTROLS,
        CONTROL_GROUPS,
        FIRST_YEAR,
        SAMPLE_GRAMS,
        interval_reading,
        load_priced,
        model_table,
        oaxaca,
        quantile_index,
        year_index,
    )
    from coffee_review.dashboard.queries import connect

    return (
        ALL_CONTROLS,
        FIRST_YEAR,
        FLAGS,
        Path,
        SAMPLE_GRAMS,
        connect,
        interval_reading,
        load_priced,
        mo,
        model_table,
        oaxaca,
        os,
        pl,
        px,
        quantile_index,
        year_index,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # Why did coffee prices rise?

    Coffee Review has published prices alongside its reviews since 2009. After
    adjusting for inflation, the typical price of a reviewed coffee is clearly
    higher today than in 2010. This notebook asks **why**.

    There are two very different stories that would both produce a rising
    price line:

    1. **Coffee got dearer.** The same kind of coffee, from the same kind of
       roaster, in the same size bag, costs more than it used to.
    2. **The coffees changed.** The reviewer started tasting different
       things: more rare varieties, more small bags of competition lots,
       more roasters from places where coffee is priced differently. Each
       coffee might cost what it always did, but the *mix* got pricier.

    The rest of the notebook separates the two. Each section says why we're
    looking, what the method does, shows the evidence, says what it shows,
    and says what that justifies next. Every number in the text is computed
    from the gold tables, so it stays true when the pipeline is re-run.

    Only aggregates, titles and roaster names appear here: review text never
    does.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 1. The question

    **Why we're looking.** Before explaining a rise, check that there is one
    and how big it is.

    **Method.** Prices in gold are converted to US dollars at the exchange
    rate of the review month, then adjusted for US inflation (CPI) into 2025
    dollars (milestone M6). So a 2010 price and a 2026 price are in the same
    money. We keep reviews with a usable price per 100 g (the price
    converted, and the pack size is known in grams); a single priced review
    in 2009 is dropped, so the series starts in 2010.

    We summarise each year with the **median** price per 100 g, and show it
    as an **index**: the 2010 median is 100, so 130 means "30% above 2010".
    """)


@app.cell
def _(Path, connect, load_priced, model_table, os):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    priced = load_priced(_con)
    _con.close()
    table = model_table(priced)
    return priced, table


@app.cell
def _(FIRST_YEAR, pl, table):
    yearly = (
        table.group_by("year")
        .agg(
            reviews=pl.len(),
            median_price=pl.col("log_price").exp().median(),
            geometric_mean=pl.col("log_price").mean().exp(),
            mean_price=pl.col("log_price").exp().mean(),
        )
        .sort("year")
    )
    _base = yearly.filter(pl.col("year") == FIRST_YEAR)
    yearly = yearly.with_columns(
        median_index=100 * pl.col("median_price") / _base["median_price"][0],
        geometric_index=100 * pl.col("geometric_mean") / _base["geometric_mean"][0],
    )
    first_year, last_year = yearly["year"][0], yearly["year"][-1]
    first_median, last_median = yearly["median_price"][0], yearly["median_price"][-1]
    raw_rise = 100 * (last_median / first_median - 1)
    return first_median, first_year, last_median, last_year, raw_rise, yearly


@app.cell
def _(
    first_median,
    first_year,
    last_median,
    last_year,
    mo,
    px,
    raw_rise,
    table,
    yearly,
):
    _chart = px.line(
        yearly,
        x="year",
        y="median_index",
        markers=True,
        labels={"median_index": "Median price index (2010 = 100)", "year": ""},
        title="Median price per 100 g, inflation-adjusted, 2010 = 100",
    )
    _chart.add_hline(y=100, line_dash="dot", line_color="grey")
    mo.vstack(
        [
            _chart,
            mo.md(f"""
    **What it shows.** {table.height:,} priced reviews. The median price per
    100 g went from **\\${first_median:.2f}** in {first_year} to
    **\\${last_median:.2f}** in {last_year}, a rise of **{raw_rise:.0f}%** after
    inflation. The climb is fairly steady through the 2010s and flattens in
    the 2020s, with a jump in the last year ({last_year}, a year still being
    reviewed, so its sample is smaller).

    **So next.** A median of a changing population can rise for either
    story. Before modelling anything, look at what a "price" looks like:
    whether a median, or something else, is the right summary.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 2. What price looks like

    **Why we're looking.** Every later step fits models to price. Those
    models assume something about its shape, so look at the shape first.

    **Method.** A histogram of price per 100 g, then the same data on a
    logarithmic scale. On a log scale equal steps are equal *ratios*: \$5 to
    \$10 is the same distance as \$50 to \$100.
    """)


@app.cell
def _(mo, pl, priced, px):
    _price = priced["price_per_100g_real"]
    _p99 = _price.quantile(0.99)
    _linear = px.histogram(
        priced.filter(pl.col("price_per_100g_real") <= _p99),
        x="price_per_100g_real",
        nbins=80,
        labels={"price_per_100g_real": "Price per 100 g (2025 USD)"},
        title="Price per 100 g (the top 1% left off so the rest is visible)",
    )
    _log = px.histogram(
        priced.with_columns(log10_price=pl.col("price_per_100g_real").log10()),
        x="log10_price",
        nbins=80,
        labels={"log10_price": "log10 of price per 100 g (1 = $10, 2 = $100)"},
        title="The same prices on a log scale",
    )
    price_mean, price_median = _price.mean(), _price.median()
    _skew_share = (_price > 3 * price_median).mean()
    mo.vstack(
        [
            mo.hstack([_linear, _log], widths="equal"),
            mo.md(f"""
    **What it shows.** Prices are heavily **right-skewed**: most coffees sit
    between a few dollars and \\$15 per 100 g, but a long tail runs to
    \\${_price.max():,.0f} (tiny packs of auction lots). The mean
    (\\${price_mean:.2f}) is pulled well above the median (\\${price_median:.2f}),
    and {100 * _skew_share:.1f}% of coffees cost more than three times the
    median. On the log scale the distribution is close to a symmetric hump.

    **Method choice this justifies.** From here on we model the **log of
    price**. Three reasons:

    - The log scale is roughly symmetric, which is what ordinary least
      squares (OLS) regression handles well; a few \\$1,000 coffees won't
      dominate the fit.
    - Effects on price are naturally *proportional*: a Geisha costs "three
      times as much", not "\\$14 more". In a log model, a coefficient *b*
      means prices are `exp(b)` times higher, so 0.10 is about +10.5%.
    - The average of log prices, turned back with `exp`, is the
      **geometric mean**, a "typical price" that, like the median, isn't
      dragged around by the tail.

    **So next.** Section 1's rise could come from the mix changing. List the
    candidate changes and check which actually happened.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 2b. The outliers

    **Why we're looking.** The histogram's long tail raises an obvious
    question: are a few extreme prices behind the rise? If so, removing them
    should flatten the trend.

    **Method: Tukey's fences, on the log scale.** The standard rule calls a
    value an outlier if it sits more than 1.5 interquartile ranges (IQR,
    the width of the middle half of the data) beyond the quartiles. On raw
    prices the skew makes the rule far too eager: nearly anything above
    \$15 would count. So we apply it to **log price**, where the
    distribution is close to symmetric, and turn the fences back into
    dollars. Then we compare the yearly **median** and **mean** with and
    without the outliers. A median barely notices a handful of extreme
    values; a mean is dragged by them, so the two react very differently.
    """)
    return


@app.cell
def _(np, pl, priced):
    _log = priced["price_per_100g_real"].log()
    _q1, _q3 = _log.quantile(0.25), _log.quantile(0.75)
    _iqr = _q3 - _q1
    upper_fence = float(np.exp(_q3 + 1.5 * _iqr))
    lower_fence = float(np.exp(_q1 - 1.5 * _iqr))
    _raw = priced["price_per_100g_real"]
    _raw_fence = _raw.quantile(0.75) + 1.5 * (_raw.quantile(0.75) - _raw.quantile(0.25))
    raw_rule_count = int((_raw > _raw_fence).sum())
    flagged = priced.with_columns(
        outlier=pl.col("price_per_100g_real") > upper_fence,
        low_outlier=pl.col("price_per_100g_real") < lower_fence,
    )
    outliers = flagged.filter("outlier")
    outlier_years = (
        flagged.group_by("review_year")
        .agg(
            reviews=pl.len(),
            outliers=pl.col("outlier").sum(),
            median_all=pl.col("price_per_100g_real").median(),
            median_trimmed=pl.col("price_per_100g_real")
            .filter(~pl.col("outlier"))
            .median(),
            mean_all=pl.col("price_per_100g_real").mean(),
            mean_trimmed=pl.col("price_per_100g_real")
            .filter(~pl.col("outlier"))
            .mean(),
        )
        .with_columns(share=100 * pl.col("outliers") / pl.col("reviews"))
        .sort("review_year")
    )
    return (
        flagged,
        lower_fence,
        outlier_years,
        outliers,
        raw_rule_count,
        upper_fence,
    )


@app.cell
def _(
    flagged,
    lower_fence,
    mo,
    outlier_years,
    outliers,
    pl,
    px,
    raw_rule_count,
    upper_fence,
):
    _top = outliers.sort("price_per_100g_real", descending=True).select(
        pl.col("review_year").alias("year"),
        "title",
        "roaster",
        pl.col("price_grams").round(0).alias("pack_g"),
        pl.col("price_per_100g_real").round(0).alias("price_per_100g"),
    )
    _long = outlier_years.unpivot(
        index="review_year",
        on=["median_all", "median_trimmed", "mean_all", "mean_trimmed"],
        variable_name="summary",
        value_name="price",
    )
    _trends = px.line(
        _long,
        x="review_year",
        y="price",
        color="summary",
        markers=True,
        labels={"price": "Price per 100 g (2025 USD)", "review_year": ""},
        title="Median and mean, with and without the outliers",
    )
    _share = px.bar(
        outlier_years,
        x="review_year",
        y="share",
        labels={"share": "% of priced reviews", "review_year": ""},
        title=f"Share of priced reviews above ${upper_fence:.2f} per 100 g",
    )
    _f, _l = outlier_years.row(0, named=True), outlier_years.row(-1, named=True)

    def _rise(column):
        return 100 * (_l[column] / _f[column] - 1)

    _small = 100 * (outliers["price_grams"] < 200).mean()
    _geisha = 100 * outliers["title"].str.contains("(?i)geisha|gesha").mean()
    _robust = abs(_rise("median_all") - _rise("median_trimmed")) < abs(
        _rise("mean_all") - _rise("mean_trimmed")
    )
    mo.vstack(
        [
            _top.head(10),
            _share,
            _trends,
            mo.md(f"""
    **What it shows.** The upper fence is **\\${upper_fence:.2f}** per 100 g;
    **{outliers.height}** priced reviews
    ({100 * outliers.height / flagged.height:.0f}%) sit above it. (The same
    rule on raw prices would flag {raw_rule_count}.) Only
    {int(flagged["low_outlier"].sum())} fall below the lower fence of
    \\${lower_fence:.2f}: the outliers are almost all at the dear end.

    They are not data errors. The top of the table is competition and
    auction lots sold in tiny packs: {_small:.0f}% of the outliers come in
    packs under 200 g, and {_geisha:.0f}% have Geisha or Gesha in the title.
    And they became more common: {_f["share"]:.0f}% of priced reviews in
    {_f["review_year"]}, {_l["share"]:.0f}% in {_l["review_year"]}.

    From {_f["review_year"]} to {_l["review_year"]}:

    | | All reviews | Outliers removed |
    |---|---|---|
    | Median | {_rise("median_all"):+.0f}% | {_rise("median_trimmed"):+.0f}% |
    | Mean | {_rise("mean_all"):+.0f}% | {_rise("mean_trimmed"):+.0f}% |

    {"Removing the outliers changes the mean's rise far more than the median's." if _robust else "Removing the outliers changes the median's rise as much as the mean's."}
    {"The rise survives without them" if _rise("median_trimmed") > 0 else "Without them the median doesn't rise"}:
    it is not just a few extreme prices.

    **So next.** Outliers are real coffees, and their growing share is part
    of the story, so they stay in the data. What this justifies is the
    method choice from section 2: summarise with medians and log prices,
    which extreme values can't drag around. Then ask what changed in the
    mix.
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 3. Has the mix changed?

    **Why we're looking.** A change in the mix can only explain the price
    rise if the mix actually changed. So, for each candidate, track how
    common it is year by year.

    **Method.** Shares by year. The candidates, chosen because each plausibly
    moves price:

    - **Roaster country.** Taiwanese roasters joined the review stream in
      large numbers; their prices are set in New Taiwan dollars.
    - **Pack size.** Price per 100 g is much higher for small bags. We track
      packs under 200 g, and under 100 g ("samples").
    - **Variety and process flags.** Built from each review's title and the
      keywords from its *notes* field (the roaster's own description of
      variety, process and farm). The terms are in
      `src/coffee_review/analysis/lookups/price_flags.csv`. The tasting note
      is deliberately not used: there "honey" and "natural" describe flavour.
    - **Roast level** and **rating** (scores rose over the years too).
    """)


@app.cell
def _(FLAGS, SAMPLE_GRAMS, pl, table):
    _features = {
        "Taiwanese roaster": pl.col("roaster_country") == "Taiwan",
        "Pack under 200 g": pl.col("log_grams") < pl.lit(200.0).log(),
        f"Pack under {SAMPLE_GRAMS:.0f} g": pl.col("sample") == 1.0,
        "Light or Medium-Light roast": pl.col("roast").is_in(
            ["Light", "Medium-Light"]
        ),
        **{f"Flag: {flag}": pl.col(flag) == 1.0 for flag in FLAGS},
    }
    shares = (
        table.group_by("year")
        .agg(
            *(
                (100 * expr.cast(pl.Float64).mean()).alias(name)
                for name, expr in _features.items()
            ),
            mean_rating=pl.col("rating").mean(),
        )
        .sort("year")
    )
    shares_long = shares.drop("mean_rating").unpivot(
        index="year", variable_name="feature", value_name="share"
    )
    return shares, shares_long


@app.cell
def _(mo, pl, px, shares, shares_long):
    _chart = px.line(
        shares_long.filter(~pl.col("feature").str.starts_with("Flag")),
        x="year",
        y="share",
        color="feature",
        markers=True,
        labels={"share": "% of priced reviews", "year": ""},
        title="Roasters, pack sizes and roast: share of priced reviews by year",
    )
    _flags = px.line(
        shares_long.filter(pl.col("feature").str.starts_with("Flag")),
        x="year",
        y="share",
        color="feature",
        markers=True,
        labels={"share": "% of priced reviews", "year": ""},
        title="Variety and process flags: share of priced reviews by year",
    )
    _rating = px.line(
        shares,
        x="year",
        y="mean_rating",
        markers=True,
        labels={"mean_rating": "Mean rating", "year": ""},
        title="Mean rating of priced reviews",
    )
    _first, _last = shares.row(0, named=True), shares.row(-1, named=True)
    _anaerobic_from, _experimental_from = (
        shares.filter(pl.col(f"Flag: {flag}") >= 2)["year"].min()
        for flag in ("anaerobic", "experimental")
    )
    mo.vstack(
        [
            _chart,
            _flags,
            _rating,
            mo.md(f"""
    **What it shows.** The mix changed a lot, {_first["year"]} to {_last["year"]}:

    - Taiwanese roasters: {_first["Taiwanese roaster"]:.0f}% →
      {_last["Taiwanese roaster"]:.0f}% of priced reviews.
    - Packs under 200 g: {_first["Pack under 200 g"]:.0f}% →
      {_last["Pack under 200 g"]:.0f}%. True samples under 100 g stay rare.
    - Geisha: {_first["Flag: geisha"]:.0f}% → {_last["Flag: geisha"]:.0f}%;
      anaerobic: {_first["Flag: anaerobic"]:.0f}% →
      {_last["Flag: anaerobic"]:.0f}%; natural process:
      {_first["Flag: natural"]:.0f}% → {_last["Flag: natural"]:.0f}%.
    - Mean rating: {_first["mean_rating"]:.1f} → {_last["mean_rating"]:.1f}.

    Anaerobic fermentation first reaches 2% of priced reviews in
    **{_anaerobic_from}**, and "experimental" processing in
    **{_experimental_from}**: late arrivals, which matches the specialty
    trade's history, a sign the flags pick up the real thing rather than
    noise.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    **A plausibility check on the flags.** The flags come from matching
    words, and word matching goes wrong in quiet ways (an early version of
    the design would have counted "Washington" as washed). Before trusting
    them in a model, look at what they caught: a few matching titles for
    each flag, and each flag's share in the first and last four years.
    """)


@app.cell
def _(FLAGS, mo, pl, priced, table):
    _titles = priced.select("slug", "title")
    flag_check = pl.DataFrame(
        [
            {
                "flag": flag,
                "share_2010_13": 100
                * table.filter(pl.col("year") <= 2013)[flag].mean(),
                "share_2023_26": 100
                * table.filter(pl.col("year") >= 2023)[flag].mean(),
                "reviews": int(table[flag].sum()),
                "example_titles": " · ".join(
                    table.filter(pl.col(flag) == 1.0)
                    .join(_titles, on="slug")
                    .sample(n=4, seed=1, with_replacement=False)["title"]
                    .to_list()
                ),
            }
            for flag in FLAGS
        ]
    )
    _examples = "\n    ".join(
        f"- **{row['flag']}**: {row['example_titles']}"
        for row in flag_check.iter_rows(named=True)
    )
    mo.vstack(
        [
            flag_check.drop("example_titles"),
            mo.md(f"""
    Four random matching titles per flag:

    {_examples}
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    **Reading the check.** The example titles should read as what the flag
    claims (a Geisha flag on Geisha coffees, a natural flag on naturals).
    Many naturals and washed coffees aren't flagged at all, because neither
    the title nor the notes say how they were processed: a flag of 0 means
    "not stated", not "not natural". Flags can also overlap: a honey-process
    coffee whose notes mention "dry process" is flagged natural as well.
    That makes the process flags noisy
    measures, which tends to *understate* their effect in a regression. Keep
    that in mind when reading section 7.

    **So next.** A factor explains the price rise only if it both **changed
    over time** (this section) and **goes with price** (next).
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 4. Do those things go with price?

    **Why we're looking.** A change in mix matters only if the things that
    became more common are priced differently. Taiwanese roasters became
    far more common (section 3), but if their coffees cost the same as
    everyone else's, that can't move the average.

    **Method.** The median price per 100 g with and without each feature,
    one feature at a time. This is deliberately crude: it doesn't hold
    anything else fixed (a Geisha in a 100 g bag mixes two effects). It is a
    screen for which features deserve a place in the model, not an answer.
    """)


@app.cell
def _(FLAGS, SAMPLE_GRAMS, pl, table):
    _features = {
        "Taiwanese roaster": pl.col("roaster_country") == "Taiwan",
        "Pack under 200 g": pl.col("log_grams") < pl.lit(200.0).log(),
        f"Pack under {SAMPLE_GRAMS:.0f} g": pl.col("sample") == 1.0,
        "Light or Medium-Light roast": pl.col("roast").is_in(
            ["Light", "Medium-Light"]
        ),
        "Rated 94 or more": pl.col("rating") >= 94,
        **{f"Flag: {flag}": pl.col(flag) == 1.0 for flag in FLAGS},
    }
    _early, _late = pl.col("year") <= 2013, pl.col("year") >= 2023
    screen = pl.DataFrame(
        [
            {
                "feature": name,
                "median_with": table.filter(expr)["log_price"].exp().median(),
                "median_without": table.filter(~expr)["log_price"].exp().median(),
                "share_2010_13": 100 * table.filter(_early).select(expr.mean()).item(),
                "share_2023_26": 100 * table.filter(_late).select(expr.mean()).item(),
            }
            for name, expr in _features.items()
        ]
    ).with_columns(
        price_ratio=pl.col("median_with") / pl.col("median_without"),
        share_change=pl.col("share_2023_26") - pl.col("share_2010_13"),
    )
    by_rating = (
        table.group_by(pl.col("rating").cast(pl.Int32))
        .agg(median_price=pl.col("log_price").exp().median(), reviews=pl.len())
        .filter(pl.col("reviews") >= 20)
        .sort("rating")
    )
    return by_rating, screen


@app.cell
def _(by_rating, mo, px, screen):
    _scatter = px.scatter(
        screen,
        x="share_change",
        y="price_ratio",
        text="feature",
        log_y=True,
        labels={
            "share_change": "Change in share, 2010–13 to 2023–26 (points)",
            "price_ratio": "Median price with ÷ without (log scale)",
        },
        title="Candidates: did they become more common, and are they dearer?",
    )
    _scatter.update_traces(textposition="top center")
    _scatter.add_hline(y=1, line_dash="dot", line_color="grey")
    _scatter.add_vline(x=0, line_dash="dot", line_color="grey")
    _rating = px.line(
        by_rating,
        x="rating",
        y="median_price",
        markers=True,
        log_y=True,
        labels={"median_price": "Median price per 100 g (log scale)", "rating": "Rating"},
        title="Median price by rating (ratings with 20+ priced reviews)",
    )
    _movers = screen.filter((screen["share_change"] > 3) & (screen["price_ratio"] > 1.1))
    mo.vstack(
        [
            _scatter,
            _rating,
            mo.md(f"""
    **What it shows.** Features in the top-right quadrant both became more
    common and go with higher prices; they are the candidates for
    explaining the rise. Here that is:
    **{", ".join(_movers["feature"].to_list()) or "none"}**.

    Price climbs steeply with rating, and ratings rose (section 3), so
    rating is a strong candidate too. Geisha and small packs carry the
    biggest premiums by far, but they overlap: Geisha lots are often sold
    in 100 g bags, so the crude ratios double-count.

    **So next.** That overlap is exactly why the next step is a regression,
    which estimates each feature's association with price *while holding the
    others fixed*.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 5. Holding the mix fixed: the hedonic index

    **Why we're looking.** We want the price trend for a *constant* mix:
    what a like-for-like coffee cost each year.

    **Method: a hedonic price index.** Economists use this to price goods
    whose quality changes (computers, houses). We regress log price on a
    dummy for each year plus the features (the "controls"):

    `log price = year effect + b₁·feature₁ + b₂·feature₂ + … + noise`

    Each year's effect is the log price of a coffee *with the same features*
    in that year, relative to 2010. Turned back with `exp`, it becomes an
    index, 2010 = 100, like section 1's, but for a fixed mix.

    - Categorical features (origin, roaster country, roast) become one
      dummy per level, measured against the commonest level.
    - Origins with fewer than 30 priced reviews are pooled as "Other";
      blends and unknown origins form their own group.
    - **Clustered standard errors.** Reviews of the same roaster aren't
      independent (a roaster prices all its coffees similarly), so treating
      7,000 reviews as 7,000 independent facts would make us overconfident.
      Clustering by roaster widens the intervals to account for that. The
      95% intervals are given in the text below, and drawn in section 6.

    We add the control groups **one at a time**, so the chart shows how much
    each one flattens the trend. Order matters in this view: a group added
    early gets credit for anything it shares with groups added later.
    Section 7 gives an order-free split.
    """)


@app.cell
def _(ALL_CONTROLS, pl, table, year_index, yearly):
    _labels = {
        "origin": "+ origin",
        "roaster_country": "+ roaster country",
        "pack": "+ pack size",
        "variety_process": "+ variety and process",
        "roast": "+ roast",
        "rating": "+ rating",
    }
    _steps = [("Year only (geometric mean)", [])] + [
        (_labels[group], list(ALL_CONTROLS[: i + 1]))
        for i, group in enumerate(ALL_CONTROLS)
    ]
    nested = pl.concat(
        [
            year_index(table, controls).with_columns(step=pl.lit(label))
            for label, controls in _steps
        ]
    )
    _median = yearly.select(
        "year",
        index=pl.col("median_index"),
        low=pl.col("median_index"),
        high=pl.col("median_index"),
        step=pl.lit("Raw median (section 1)"),
    ).with_columns(pl.col("year").cast(pl.Int64))
    nested = pl.concat([_median, nested])
    step_order = [label for label, _ in [("Raw median (section 1)", None), *_steps]]
    return nested, step_order


@app.cell
def _(interval_reading, mo, nested, pl, px, step_order):
    _chart = px.line(
        nested,
        x="year",
        y="index",
        color="step",
        category_orders={"step": step_order},
        labels={"index": "Price index (2010 = 100)", "year": "", "step": ""},
        title="The price trend as controls are added",
    )
    _chart.add_hline(y=100, line_dash="dot", line_color="grey")
    _last = nested.filter(pl.col("year") == nested["year"].max())
    _by_step = dict(_last.select("step", "index").iter_rows())
    _full = _last.filter(pl.col("step") == step_order[-1]).row(0, named=True)
    # How much each added group moves the last year's index (from step 2 on:
    # step 1 is the raw median, a different summary).
    _changes = {
        label: _by_step[label] - _by_step[previous]
        for previous, label in zip(step_order[1:], step_order[2:], strict=False)
    }
    _full_reading = {
        "below": "once the mix is held fixed, the rise is gone, and the "
        "index is significantly *below* 2010's level.",
        "includes": "once the mix is held fixed, there is no clear change "
        "from 2010.",
        "above": "even with the mix held fixed, prices rose, though less.",
    }[interval_reading(_full["low"], _full["high"])]
    _biggest = sorted(_changes, key=lambda label: _changes[label])[:2]
    _rows = "\n    ".join(
        f"| {label} | {_by_step[label]:.0f} | "
        + (f"{_changes[label]:+.0f}" if label in _changes else "")
        + " |"
        for label in step_order
    )
    _country = _changes["+ roaster country"]
    _geometric, _median_last = (
        _by_step["Year only (geometric mean)"],
        _by_step["Raw median (section 1)"],
    )
    _geometric_note = (
        f"The geometric mean (year only, {_geometric:.0f}) rises more than the "
        f"median ({_median_last:.0f}): the dear end moved faster than the "
        "middle, which section 8 looks at."
        if _geometric > _median_last
        else f"The geometric mean (year only, {_geometric:.0f}) rises no more "
        f"than the median ({_median_last:.0f})."
    )
    mo.vstack(
        [
            _chart,
            mo.md(f"""
    **What it shows.** The {_last["year"][0]} index at each step, and how
    much each added group moved it:

    | Step | {_last["year"][0]} index | Change |
    |---|---|---|
    {_rows}

    The two biggest drops come from **{_biggest[0].removeprefix("+ ")}** and
    **{_biggest[1].removeprefix("+ ")}**. With every control in, the
    {_last["year"][0]} index is **{_full["index"]:.0f}** (95% interval
    {_full["low"]:.0f} to {_full["high"]:.0f}): {_full_reading}

    {_geometric_note}
    Adding roaster country moves the index by {_country:+.0f}. Here,
    roaster country is added *before* pack size, so it also picks up that
    Taiwanese roasters sell in smaller bags; section 7 separates the two.

    **So next.** The controls describe the coffee, not who sold it. Maybe the
    reviewer simply started tasting from dearer roasters. To rule that in or
    out, compare each roaster only with itself.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 6. Within the same roaster

    **Why we're looking.** The roasters reviewed in 2025 are mostly not the
    ones reviewed in 2010. If newer roasters are dearer for reasons our
    features miss (brand, location, how they source), that would look like a
    price rise.

    **Method: roaster fixed effects.** Add a dummy for every roaster. Each
    roaster then gets its own price level, and the year effects are
    estimated only from how *each roaster's own* prices moved over the
    years. A roaster reviewed in a single year still sits in the data but
    tells us nothing about trends; the information comes from roasters
    reviewed in several years.
    """)


@app.cell
def _(ALL_CONTROLS, pl, table, year_index):
    _years_per_roaster = table.group_by("roaster").agg(years=pl.col("year").n_unique())
    roasters_total = _years_per_roaster.height
    roasters_repeat = _years_per_roaster.filter(pl.col("years") > 1).height
    reviews_repeat = table.join(
        _years_per_roaster.filter(pl.col("years") > 1), on="roaster"
    ).height
    within = pl.concat(
        [
            year_index(table, ALL_CONTROLS).with_columns(
                model=pl.lit("All controls")
            ),
            year_index(table, ALL_CONTROLS, roaster_effects=True).with_columns(
                model=pl.lit("All controls + roaster fixed effects")
            ),
        ]
    )
    return reviews_repeat, roasters_repeat, roasters_total, within


@app.cell
def _(
    mo,
    pl,
    px,
    reviews_repeat,
    roasters_repeat,
    roasters_total,
    table,
    within,
):
    _chart = px.line(
        within,
        x="year",
        y="index",
        color="model",
        error_y=within["high"] - within["index"],
        error_y_minus=within["index"] - within["low"],
        labels={"index": "Price index (2010 = 100)", "year": "", "model": ""},
        title="Like-for-like index, across and within roasters (95% intervals)",
    )
    _chart.add_hline(y=100, line_dash="dot", line_color="grey")
    _last = within.filter(pl.col("year") == within["year"].max())
    _fe = _last.filter(pl.col("model").str.contains("fixed")).row(0, named=True)
    mo.vstack(
        [
            _chart,
            mo.md(f"""
    **What it shows.** Of {roasters_total:,} roasters, **{roasters_repeat}**
    were reviewed in more than one year; they account for
    {reviews_repeat:,} of the {table.height:,} priced reviews, plenty to
    estimate a within-roaster trend. Within roasters the
    {_last["year"][0]} index is **{_fe["index"]:.0f}** (95% interval
    {_fe["low"]:.0f} to {_fe["high"]:.0f}), close to the across-roaster
    version. So it isn't a story about newly reviewed roasters being dearer
    for unmeasured reasons: roasters reviewed for many years did not, on
    average, raise their real prices for like-for-like coffee.

    **So next.** Sections 5 and 6 say the rise is the mix. Section 7 puts a
    number on each part of the mix, without depending on the order of steps.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 7. How much does each factor explain?

    **Why we're looking.** Section 5's step chart depends on the order
    groups were added. We want one split of the rise that doesn't.

    **Method: the Oaxaca–Blinder decomposition.** Developed to split wage
    gaps between groups into "different characteristics" and "different pay
    for the same characteristics". Here the two groups are two periods,
    **2010–13** and **2023–26** (four years each, to steady the averages),
    and the gap is the change in the mean log price.

    - One regression is fitted on both periods together, with a dummy for
      the late period. Its feature coefficients are the "prices" of each
      feature (the Jann / Fortin version; the dummy keeps the period gap
      itself out of those prices).
    - **Explained**, per control group: how much the group's features
      changed between periods, times their prices. "The mix changed."
    - **Unexplained**: whatever is left. "The same mix got dearer (or
      cheaper)."
    - The parts add up exactly to the total. They are in log points;
      `exp(x) − 1` turns them into percent.

    We run it twice: **with rating** and **without**. Ratings rose partly
    because coffee got better and partly because the reviewer's scale
    drifted. If the scale drifted, "explained by rating" is partly an
    artefact, so the version without rating is the cautious one.
    """)


@app.cell
def _(ALL_CONTROLS, oaxaca, pl, table):
    _early, _late = range(2010, 2014), range(2023, 2027)
    decomposition = pl.concat(
        [
            oaxaca(table, _early, _late).with_columns(
                version=pl.lit("With rating")
            ),
            oaxaca(
                table,
                _early,
                _late,
                [group for group in ALL_CONTROLS if group != "rating"],
            ).with_columns(version=pl.lit("Without rating")),
        ]
    )
    return (decomposition,)


@app.cell
def _(decomposition, mo, pl, px, table):
    _chart = px.bar(
        decomposition.filter(pl.col("part") != "total"),
        x="log_points",
        y="part",
        color="version",
        barmode="group",
        orientation="h",
        labels={
            "log_points": "Log points of the change in mean log price",
            "part": "",
            "version": "",
        },
        title="What explains the change in typical price, 2010–13 to 2023–26",
    )
    _chart.add_vline(x=0, line_color="grey")
    _with = dict(
        decomposition.filter(pl.col("version") == "With rating")
        .select("part", "percent")
        .iter_rows()
    )
    _without = dict(
        decomposition.filter(pl.col("version") == "Without rating")
        .select("part", "percent")
        .iter_rows()
    )
    _share = dict(
        decomposition.filter(pl.col("version") == "With rating")
        .select("part", "share")
        .iter_rows()
    )
    _names = {
        "origin": "Origin",
        "roaster_country": "Roaster country",
        "pack": "Pack size",
        "variety_process": "Variety and process",
        "roast": "Roast",
        "rating": "Rating",
        "unexplained": "Unexplained (same mix, price change)",
        "total": "Total",
    }
    _table_rows = "\n    ".join(
        f"| {_names[part]} | {_share[part]:.0f}% | {_with[part]:+.0f}% |"
        for part in _share
    )
    _packs = dict(
        table.group_by("roaster_country")
        .agg(pl.col("log_grams").exp().median())
        .iter_rows()
    )
    if max(_with["unexplained"], _without["unexplained"]) < 0:
        _unexplained_reading = (
            "Either way it is **negative**: for a fixed mix, coffee got a little "
            "*cheaper* in real terms, and the mix more than accounts for the rise."
        )
    elif min(_with["unexplained"], _without["unexplained"]) > 0:
        _unexplained_reading = (
            "Either way it is **positive**: part of the rise is the same mix "
            "getting dearer."
        )
    else:
        _unexplained_reading = (
            "The two versions disagree on its sign, so whether like-for-like "
            "coffee got dearer depends on how rating is treated."
        )
    _country_reading = (
        "the move toward Taiwanese roasters pulled the typical price *down*. "
        "Their higher raw prices came from their smaller bags."
        if _with["roaster_country"] < 0
        else "the move toward Taiwanese roasters added to the rise even "
        "beyond their smaller bags."
    )
    mo.vstack(
        [
            _chart,
            decomposition,
            mo.md(f"""
    **What it shows.** The typical (geometric-mean) price rose
    **{_with["total"]:.0f}%** between 2010–13 and 2023–26. With rating in
    the model:

    | Part | Share of the change | On its own, as a price change |
    |---|---|---|
    {_table_rows}

    The **share** column splits the change in log points, so shares add up
    to 100% (a negative share pulled the other way). The last column is
    each part turned into a price change on its own (`exp(x) − 1`); those
    don't add up, so read shares when comparing parts. Pack size accounts
    for about **{_share["pack"]:.0f}%** of the change, rating
    **{_share["rating"]:.0f}%**, variety and process
    **{_share["variety_process"]:.0f}%**.

    Without rating, the unexplained part is **{_without["unexplained"]:.0f}%**.
    {_unexplained_reading}

    **Roaster country, once pack size is held fixed.** Taiwanese roasters'
    median pack is {_packs["Taiwan"]:.0f} g against {_packs["United States"]:.0f} g
    for US roasters. Raw, their coffee looks dearer per gram (section 4);
    with pack size and the rest held fixed, roaster country's contribution is
    {_with["roaster_country"]:+.0f}%: {_country_reading}

    **How to read "pack size".** Small bags cost more per gram partly for
    packaging reasons, but mostly because roasters sell their rarest lots in
    small bags. So "explained by pack size" partly means "explained by
    premium lots sold in small bags" — the pack size is a marker of the
    lot, as well as a cause of a higher per-gram price.

    **So next.** Two checks on these conclusions: currencies, and whether
    the whole distribution moved or just its top.
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 8. Checks

    **Currency.** Taiwanese prices are converted from New Taiwan dollars, so
    exchange-rate swings move their dollar price even when the local price
    doesn't. **Method:** rerun the index on reviews priced in US dollars
    only. If the conclusions hold there, currency isn't driving them.

    **The top end.** A median can stay put while the expensive end races
    away. **Method:** the raw 10th, 50th and 90th percentiles of price per
    100 g by year, each indexed to 2010.
    """)


@app.cell
def _(ALL_CONTROLS, pl, table, year_index):
    _usd = table.filter(pl.col("price_currency") == "USD")
    usd_reviews = _usd.height
    usd_index = pl.concat(
        [
            year_index(_usd).with_columns(model=pl.lit("USD only: year only")),
            year_index(_usd, ALL_CONTROLS).with_columns(
                model=pl.lit("USD only: all controls")
            ),
            year_index(table, ALL_CONTROLS).with_columns(
                model=pl.lit("All currencies: all controls")
            ),
        ]
    )
    _q = (
        table.group_by("year")
        .agg(
            p10=pl.col("log_price").exp().quantile(0.10),
            p50=pl.col("log_price").exp().quantile(0.50),
            p90=pl.col("log_price").exp().quantile(0.90),
        )
        .sort("year")
    )
    percentiles = _q.with_columns(
        (100 * pl.col(c) / pl.col(c).first()).alias(c) for c in ("p10", "p50", "p90")
    ).unpivot(index="year", variable_name="percentile", value_name="index")
    return percentiles, usd_index, usd_reviews


@app.cell
def _(mo, percentiles, pl, px, usd_index, usd_reviews):
    _usd = px.line(
        usd_index,
        x="year",
        y="index",
        color="model",
        markers=True,
        labels={"index": "Price index (2010 = 100)", "year": "", "model": ""},
        title=f"Currency check: reviews priced in US dollars ({usd_reviews:,})",
    )
    _usd.add_hline(y=100, line_dash="dot", line_color="grey")
    _pct = px.line(
        percentiles,
        x="year",
        y="index",
        color="percentile",
        markers=True,
        labels={"index": "Index (2010 = 100)", "year": ""},
        title="10th, 50th and 90th percentiles of price per 100 g, 2010 = 100",
    )
    _pct.add_hline(y=100, line_dash="dot", line_color="grey")
    _last_year = usd_index["year"].max()
    _u = dict(
        usd_index.filter(pl.col("year") == _last_year)
        .select("model", "index")
        .iter_rows()
    )
    _p = dict(
        percentiles.filter(pl.col("year") == percentiles["year"].max())
        .select("percentile", "index")
        .iter_rows()
    )
    _usd_controls, _all_controls = (
        _u["USD only: all controls"],
        _u["All currencies: all controls"],
    )
    _usd_reading = (
        "Both sit on the same side of 100, so currency conversion is not "
        "what's behind the result."
        if (_usd_controls - 100) * (_all_controls - 100) > 0
        else "They fall on opposite sides of 100, so currency conversion "
        "matters to the like-for-like result: treat it with care."
    )
    _spread_reading = (
        "The dear end moved furthest: the spread **widened**, consistent "
        "with more premium lots entering the reviews rather than everything "
        "getting dearer."
        if _p["p90"] > _p["p50"] > _p["p10"]
        else "The percentiles did not fan out in order, so the spread did "
        "not simply widen."
    )
    mo.vstack(
        [
            _usd,
            _pct,
            mo.md(f"""
    **What it shows.** On US-dollar prices only, the {_last_year} index is
    {_u["USD only: year only"]:.0f} before controls and
    **{_u["USD only: all controls"]:.0f}** with them (all currencies:
    {_u["All currencies: all controls"]:.0f}). {_usd_reading}

    By the last year the 10th percentile is at **{_p["p10"]:.0f}**, the
    median at **{_p["p50"]:.0f}** and the 90th at **{_p["p90"]:.0f}**
    (2010 = 100). {_spread_reading}
    """),
        ]
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 8b. Does the answer hold for the median?

    **Why we're looking.** Sections 5 to 7 model the *average* of log price,
    which turned back is the geometric mean. Section 1's headline is the
    **median**. The two are close but not the same: in the last year the
    raw geometric-mean index and the raw median index differ (section 5's
    table). So check the conclusion on the median directly.

    **Method: median regression (quantile regression at the 50th
    percentile).** Ordinary least squares picks the line that minimises the
    *squared* distances to the data, which is why it tracks the mean.
    Median regression minimises the *absolute* distances instead, which
    makes it track the median, so an extreme price pulls it no harder than
    any other price above the line. With the same year dummies and controls
    as section 5, each year's effect is the change in the median price of a
    like-for-like coffee.

    **Intervals: a roaster bootstrap.** statsmodels' intervals for median
    regression treat reviews as independent, which (as section 5 explained)
    is overconfident when one roaster prices many coffees. Instead we
    resample whole roasters 100 times, refit each time, and take the middle
    95% of the year effects. That takes under a minute. A few resamples may
    stop at the iteration limit; with 100 draws that barely moves the
    percentiles.
    """)
    return


@app.cell
def _(ALL_CONTROLS, pl, quantile_index, table, year_index):
    median_check = pl.concat(
        [
            quantile_index(table).with_columns(model=pl.lit("Median, year only")),
            quantile_index(table, ALL_CONTROLS, bootstrap=100, seed=0).with_columns(
                model=pl.lit("Median, all controls")
            ),
            year_index(table, ALL_CONTROLS).with_columns(
                model=pl.lit("Geometric mean, all controls (section 5)")
            ),
        ]
    )
    return (median_check,)


@app.cell
def _(interval_reading, median_check, mo, pl, px):
    _chart = px.line(
        median_check,
        x="year",
        y="index",
        color="model",
        markers=True,
        labels={"index": "Price index (2010 = 100)", "year": "", "model": ""},
        title="The like-for-like index for the median",
    )
    _chart.add_hline(y=100, line_dash="dot", line_color="grey")
    _last = median_check.filter(pl.col("year") == median_check["year"].max())
    _by = {row["model"]: row for row in _last.iter_rows(named=True)}
    _raw = _by["Median, year only"]
    _held = _by["Median, all controls"]
    _ols = _by["Geometric mean, all controls (section 5)"]
    _reading = {
        "below": "significantly **below** 2010's level",
        "includes": "not distinguishable from 2010's level",
        "above": "significantly **above** 2010's level",
    }[interval_reading(_held["low"], _held["high"])]
    mo.vstack(
        [
            _chart,
            mo.md(f"""
    **What it shows.** With only year effects, median regression gives a
    {_raw["year"]} index of **{_raw["index"]:.0f}**, the raw median's rise.
    Holding every control fixed, the median index is
    **{_held["index"]:.0f}** (95% bootstrap interval {_held["low"]:.0f} to
    {_held["high"]:.0f}), {_reading}; the geometric-mean model from section
    5 gives {_ols["index"]:.0f}. {"Both put like-for-like prices at or below 2010's level, so the answer is the same for the median: the mix, not like-for-like prices, drove its rise." if max(_held["index"], _ols["index"]) <= 100 else "The two models differ on whether like-for-like prices rose, so the median and the geometric mean tell different stories here."}
    """),
        ]
    )
    return


@app.cell
def _(mo):
    mo.md(r"""
    ## 9. What we learned, and what's still open
    """)


@app.cell
def _(
    decomposition,
    interval_reading,
    last_year,
    median_check,
    mo,
    nested,
    pl,
    raw_rise,
    step_order,
    within,
):
    _with = dict(
        decomposition.filter(pl.col("version") == "With rating")
        .select("part", "percent")
        .iter_rows()
    )
    _without = dict(
        decomposition.filter(pl.col("version") == "Without rating")
        .select("part", "percent")
        .iter_rows()
    )
    _full = nested.filter(
        (pl.col("year") == last_year) & (pl.col("step") == step_order[-1])
    ).row(0, named=True)
    _fe = within.filter(
        (pl.col("year") == last_year) & pl.col("model").str.contains("fixed")
    ).row(0, named=True)
    # Read each like-for-like index's interval on its own, then combine.
    _readings = {
        "below": "significantly **below** 2010's level",
        "includes": "not distinguishable from 2010's level",
        "above": "significantly **above** 2010's level",
    }
    _full_says = interval_reading(_full["low"], _full["high"])
    _fe_says = interval_reading(_fe["low"], _fe["high"])
    if "above" not in (_full_says, _fe_says):
        _verdict = "like-for-like coffee **did not get dearer**"
    elif _full_says == _fe_says == "above":
        _verdict = "like-for-like coffee **also got dearer**, though less"
    else:
        _verdict = "whether like-for-like coffee got dearer depends on the model"
    _share = dict(
        decomposition.filter(pl.col("version") == "With rating")
        .select("part", "share")
        .iter_rows()
    )
    _offset = (
        f"; the move to Taiwanese roasters pulled the other way "
        f"({_share['roaster_country']:.0f}%)"
        if _share["roaster_country"] < 0
        else f", and the move to Taiwanese roasters {_share['roaster_country']:.0f}%"
    )
    _median = median_check.filter(
        (pl.col("year") == last_year) & (pl.col("model") == "Median, all controls")
    ).row(0, named=True)
    _same_sign = _with["unexplained"] * _without["unexplained"] > 0
    _rating_note = (
        "the same sign, so the conclusion doesn't hang on rating"
        if _same_sign
        else "a different sign, so the conclusion depends on whether rating "
        "is treated as quality or as the scale drifting"
    )
    mo.md(f"""
    **The answer.** The median real price per 100 g of reviewed coffee rose
    {raw_rise:.0f}% from 2010 to {last_year}, but {_verdict}. Holding
    origin, roaster country, pack size, variety, process, roast and rating
    fixed, the {last_year} index is {_full["index"]:.0f} (95% interval
    {_full["low"]:.0f} to {_full["high"]:.0f}; 2010 = 100), {_readings[_full_says]}.
    Within the same roasters it is {_fe["index"]:.0f} ({_fe["low"]:.0f} to
    {_fe["high"]:.0f}), {_readings[_fe_says]}. For the median itself
    (section 8b) the like-for-like index is {_median["index"]:.0f}
    ({_median["low"]:.0f} to {_median["high"]:.0f}),
    {_readings[interval_reading(_median["low"], _median["high"])]}. The
    outliers (section 2b) don't change this: without them the median still
    rose. The rise is mostly the
    **mix**. Of the change between 2010–13 and 2023–26, smaller bags of
    premium lots (pack size) account for {_share["pack"]:.0f}%, higher-rated
    coffees {_share["rating"]:.0f}%, and more Geisha and experimental
    processing {_share["variety_process"]:.0f}%{_offset}. Shares of a
    change can pass 100% when other parts pull the opposite way: here the
    unexplained part is {_share["unexplained"]:.0f}%.

    **Limits.**

    - This is one reviewer's selection of coffees, not the market. It
      describes what Coffee Review tasted.
    - Everything here is association, not cause. "Explained by pack size"
      means the change in pack sizes accounts for the change in price
      arithmetically, not that bags caused it.
    - Rating is partly the reviewer's scale drifting upward; without rating
      the unexplained part is {_without["unexplained"]:.0f}% rather than
      {_with["unexplained"]:.0f}%: {_rating_note}.
    - The process flags only see what titles and notes state, so they miss
      many coffees and understate process effects.
    - Inflation is US CPI; for non-US roasters it is applied after
      conversion to dollars.

    **Open questions for later M9 work.**

    - What is a rating point worth, and has that changed?
    - Which notes keywords carry a price premium once these controls are in?
    - Do origins differ in price like-for-like (Panama without Geisha)?
    - Quantile regression: is the widening spread itself a mix effect?
    """)


if __name__ == "__main__":
    app.run()
