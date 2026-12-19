import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="What does the Geisha name still buy?")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import plotly.graph_objects as go
    import polars as pl

    from coffee_review.analysis.geisha import (
        BOOTSTRAP_DRAWS,
        GROUPS,
        MIN_CELL,
        PERIODS,
        SPECS,
        TREND_CENTRE,
        WEIGHTINGS,
        cup_premiums,
        mix_decomposition,
        mix_shares,
        period_premiums,
        specification_table,
        trend,
        with_groups,
    )
    from coffee_review.analysis.price_trend import load_priced, model_table
    from coffee_review.dashboard.queries import connect

    return (
        BOOTSTRAP_DRAWS,
        GROUPS,
        MIN_CELL,
        PERIODS,
        Path,
        SPECS,
        TREND_CENTRE,
        WEIGHTINGS,
        connect,
        cup_premiums,
        go,
        load_priced,
        mix_decomposition,
        mix_shares,
        mo,
        model_table,
        os,
        period_premiums,
        pl,
        specification_table,
        trend,
        with_groups,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # What does the Geisha name still buy?

    Geisha (or Gesha) is a coffee variety famous for the prices its Panama
    lots fetch at auction. Over the years it spread: to other origins, and to
    roasters far from the US. This notebook asks what the name still buys a
    roaster, in price and in the cup, and how that changed.

    Two stories could explain a shrinking Geisha premium:

    - **The novelty wears off.** Each kind of Geisha earns less over its
      ordinary neighbours than it used to.
    - **The label spreads.** Each kind earns what it always did, but the mix
      moved toward kinds that earn less, so the average falls.

    **Method.** Prices are real US dollars per 100 g. Every premium comes from
    the price analysis' model M: log price on year, origin, roaster country,
    bag size, variety and process flags, roast and rating, with standard
    errors clustered by roaster (a roaster's coffees share a pricing policy).
    A premium of +50% means a Geisha costs 50% more than a like-for-like
    non-Geisha. Ranges are 95% intervals.

    Every number in the text is computed from the gold tables. Titles and
    roasters may appear; review text never does.
    """)


@app.cell
def _(Path, connect, load_priced, model_table, os, with_groups):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    table = with_groups(model_table(load_priced(_con)))
    _con.close()
    return (table,)


@app.cell
def _(pl):
    def span(row: dict, key: str = "premium") -> str:
        """``+131% (+83% to +191%)`` from a row with key, low and high."""
        low = row["low" if key == "premium" else f"{key}_low"]
        high = row["high" if key == "premium" else f"{key}_high"]
        return f"{row[key]:+.0%} ({low:+.0%} to {high:+.0%})"

    def row_of(frame: pl.DataFrame, **match: object) -> dict:
        """The one row matching every column = value."""
        found = frame.filter(*(pl.col(k) == v for k, v in match.items()))
        return found.row(0, named=True)

    def start(label: str) -> int:
        return int(label[:4])

    def middle(label: str) -> float:
        first = int(label[:4])
        return (first + first // 100 * 100 + int(label[-2:])) / 2

    return middle, row_of, span, start


@app.cell
def _(mo, table):
    _geishas = int(table["geisha"].sum())
    mo.md(f"""
    **The data.** {table.height:,} priced reviews from
    {table["year"].min()} to {table["year"].max()}, of which {_geishas:,}
    are Geishas: the title or the notes name the variety, as "Geisha" or
    "Gesha". A coffee sold under the name counts, wherever it grew.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 1. The headline: the premium, pooled

    **Why.** The number the question starts from: one Geisha premium per
    period, all Geishas together.

    **Method.** Model M with a Geisha indicator per period (2010–15, 2016–19,
    2020–22, 2023–26). A second fit draws the premium as a straight line in
    time and reports how much the Geisha price ratio changes a decade.
    """)


@app.cell
def _(go, period_premiums, table, trend):
    pooled = period_premiums(table, by_group=False)
    line = trend(table)
    _figure = go.Figure(
        go.Scatter(
            x=pooled["period"],
            y=pooled["premium"],
            mode="markers",
            error_y={
                "type": "data",
                "symmetric": False,
                "array": (pooled["high"] - pooled["premium"]).to_list(),
                "arrayminus": (pooled["premium"] - pooled["low"]).to_list(),
            },
            name="Geisha premium",
        )
    )
    _figure.update_layout(
        template="plotly_white",
        xaxis_title="Period",
        yaxis_title="Premium over a like-for-like non-Geisha",
        yaxis_tickformat="+.0%",
    )
    _figure
    return line, pooled


@app.cell
def _(TREND_CENTRE, line, mo, pooled, span):
    _first = pooled.row(0, named=True)
    _last = pooled.row(-1, named=True)
    if line["per_decade_high"] < 0:
        _sure = "The fall is clear of zero."
    elif line["per_decade_low"] > 0:
        _sure = "The rise is clear of zero."
    else:
        _sure = "The interval reaches zero, so the trend is suggestive, not certain."
    _then = (
        "That is the shrinking premium. The rest of the notebook asks what"
        " kind of shrinking it is."
        if _last["premium"] < _first["premium"]
        else "The pooled premium didn't shrink; the rest of the notebook looks"
        " at the kinds of Geisha behind it."
    )
    mo.md(f"""
    **Result.** Pooled, the Geisha premium was {span(_first)} in
    {_first["period"]} and {span(_last)} in {_last["period"]}. As a straight
    line it is {line["premium"]:+.0%} in {TREND_CENTRE}, and the Geisha price
    ratio changes by {span(line, "per_decade")} a decade.
    {_sure}

    {_then}
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 2. Who sells Geishas now

    **Why.** If the mix of Geishas changed, the pooled number compares
    different coffees in different periods.

    **Method.** Three kinds of Geisha: grown in **Panama**; grown elsewhere
    and **roasted in Taiwan**; grown elsewhere and roasted by **other
    roasters** (mostly in the US). Each kind's share of a period's Geishas.
    """)


@app.cell
def _(GROUPS, go, mix_shares, table):
    shares = mix_shares(table)
    _figure = go.Figure(
        [
            go.Bar(
                x=shares.filter(shares["group"] == group)["period"],
                y=shares.filter(shares["group"] == group)["share"],
                name=group,
            )
            for group in GROUPS
        ]
    )
    _figure.update_layout(
        template="plotly_white",
        barmode="stack",
        xaxis_title="Period",
        yaxis_title="Share of the period's Geishas",
        yaxis_tickformat=".0%",
    )
    _figure
    return (shares,)


@app.cell
def _(GROUPS, mo, pl, row_of, shares, table):
    _periods = shares["period"].unique(maintain_order=True).to_list()

    def _share(group: str, period: str) -> float:
        return float(row_of(shares, group=group, period=period)["share"])

    _late = (
        table.filter((pl.col("geisha") == 1) & (pl.col("period") == _periods[-1]))
        .group_by("origin")
        .len()
        .sort("len", descending=True)
        .head(4)
    )
    _origins = ", ".join(f"{o} ({n})" for o, n in _late.iter_rows())
    _so = (
        "So the pooled premium of the first period is mostly about Panama,"
        " and of the last mostly about everyone else."
        if _share(GROUPS[0], _periods[0]) > 0.5 > _share(GROUPS[0], _periods[-1])
        else "The pooled premium mixes the kinds differently in each period."
    )
    mo.md(f"""
    **Result.** Panama grew {_share(GROUPS[0], _periods[0]):.0%} of the
    Geishas in {_periods[0]} and {_share(GROUPS[0], _periods[-1]):.0%} in
    {_periods[-1]}. Geishas from elsewhere roasted in Taiwan went from
    {_share(GROUPS[1], _periods[0]):.0%} to {_share(GROUPS[1], _periods[-1]):.0%}.
    The commonest origins of {_periods[-1]}'s Geishas: {_origins}.

    {_so}
    """)


@app.cell
def _(MIN_CELL, mo):
    mo.md(rf"""
    ## 3. The premium by kind

    **Why.** If each kind kept its premium, the shrinking is the mix.

    **Method.** Model M with one Geisha indicator per kind and period. A
    kind's period with fewer than {MIN_CELL} Geishas merges with the next
    (the last with the one before), so no premium rests on a handful of
    coffees. Panama's ordinary coffees set its baseline through the origin
    term, across all years, so the few recent non-Geisha Panamas don't carry
    it alone.
    """)


@app.cell
def _(GROUPS, go, middle, period_premiums, table):
    groups = period_premiums(table)
    _figure = go.Figure()
    for _group in GROUPS:
        _rows = groups.filter(groups["group"] == _group)
        if _rows.height == 0:
            continue
        _figure.add_trace(
            go.Scatter(
                x=[middle(label) for label in _rows["period"]],
                y=_rows["premium"],
                text=_rows["period"],
                mode="lines+markers",
                name=_group,
                error_y={
                    "type": "data",
                    "symmetric": False,
                    "array": (_rows["high"] - _rows["premium"]).to_list(),
                    "arrayminus": (_rows["premium"] - _rows["low"]).to_list(),
                },
                hovertemplate="%{text}: %{y:+.0%}<extra></extra>",
            )
        )
    _figure.update_layout(
        template="plotly_white",
        xaxis_title="Period (midpoint)",
        yaxis_title="Premium over a like-for-like non-Geisha",
        yaxis_tickformat="+.0%",
    )
    _figure
    return (groups,)


@app.cell
def _(GROUPS, PERIODS, groups, mo, span):
    def _ends(group: str) -> str:
        rows = groups.filter(groups["group"] == group)
        first, last = rows.row(0, named=True), rows.row(-1, named=True)
        return (
            f"{span(first)} in {first['period']} and {span(last)} in {last['period']}"
        )

    _base = {p.label for p in PERIODS}
    _merged = [
        f"{row['group']} {row['period']}"
        for row in groups.iter_rows(named=True)
        if row["period"] not in _base
        and not row["period"].startswith(PERIODS[-1].label[:5])
    ]
    mo.md(f"""
    **Result.**

    - **Panama:** {_ends(GROUPS[0])}.
    - **Elsewhere, roasted in Taiwan:** {_ends(GROUPS[1])}.
    - **Elsewhere, other roasters:** {_ends(GROUPS[2])}.

    Merged for being thin: {", ".join(_merged) or "none"}.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 4. Mix or fading?

    **Why.** The direct test of the two stories.

    **Method.** Build each period's pooled premium from the kinds: the
    premiums weighted by each kind's share of the period's Geishas (the
    *observed* line). Then hold the shares fixed (the *fixed-mix* line).
    Against the first period, the change in the observed premium splits
    exactly in two: the change *within* kinds (how the fixed-mix line moved)
    and the change from the *mix* (the rest). Intervals come from resampling
    whole roasters and refitting each time.

    Which mix to hold fixed is a choice, and it can matter: a kind that grew
    from nothing barely counts in the first period's mix and counts in full
    in the last period's. So the split is shown three ways: holding the first
    period's mix, the last period's, and the mean of the two.
    """)


@app.cell
def _(BOOTSTRAP_DRAWS, WEIGHTINGS, go, mix_decomposition, table):
    splits = {
        weights: mix_decomposition(table, draws=BOOTSTRAP_DRAWS, weights=weights)
        for weights in WEIGHTINGS
    }
    decomposition = splits["first"]
    _periods = decomposition["period"].to_list()
    _figure = go.Figure()
    for _frame, _part, _name in (
        (splits["first"], "observed", "Observed mix"),
        (splits["first"], "fixed_mix", f"{_periods[0]} mix held"),
        (splits["last"], "fixed_mix", f"{_periods[-1]} mix held"),
    ):
        _figure.add_trace(
            go.Scatter(
                x=_frame["period"],
                y=_frame[_part],
                mode="lines+markers",
                name=_name,
                error_y={
                    "type": "data",
                    "symmetric": False,
                    "array": (_frame[f"{_part}_high"] - _frame[_part]).to_list(),
                    "arrayminus": (_frame[_part] - _frame[f"{_part}_low"]).to_list(),
                },
            )
        )
    _figure.update_layout(
        template="plotly_white",
        xaxis_title="Period",
        yaxis_title="Pooled Geisha premium",
        yaxis_tickformat="+.0%",
    )
    _figure
    return decomposition, splits


@app.cell
def _(GROUPS, groups, mo, pl, pooled, row_of, shares, span, splits):
    _first = splits["first"].row(0, named=True)
    _ends = {w: frame.row(-1, named=True) for w, frame in splits.items()}
    _last = _ends["first"]
    _periods = splits["first"]["period"].to_list()
    _held_label = {
        "first": f"holding {_periods[0]}'s mix",
        "last": f"holding {_periods[-1]}'s mix",
        "average": "holding the mean of the two",
    }

    def _larger(end: dict) -> str:
        return "mix" if abs(end["mix"]) > abs(end["within"]) else "within"

    _rows = "\n".join(
        f"    | {_held_label[w].capitalize()} | {span(e, 'mix')} | {span(e, 'within')} |"
        for w, e in _ends.items()
    )
    _verdicts = {w: _larger(e) for w, e in _ends.items()}
    _average = _ends["average"]
    if set(_verdicts.values()) == {"mix"}:
        split_story = "mostly the mix, whichever period's mix is held fixed"
    elif set(_verdicts.values()) == {"within"}:
        split_story = (
            "mostly a fading within the kinds, whichever period's mix is held"
            " fixed"
        )
    else:
        split_story = (
            "mostly the mix on average, though holding the last period's mix"
            " makes the fading within kinds the larger part"
            if _verdicts["average"] == "mix"
            else "mostly a fading within the kinds on average, though holding"
            " the first period's mix makes the mix the larger part"
        )

    def _trend(group: str) -> tuple[float, float]:
        rows = groups.filter(pl.col("group") == group)
        return float(rows["premium"][0]), float(rows["premium"][-1])

    _taiwan = GROUPS[1]
    _taiwan_share = (
        row_of(shares, group=_taiwan, period=_periods[0])["share"],
        row_of(shares, group=_taiwan, period=_periods[-1])["share"],
    )
    _why = ""
    if groups.filter(pl.col("group") == _taiwan).height:
        _t0, _t1 = _trend(_taiwan)
        if _t1 < _t0 and _taiwan_share[1] > _taiwan_share[0]:
            _why = (
                "Why the weighting matters here: the kind that faded is the one"
                " the market moved to. Geishas from elsewhere roasted in Taiwan"
                f" went from {_t0:+.0%} to {_t1:+.0%}, and from"
                f" {_taiwan_share[0]:.0%} of the Geishas to"
                f" {_taiwan_share[1]:.0%}. The first period's mix barely sees"
                " their fade; the last period's counts it in full."
            )
    _both_fall = (
        pooled["premium"][-1] < pooled["premium"][0]
        and _last["observed"] < _first["observed"]
    )
    mo.md(
        f"""
    **Result.** Built from the kinds, the pooled premium went from
    {_first["observed"]:+.0%} in {_first["period"]} to {_last["observed"]:+.0%}
    in {_last["period"]}: a change of {span(_last, "change")}. Split three ways:

    | Mix held fixed | From the mix | Within kinds |
    |---|---|---|
"""
        + _rows
        + f"""

    The change is {split_story}. {_why}

    **Why this pooled premium differs from section 1's.** Section 1 fits one
    Geisha term for all kinds, so Panama's origin term absorbs part of its
    Geishas' premium (most Panamas are Geishas): its {_first["period"]}
    premium is {pooled["premium"][0]:+.0%}, against {_first["observed"]:+.0%}
    here, where Panama's baseline comes from its non-Geishas only.
    {"Both fall; this one is the like-for-like average." if _both_fall else "This one is the like-for-like average."}
    """
    )
    return (split_story,)


@app.cell
def _(mo):
    mo.md(r"""
    ## 5. Within roaster

    **Why.** Roasters differ in price level: a Taiwanese and a US roaster
    price differently whatever they sell, and a roaster that sells Geishas
    may be dear across the board. Comparing a Geisha only with the same
    roaster's other coffees removes both.

    **Method.** Model M with a term per roaster. Only roasters that sell
    Geishas and other coffees can say anything.
    """)


@app.cell
def _(groups, period_premiums, pl, table):
    within = period_premiums(table, roaster_effects=True)
    both_sellers = (
        table.group_by("period", "roaster")
        .agg(
            geisha=pl.col("geisha").max(),
            other=(1 - pl.col("geisha")).sum(),
        )
        .filter((pl.col("geisha") == 1) & (pl.col("other") > 0))
        .group_by("period")
        .agg(roasters=pl.len())
        .sort("period")
    )
    compared = groups.select("group", "period", "flagged", base="premium").join(
        within.select("group", "period", within_roaster="premium"),
        on=["group", "period"],
        how="left",
    )
    compared.with_columns(pl.col("base", "within_roaster").round(2)), both_sellers
    return both_sellers, compared


@app.cell
def _(both_sellers, compared, mo, pl):
    _gaps = compared.with_columns(gap=pl.col("within_roaster") - pl.col("base")).filter(
        pl.col("gap").is_not_nan()
    )
    _widest = _gaps.sort(pl.col("gap").abs(), descending=True).row(0, named=True)
    _counts = ", ".join(f"{p}: {n}" for p, n in both_sellers.iter_rows())
    _lower = _gaps.filter(pl.col("gap") < 0).height
    mo.md(f"""
    **Result.** Roasters selling both, by period: {_counts}. Within roaster,
    {_lower} of {_gaps.height} premiums are lower than in the base model. The
    widest gap is {_widest["group"]} in {_widest["period"]}:
    {_widest["base"]:+.0%} in the base model, {_widest["within_roaster"]:+.0%}
    within roaster. Where the within-roaster premium is lower, part of the
    base premium is the roaster: the shops that sell Geishas are dear for
    everything.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 6. Price beside the cup

    **Why.** A Geisha may cost more because it tastes better. The base model
    holds rating fixed, so its premium is the part the score doesn't
    explain: the price of the name. Without rating it is the total.

    **Method.** The cup premium: how much higher Geishas score than
    like-for-like coffees, fitted on year, origin, roaster country, roast and
    the other variety and process flags. In two units: points, and the
    rating's percentile within its year. Percentiles make periods comparable,
    because the rating scale drifted up and bunched together.
    """)


@app.cell
def _(cup_premiums, groups, period_premiums, pl, specification_table, table):
    cup = cup_premiums(table)
    specs = specification_table(table)
    _total = specs.filter(pl.col("spec") == "without rating").select(
        "group", "period", total="premium"
    )
    beside = (
        groups.select("group", "period", "flagged", name="premium")
        .join(_total, on=["group", "period"], how="left")
        .join(
            cup.select("group", "period", "points_gap", "pct_gap"),
            on=["group", "period"],
            how="left",
        )
    )
    _spread = table.group_by("period").agg(
        p10=pl.col("rating").quantile(0.1), p90=pl.col("rating").quantile(0.9)
    )
    spread = _spread.sort("period")
    beside.with_columns(
        pl.col("name", "total").round(2), pl.col("points_gap", "pct_gap").round(1)
    )
    return beside, cup, specs, spread


@app.cell
def _(GROUPS, beside, mo, pl, spread):
    import math

    def _ends(group: str, key: str) -> tuple[float, float, str, str]:
        rows = beside.filter(pl.col("group") == group)
        return rows[key][0], rows[key][-1], rows["period"][0], rows["period"][-1]

    _lines = []
    for _group in GROUPS:
        if beside.filter(pl.col("group") == _group).height == 0:
            continue
        _p0, _p1, _a, _b = _ends(_group, "points_gap")
        _q0, _q1, _, _ = _ends(_group, "pct_gap")
        _n1 = _ends(_group, "name")[1]
        _t1 = _ends(_group, "total")[1]
        _lines.append(
            f"- **{_group}:** {_p0:+.1f} points in {_a}, {_p1:+.1f} in {_b};"
            f" in percentiles {_q0:+.0f} then {_q1:+.0f}. Price premium in {_b}:"
            f" {_t1:+.0%} in all, {_n1:+.0%} beyond what the score explains."
        )
    _first, _last = spread.row(0, named=True), spread.row(-1, named=True)
    _kept = [
        math.log1p(_ends(g, "name")[1]) / math.log1p(_ends(g, "total")[1])
        for g in GROUPS
        if beside.filter(pl.col("group") == g).height and _ends(g, "total")[1] > 0
    ]
    kept_share = min(_kept) if _kept else float("nan")
    _beyond = (
        f"Holding the score fixed keeps {min(_kept):.0%} to {max(_kept):.0%}"
        " of the latest premiums (on the log scale): the name is priced well"
        " beyond the cup."
        if _kept and min(_kept) > 0.5
        else "For some kinds, much of the price premium is the better score."
    )
    _higher = (
        "Geishas score higher than like-for-like coffees"
        if (beside["pct_gap"] > 0).all()
        else "The cup gap against like-for-like coffees, by kind"
    )
    _narrower = (_last["p90"] - _last["p10"]) < (_first["p90"] - _first["p10"])
    _scale = (
        "The rating scale bunched up, so a gap in points shrinks even when"
        " Geishas stand as far above the rest as before; the percentile gap is"
        " the fairer comparison over time."
        if _narrower
        else "The rating scale didn't bunch up, so points and percentiles tell"
        " the same story."
    )
    mo.md(
        f"**Result.** {_higher}:\n\n"
        + "\n".join(_lines)
        + f"""

    The middle 80% of ratings ran {_first["p10"]:.0f}–{_first["p90"]:.0f} in
    {_first["period"]} and {_last["p10"]:.0f}–{_last["p90"]:.0f} in
    {_last["period"]}. {_scale}

    {_beyond}
    """
    )
    return (kept_share,)


@app.cell
def _(mo):
    mo.md(r"""
    ## 7. How sure

    **Why.** A premium that moves a lot when one modelling choice changes
    shouldn't be quoted alone.

    **Method.** Every kind's premium under seven specifications: the base
    model; without rating (the total premium); rating as a curve and bag size
    in bands; within roaster; a median regression (not pulled by extreme
    prices); Panama's Geishas measured against all of Central America's
    other coffees rather than Panama's few; and without the Ethiopian
    "Gesha" coffees (named after the forest the variety came from, so the
    label is the least certain). A dash means that specification merged the
    cell differently.
    """)


@app.cell
def _(GROUPS, SPECS, pl, specs, start):
    spec_wide = (
        specs.with_columns(pl.col("premium").round(2))
        .pivot(on="spec", index=["group", "period"], values="premium")
        .with_columns(
            _order=pl.col("group").replace_strict(
                {g: i for i, g in enumerate(GROUPS)}, return_dtype=pl.Int64
            ),
            _start=pl.col("period").map_elements(start, return_dtype=pl.Int64),
        )
        .sort("_order", "_start")
        .select("group", "period", *SPECS)
    )
    spec_wide
    return (spec_wide,)


@app.cell
def _(GROUPS, SPECS, mo, period_premiums, pl, spec_wide, specs, table):
    _lines = []
    for _group in GROUPS:
        _rows = spec_wide.filter(pl.col("group") == _group)
        if _rows.height == 0:
            continue
        _last = _rows.row(-1, named=True)
        _values = [_last[s] for s in SPECS if _last[s] is not None]
        _lines.append(
            f"- **{_group}, {_last['period']}:** {min(_values):+.0%} to"
            f" {max(_values):+.0%} across the specifications."
        )
    _not_taiwan = period_premiums(
        table.filter(pl.col("roaster_country") != "Taiwan"), by_group=False
    )
    _a, _b = _not_taiwan.row(0, named=True), _not_taiwan.row(-1, named=True)
    _ethiopian = specs.filter(pl.col("spec") == "without Ethiopian Geishas")
    _rest = table.filter(
        (pl.col("roaster_country") != "Taiwan") & (pl.col("geisha") == 1)
    )
    _panama_share = (
        _rest.group_by("period")
        .agg((pl.col("group") == GROUPS[0]).mean().alias("share"))
        .sort("period")["share"]
    )
    if _b["premium"] < _a["premium"] and _panama_share[-1] < _panama_share[0]:
        _why = (
            "So the pooled fall survives without Taiwan: there too the mix"
            f" moved away from Panama, whose share of the Geishas went from"
            f" {_panama_share[0]:.0%} to {_panama_share[-1]:.0%}. The Taiwanese"
            " market is one part of the mix shift, Panama's shrinking share"
            " the other."
        )
    elif _b["premium"] < _a["premium"]:
        _why = (
            "So the pooled premium falls without Taiwan too, though not through"
            " a shrinking Panama share."
        )
    else:
        _why = (
            "Without Taiwan the pooled premium doesn't fall, so the Taiwanese"
            " market is what moves the pooled number."
        )
    _held = []
    for _spec in SPECS:
        _latest = (
            specs.filter(pl.col("spec") == _spec)
            .group_by("group", maintain_order=True)
            .agg(pl.col("premium").last())
        )
        _rank = _latest.sort("premium", descending=True)["group"].to_list()
        _held.append(_rank[0] == GROUPS[0] and _rank[-1] == GROUPS[1])
    _order = (
        "In every specification Panama's latest premium is the largest and"
        " the Geishas from elsewhere roasted in Taiwan have the smallest."
        if all(_held)
        else f"Panama largest and Taiwan-roasted smallest holds in {sum(_held)}"
        f" of {len(SPECS)} specifications."
    )
    _merges = set(_ethiopian["period"]) != set(
        specs.filter(pl.col("spec") == "base")["period"]
    )
    mo.md(
        "**Result.** The latest period's premium for each kind:\n\n"
        + "\n".join(_lines)
        + f"""

    {_order}

    A check that can look like a disagreement: leave out the Taiwanese
    roasters and pool the rest (section 1's model), and the Geisha premium
    goes from {_a["premium"]:+.0%} in {_a["period"]} to {_b["premium"]:+.0%}
    in {_b["period"]}. {_why} This notebook believes the by-kind premiums of
    section 3, because they don't depend on how the kinds are mixed.

    Without the Ethiopian Geishas, {_ethiopian["flagged"].sum():,} Geishas
    remain.{" Their removal thins some cells enough to merge differently, which is why that column has dashes." if _merges else ""}
    """
    )


@app.cell
def _(mo):
    mo.md(r"""
    ## 8. Other novelties: anaerobic and experimental processing

    **Why.** Does a newer novelty premium fade the same way?

    **Method.** The same pooled model for coffees processed anaerobically
    and for other experimental processes (the flags of the price analysis).
    They are recent, so the early periods merge.
    """)


@app.cell
def _(period_premiums, pl, table):
    novelty = pl.concat(
        [
            period_premiums(table, flag, by_group=False).select(
                pl.lit(flag).alias("process"), pl.all().exclude("group")
            )
            for flag in ("anaerobic", "experimental")
        ]
    )
    novelty.with_columns(pl.col("premium", "low", "high").round(2))
    return (novelty,)


@app.cell
def _(mo, novelty, pl, span):
    def _say(process: str) -> str:
        rows = novelty.filter(pl.col("process") == process)
        parts = [f"{span(r)} in {r['period']}" for r in rows.iter_rows(named=True)]
        return " and ".join(parts)

    def _overlap(process: str) -> bool:
        rows = novelty.filter(pl.col("process") == process)
        return bool(rows["low"].max() <= rows["high"].min())

    _verdicts = [
        f"{process}: {'the intervals overlap, so no clear change' if _overlap(process) else 'the periods differ clearly'}"
        for process in ("anaerobic", "experimental")
    ]
    mo.md(f"""
    **Result.** Anaerobic coffees: {_say("anaerobic")}. Experimental
    processes: {_say("experimental")}. Between the periods, for
    {"; for ".join(_verdicts)}.
    """)


@app.cell
def _(GROUPS, cup, groups, kept_share, mo, split_story):
    _scores = (
        "Geishas still score higher"
        if (cup["pct_gap"] > 0).all()
        else "Not every kind of Geisha scores higher"
    )
    _beyond = (
        "most of the price premium survives holding the score fixed"
        if kept_share > 0.5
        else "for some kinds much of the price premium is the better score"
    )

    def _last(group: str) -> str:
        rows = groups.filter(groups["group"] == group)
        return f"{rows['premium'][-1]:+.0%}" if rows.height else "n/a"

    mo.md(f"""
    ## 9. What it means for a buyer

    Today the Geisha premium over a like-for-like coffee is
    {_last(GROUPS[0])} in Panama, {_last(GROUPS[2])} for other origins sold
    by roasters outside Taiwan, and {_last(GROUPS[1])} for other origins
    sold by Taiwanese roasters. The shrinking average is {split_story} (section 4).
    {_scores}, and {_beyond} (section 6).

    ## What this can't say

    - **Coffee Review's selection.** These are coffees roasters sent for
      review, at the prices they reported, not the market.
    - **The label as marketed.** A coffee counts as Geisha when its title or
      notes say so; the variety isn't checked.
    - **Not causal.** A Geisha premium is a difference between like-for-like
      coffees, not proof the variety causes the price.
    - **Taiwanese prices** are home-market prices converted to US dollars,
      not what a US buyer would pay.
    """)


if __name__ == "__main__":
    app.run()
