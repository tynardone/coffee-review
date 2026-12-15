import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="Flavour families from embeddings")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import plotly.express as px
    import polars as pl
    from sklearn.decomposition import PCA
    from sklearn.manifold import TSNE
    from sklearn.metrics import adjusted_rand_score
    from sklearn.preprocessing import normalize

    from coffee_review.analysis.embeddings import (
        MODEL,
        embed_notes,
        fastembed_embedder,
        load_tasting_notes,
    )
    from coffee_review.analysis.flags import FLAGS, price_flags
    from coffee_review.analysis.flavour import (
        COHERENT,
        DISSOLVING,
        STABLE,
        ari_reading,
        cluster,
        cluster_quality,
        cluster_stability,
        cramers_v,
        k_scores,
        keyword_matrix,
        load_context,
        load_structure_words,
        load_tasting_keywords,
        reduce,
        stability_scan,
        top_keywords,
    )
    from coffee_review.config import Settings
    from coffee_review.dashboard.queries import connect
    from coffee_review.storage.clean_store import open_clean_store

    return (
        COHERENT,
        DISSOLVING,
        FLAGS,
        MODEL,
        PCA,
        Path,
        STABLE,
        Settings,
        TSNE,
        adjusted_rand_score,
        ari_reading,
        cluster,
        cluster_quality,
        cluster_stability,
        connect,
        cramers_v,
        embed_notes,
        fastembed_embedder,
        k_scores,
        keyword_matrix,
        load_context,
        load_structure_words,
        load_tasting_keywords,
        load_tasting_notes,
        mo,
        normalize,
        np,
        open_clean_store,
        os,
        pl,
        price_flags,
        px,
        reduce,
        stability_scan,
        top_keywords,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # Flavour families from embeddings

    The keyword notebook (`flavour_clusters.py`) grouped coffees into
    **flavour families** from the keywords in their tasting notes. Those
    families depend on how the keywords are extracted: which phrases are
    kept, which words are dropped, how near-synonyms are treated. This
    notebook groups the same coffees a second, independent way, from what
    each note *means*, and compares the two.

    Each section says why we're looking, what the method does, shows the
    evidence, says what it shows, and says what that justifies next. Every
    number in the text is computed, so it stays true when the pipeline is
    re-run.

    Only keywords, counts, titles and roaster names appear here: review text
    never does. The embeddings are computed on this machine and cached in
    `data/embeddings/`, which git ignores.
    """)


@app.cell
def _(MODEL, mo):
    mo.md(rf"""
    ## 1. The question

    **Why we're looking.** If two methods that read the notes in very
    different ways find similar families, the families are probably in the
    coffees' descriptions, not in our method. If they don't, the keyword
    families may be an artefact of the keyword extraction.

    **Method.** A **sentence embedding** turns a whole note into a list of
    numbers (a vector) such that notes meaning similar things get vectors
    pointing in similar directions. Unlike keywords, it reads every word,
    word order and all, and it knows that "cocoa" and "chocolate" are close
    without being told. The model is `{MODEL}`, a small English model run
    locally. It was trained on general web text, not coffee writing, so it
    has its own blind spots.

    The rest is the keyword notebook's machinery, unchanged: the same
    coffees, the same rule for the number of families, the same two
    methods, the same grades, the same era check. Families are named and
    graded for coherence from their coffees' *keywords*, so a name means
    the same thing in both notebooks.
    """)


@app.cell
def _(
    Path,
    Settings,
    connect,
    keyword_matrix,
    load_context,
    load_structure_words,
    load_tasting_keywords,
    load_tasting_notes,
    open_clean_store,
    os,
):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    cache_path = _root / "data/embeddings/tasting_notes.parquet"
    _con = connect(gold_path)
    pairs = load_tasting_keywords(_con)
    context = load_context(_con)
    green_slugs = set(
        _con.sql("select slug from reviews where coalesce(sold_green, false)")
        .pl()["slug"]
        .to_list()
    )
    _con.close()
    matrix = keyword_matrix(pairs)
    structure_words = load_structure_words()
    _clean = open_clean_store(Settings())
    notes = load_tasting_notes(_clean)
    _clean.close()
    return (
        cache_path,
        context,
        green_slugs,
        matrix,
        notes,
        pairs,
        structure_words,
    )


@app.cell
def _(MODEL, cache_path, embed_notes, fastembed_embedder, matrix, notes):
    # The model is loaded only if some coffee isn't cached yet.
    _cached = {"embedder": None}

    def _embed(texts):
        if _cached["embedder"] is None:
            _cached["embedder"] = fastembed_embedder(MODEL)
        return _cached["embedder"](texts)

    raw = embed_notes(notes, matrix.slugs, embed=_embed, model=MODEL, cache=cache_path)
    return (raw,)


@app.cell
def _(PCA, normalize, raw):
    # Reduced to 50 dimensions: Ward's tree and the stability checks stay
    # affordable, the smallest directions (mostly noise) are dropped, and
    # centring removes the direction every note shares. Rows are scaled to
    # length 1 again afterwards.
    pca = PCA(n_components=50, random_state=0).fit(raw)
    vectors = normalize(pca.transform(raw))
    return pca, vectors


@app.cell
def _(green_slugs, matrix, mo, notes, np, pca, pl, px, raw):
    _cumulative = np.cumsum(pca.explained_variance_ratio_)
    _left = set(notes["slug"].to_list()) - set(matrix.slugs)
    _few = len(_left & set(matrix.dropped))
    _green = len(_left & green_slugs)
    _none = len(_left) - _few - _green
    _reasons = [
        f"{_few:,} have fewer than 5 common keywords",
        f"{_green:,} were sold green (their notes describe the reviewer's own "
        "roast)",
    ] + ([f"{_none:,} have no common keyword at all"] if _none else [])
    _fig = px.line(
        pl.DataFrame(
            {"components": np.arange(1, len(_cumulative) + 1), "share": _cumulative}
        ),
        x="components",
        y="share",
        markers=True,
        title="Share of the embeddings' variance kept",
    )
    _fig.update_yaxes(tickformat=".0%")
    _kept = _cumulative[-1]
    _kept_text = (
        "most of it"
        if _kept >= 0.8
        else "less than half"
        if _kept < 0.5
        else "a little over half"
        if _kept < 0.6
        else "about two thirds"
        if _kept < 0.75
        else "about three quarters"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 2. The coffees and the vectors

    **Why we're looking.** A comparison is only fair on the same coffees.

    **Method.** The coffees are exactly the keyword notebook's:
    {len(matrix.slugs):,} roasted coffees whose tasting note has at least 5
    common keywords. {len(_left):,} other roasted reviews with a tasting note
    are left out here too, as there: {"; ".join(_reasons)}. Each note
    becomes a {raw.shape[1]}-number vector. These are reduced to 50
    dimensions with PCA, which keeps the stability checks affordable, drops
    the smallest directions (mostly noise), and removes the direction every
    note shares; each vector is then scaled to length 1, so distance
    measures direction of meaning.

    **What it shows.** The 50 components keep {_kept:.0%} of the
    embeddings' variance ({_kept_text}); the rest is spread over
    {raw.shape[1] - 50} smaller directions. The first component alone keeps
    {_cumulative[0]:.1%}.

    **So next.** How many families do these vectors support?
    """),
            _fig,
        ]
    )


@app.cell
def _(k_scores, pl, stability_scan, vectors):
    k_range = list(range(2, 21))
    scores = pl.concat(
        [
            k_scores(vectors, k_range, method=_m).with_columns(method=pl.lit(_n))
            for _m, _n in (("kmeans", "k-means"), ("ward", "Ward"))
        ]
    )
    scan = pl.concat(
        [
            stability_scan(vectors, k_range, method=_m).with_columns(
                method=pl.lit(_n)
            )
            for _m, _n in (("kmeans", "k-means"), ("ward", "Ward"))
        ]
    )
    return k_range, scan, scores


@app.cell
def _(STABLE, pl):
    def choose_k(scan: pl.DataFrame) -> int:
        """The largest k whose least stable k-means family is still stable."""
        ok = scan.filter(
            (pl.col("method") == "k-means") & (pl.col("min_stability") >= STABLE)
        )
        return int(ok["k"].max()) if ok.height else 2

    return (choose_k,)


@app.cell
def _(choose_k, scan):
    chosen_k = choose_k(scan)
    return (chosen_k,)


@app.cell
def _(STABLE, chosen_k, mo, pl, px, scan, scores):
    _fig_stab = px.line(
        scan,
        x="k",
        y="min_stability",
        color="method",
        markers=True,
        title="Stability of the least stable family (20 resamples)",
    )
    _fig_stab.add_hline(y=STABLE, line_dash="dot")
    _fig_stab.add_vline(x=chosen_k, line_dash="dash")
    _fig_sil = px.line(
        scores,
        x="k",
        y="silhouette",
        color="method",
        markers=True,
        title="Silhouette (higher is better; 1 = perfectly separated)",
    )
    _km = scan.filter(pl.col("method") == "k-means")
    _wd = scan.filter(pl.col("method") == "Ward")
    _sil = scores.filter(pl.col("method") == "k-means")["silhouette"]
    _sil_wd = scores.filter(pl.col("method") == "Ward")["silhouette"]

    def _at(frame, k):
        return float(frame.filter(pl.col("k") == k)["min_stability"][0])

    _passing = _km.filter(pl.col("min_stability") >= STABLE)["k"].to_list()
    _choice = (
        f"k-means' least stable family stays at or above {STABLE} up to "
        f"k = {chosen_k} ({_at(_km, chosen_k):.2f})"
        + (
            f", and at k = {chosen_k + 1} it falls to {_at(_km, chosen_k + 1):.2f}"
            if chosen_k + 1 in _km["k"].to_list()
            else ""
        )
        if _passing
        else f"no k passes {STABLE} for k-means (its best is "
        f"{_km['min_stability'].max():.2f}), so k = 2 is used as the smallest "
        "possible split"
    )
    _ward_ok = _wd.filter(pl.col("min_stability") >= STABLE)["k"].to_list()
    _ward_text = (
        f"Ward passes the same bar at k = {', '.join(map(str, _ward_ok))}"
        if _ward_ok
        else f"Ward's least stable family stays below {STABLE} at every k "
        f"(its best is {_wd['min_stability'].max():.2f})"
    )
    _shape = (
        "a **continuum with denser regions**, not islands, as with keywords"
        if _sil.max() < 0.1
        else "some real separation between groups"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 3. How many families?

    **Why we're looking.** Clustering always returns the number of families
    it's asked for; the data has to justify that number.

    **Method.** As in the keyword notebook: for every k from 2 to 20, both
    methods are scored by silhouette and by stability (resample the
    coffees, re-cluster, and check that each family comes back; the chart
    shows the least stable family). The rule: the largest k at which every
    k-means family comes back in at least {STABLE} of resamples.

    **What it shows.** The k-means silhouette runs from {_sil.min():.3f} to
    {_sil.max():.3f}, and Ward's from {_sil_wd.min():.3f} to
    {_sil_wd.max():.3f}: {_shape}. {_choice}. {_ward_text}.

    **So next.** We take **k = {chosen_k}** for both methods.
    """),
            _fig_stab,
            _fig_sil,
        ]
    )


@app.cell
def _(pl):
    def family_names(tops: pl.DataFrame, prefix: str, k: int) -> dict[int, str]:
        """Each family's short name: its letter and three top keywords."""
        names = {}
        for c in range(k):
            words = tops.filter(pl.col("cluster") == c).sort("rank")["keyword"]
            names[c] = f"{prefix}{c + 1}: " + (
                " · ".join(words.head(3).to_list()) or "(no distinctive keyword)"
            )
        return names

    return (family_names,)


@app.cell
def _(chosen_k, cluster, family_names, matrix, top_keywords, vectors):
    labels_em = cluster(vectors, chosen_k, method="kmeans")
    labels_wd = cluster(vectors, chosen_k, method="ward")
    tops_em = top_keywords(matrix, labels_em)
    tops_wd = top_keywords(matrix, labels_wd)
    names_em = family_names(tops_em, "E", chosen_k)
    names_wd = family_names(tops_wd, "W", chosen_k)
    return labels_em, labels_wd, names_em, names_wd, tops_em


@app.cell
def _(
    adjusted_rand_score,
    ari_reading,
    labels_em,
    labels_wd,
    mo,
    names_em,
    names_wd,
    np,
    pl,
    structure_words,
    tops_em,
):
    _table = tops_em.with_columns(
        family=pl.col("cluster").replace_strict(names_em),
        kind=pl.when(pl.col("keyword").is_in(list(structure_words)))
        .then(pl.lit("structure"))
        .otherwise(pl.lit("flavour")),
    ).select("family", "rank", "keyword", "kind", "share", "lift")
    _sizes = ", ".join(
        f"{names_em[c].split(':')[0]} {int(n):,}"
        for c, n in enumerate(np.bincount(labels_em))
    )
    ari_methods = float(adjusted_rand_score(labels_em, labels_wd))
    mo.vstack(
        [
            mo.md(f"""
    ## 4. The families

    **Why we're looking.** A family is only useful if we can say what it
    is.

    **Method.** Each family is named by the keywords its coffees use more
    than other coffees do (used by at least 10% of the family, scored by
    share × log lift, as in the keyword notebook). The embedding never saw
    these keywords; they only describe what it grouped.

    **What it shows.** k-means family sizes: {_sizes}. Names (top three
    keywords):

    {chr(10).join(f"- {n}" for n in names_em.values())}

    Ward's families, named the same way:

    {chr(10).join(f"- {n}" for n in names_wd.values())}

    The two methods agree at ARI = {ari_methods:.2f}
    ({ari_reading(ari_methods)} agreement; 1 is identical, 0 is chance).

    **So next.** Grade every family.
    """),
            _table,
        ]
    )
    return (ari_methods,)


@app.cell
def _(cluster_stability, labels_em, labels_wd, vectors):
    stability_em = cluster_stability(vectors, labels_em, method="kmeans")
    stability_wd = cluster_stability(vectors, labels_wd, method="ward")
    return stability_em, stability_wd


@app.cell
def _(
    COHERENT,
    DISSOLVING,
    STABLE,
    cluster_quality,
    labels_em,
    labels_wd,
    matrix,
    mo,
    names_em,
    names_wd,
    pl,
    stability_em,
    stability_wd,
    vectors,
):
    def _named(quality, names):
        return quality.with_columns(
            family=pl.col("cluster").replace_strict(names)
        ).select(
            "family",
            "size",
            "mean_silhouette",
            "negative_silhouette_share",
            "stability",
            "coherence",
            "grade",
        )

    quality_em = _named(
        cluster_quality(vectors, labels_em, matrix, stability=stability_em), names_em
    )
    quality_wd = _named(
        cluster_quality(vectors, labels_wd, matrix, stability=stability_wd), names_wd
    )

    def _count(quality, grade):
        return int((quality["grade"] == grade).sum())

    def _list(quality, grade):
        return ", ".join(quality.filter(pl.col("grade") == grade)["family"]) or "none"

    mo.vstack(
        [
            mo.md(f"""
    ## 5. The quality of every family

    **Why we're looking.** One solid family can sit next to two that are
    noise.

    **Method.** The keyword notebook's grade: **trustworthy** if stability ≥
    {STABLE}, mean silhouette above 0 and coherence ≥ {COHERENT} (the share
    of its coffees using at least one of its top five keywords);
    **dissolving** if stability is below {DISSOLVING}; **tentative**
    otherwise.

    **What it shows.** k-means: {_count(quality_em, "trustworthy")}
    trustworthy, {_count(quality_em, "tentative")} tentative,
    {_count(quality_em, "dissolving")} dissolving. Ward:
    {_count(quality_wd, "trustworthy")} trustworthy,
    {_count(quality_wd, "tentative")} tentative,
    {_count(quality_wd, "dissolving")} dissolving.

    Trustworthy k-means families: {_list(quality_em, "trustworthy")}.
    Tentative: {_list(quality_em, "tentative")}.

    **So next.** A map, for intuition.
    """),
            mo.md("**k-means**"),
            quality_em,
            mo.md("**Ward**"),
            quality_wd,
        ]
    )
    return quality_em, quality_wd


@app.cell
def _(TSNE, vectors):
    tsne_xy = TSNE(
        n_components=2, perplexity=30, random_state=0, init="pca", learning_rate="auto"
    ).fit_transform(vectors)
    return (tsne_xy,)


@app.cell
def _(FLAGS, context, matrix, pl, price_flags):
    # Everything the families are compared with, one row per clustered
    # coffee, in the same order as the vectors (as in the keyword notebook).
    _base = pl.DataFrame({"slug": list(matrix.slugs)}).join(
        context, on="slug", how="left"
    )
    _flagged = price_flags(_base)
    _origin_counts = _flagged.group_by("origin_country").len()
    _small = _origin_counts.filter(pl.col("len") < 30)["origin_country"].to_list()
    _year_mean = context.group_by("review_year").agg(
        year_mean=pl.col("rating").mean()
    )
    _process_order = ["experimental", "anaerobic", "honey_process", "natural", "washed"]
    explain = _flagged.join(_year_mean, on="review_year", how="left").with_columns(
        origin=pl.when(
            pl.col("origin_country").is_null()
            | (pl.col("origin_country") == "Multiple")
        )
        .then(pl.lit("Blend or unknown"))
        .when(pl.col("origin_country").is_in(_small))
        .then(pl.lit("Other"))
        .otherwise(pl.col("origin_country")),
        roast=pl.col("roast_level").fill_null("Unknown"),
        decade=(pl.col("review_year") // 10 * 10).cast(pl.String) + "s",
        rating_vs_year=pl.col("rating") - pl.col("year_mean"),
        process=pl.coalesce(
            [pl.when(pl.col(f)).then(pl.lit(f)) for f in _process_order]
            + [pl.lit("not stated")]
        ),
    )
    assert set(_process_order) <= set(FLAGS)
    return (explain,)


@app.cell
def _(explain, labels_em, labels_wd, mo, names_em, names_wd, pl, px, tsne_xy):
    _frame = explain.select("title", "origin", "process", "decade").with_columns(
        x=pl.Series(tsne_xy[:, 0]),
        y=pl.Series(tsne_xy[:, 1]),
        kmeans=pl.Series([names_em[c] for c in labels_em.tolist()]),
        ward=pl.Series([names_wd[c] for c in labels_wd.tolist()]),
    )

    def _map(colour, title):
        fig = px.scatter(
            _frame.sort(colour),
            x="x",
            y="y",
            color=colour,
            hover_name="title",
            opacity=0.5,
            title=title,
            height=600,
        )
        fig.update_traces(marker={"size": 3})
        fig.update_xaxes(visible=False)
        fig.update_yaxes(visible=False)
        return fig

    mo.vstack(
        [
            mo.md("""
    ## 6. Maps

    **Why we're looking.** Fifty dimensions can't be seen.

    **Method.** t-SNE, as in the keyword notebook: it keeps each coffee's
    nearest neighbours nearby, but not distances between far-apart groups,
    sizes or density, and it draws clumps even in data with no clusters.
    The map illustrates; the grades in section 5 are the evidence.

    **So next.** Measure what the families go with.
    """),
            mo.ui.tabs(
                {
                    "k-means families": _map("kmeans", "t-SNE map, by k-means family"),
                    "Ward families": _map("ward", "t-SNE map, by Ward family"),
                    "Origin": _map("origin", "t-SNE map, by origin"),
                    "Process": _map("process", "t-SNE map, by stated process"),
                    "Decade": _map("decade", "t-SNE map, by decade reviewed"),
                }
            ),
        ]
    )


@app.cell
def _(FLAGS, cramers_v, explain, pl):
    def associations_of(families: list[str]) -> pl.DataFrame:
        """Cramér's V between the families and each context variable."""
        variables = {
            "origin": explain["origin"].to_list(),
            "roast": explain["roast"].to_list(),
            "decade": explain["decade"].to_list(),
            "process": explain["process"].to_list(),
            **{f"flag: {f}": explain[f].to_list() for f in FLAGS},
        }
        return pl.DataFrame(
            {
                "variable": list(variables),
                "cramers_v": [cramers_v(families, v) for v in variables.values()],
            }
        ).sort("cramers_v", descending=True)

    def profile_of(families: list[str]) -> pl.DataFrame:
        """Rating against its year and real price per 100 g, by family."""
        return (
            explain.with_columns(family=pl.Series(families))
            .group_by("family")
            .agg(
                coffees=pl.len(),
                rating_vs_year=pl.col("rating_vs_year").mean().round(2),
                median_price_100g=pl.col("price_per_100g_real").median().round(2),
                priced=pl.col("price_per_100g_real").is_not_null().sum(),
            )
            .sort("family")
        )

    def rating_share(families: list[str]) -> float:
        """Share of the variation in rating-against-year the family explains."""
        frame = explain.select("rating_vs_year").with_columns(
            family=pl.Series(families)
        ).drop_nulls()
        total = ((frame["rating_vs_year"] - frame["rating_vs_year"].mean()) ** 2).sum()
        between = (
            frame.group_by("family")
            .agg(n=pl.len(), m=pl.col("rating_vs_year").mean())
            .select(
                (pl.col("n") * (pl.col("m") - frame["rating_vs_year"].mean()) ** 2).sum()
            )
            .item()
        )
        return float(between / total) if total else 0.0

    return associations_of, profile_of, rating_share


@app.cell
def _(associations_of, labels_em, mo, names_em, pl, profile_of, px):
    _families = [names_em[c] for c in labels_em.tolist()]
    associations_em = associations_of(_families)
    _profile = profile_of(_families)
    _strongest = associations_em.row(0, named=True)
    _strength = (
        "strong"
        if _strongest["cramers_v"] >= 0.3
        else "moderate"
        if _strongest["cramers_v"] >= 0.15
        else "weak"
    )
    _ratings = _profile.sort("rating_vs_year")
    _prices = _profile.filter(pl.col("priced") > 0).sort("median_price_100g")
    _low_r, _high_r = _ratings.row(0, named=True), _ratings.row(-1, named=True)
    _low_p, _high_p = _prices.row(0, named=True), _prices.row(-1, named=True)
    _fig = px.bar(
        associations_em,
        x="cramers_v",
        y="variable",
        orientation="h",
        title="How strongly each variable goes with the embedding family (Cramér's V)",
    )
    _fig.update_yaxes(categoryorder="total ascending")
    mo.vstack(
        [
            mo.md(f"""
    ## 7. What the families go with

    **Why we're looking.** Families defined only by the notes are
    interesting if they line up with things the notes weren't asked about.

    **Method.** As in the keyword notebook: Cramér's V (bias-corrected; 0.1
    weak, 0.3 strong) between family and origin, roast, decade, process and
    the process flags; mean rating against its review year's mean; median
    inflation-adjusted price per 100 g.

    **What it shows.** The strongest association is with
    **{_strongest["variable"]}** (V = {_strongest["cramers_v"]:.2f},
    {_strength}). Ratings differ by family: {_high_r["family"]} averages
    {_high_r["rating_vs_year"]:+.2f} points against its year,
    {_low_r["family"]} {_low_r["rating_vs_year"]:+.2f}. Median prices run
    from \\${_low_p["median_price_100g"]:.2f} per 100 g
    ({_low_p["family"]}) to \\${_high_p["median_price_100g"]:.2f}
    ({_high_p["family"]}).

    **So next.** Check how much of this is era.
    """),
            _fig,
            _profile,
        ]
    )
    return (associations_em,)


@app.cell
def _(associations_em, explain, labels_em, mo, names_em, pl, px):
    era_v_em = float(
        associations_em.filter(pl.col("variable") == "decade")["cramers_v"][0]
    )
    _mix = (
        explain.with_columns(family=pl.Series([names_em[c] for c in labels_em.tolist()]))
        .group_by("family", "decade")
        .len()
        .with_columns(share=pl.col("len") / pl.col("len").sum().over("family"))
    )
    _top = _mix.sort("share", descending=True).row(0, named=True)
    _fires = era_v_em >= 0.3 or _top["share"] > 0.6
    _verdict = (
        "The check fires: as with keywords, the families partly follow when "
        "a note was written. An embedding reads style as well as content, so "
        "it can't separate a change in writing from a change in the coffees "
        "either; there's no vocabulary to restrict here, so section 9 "
        "compares the decade link with the keyword families' instead."
        if _fires
        else "The check doesn't fire: no family is mostly one decade, and the "
        "link is below strong."
    )
    _fig = px.bar(
        _mix.sort("decade"),
        x="share",
        y="family",
        color="decade",
        orientation="h",
        title="Each embedding family's coffees by decade reviewed",
    )
    _fig.update_xaxes(tickformat=".0%")
    mo.vstack(
        [
            mo.md(f"""
    ## 8. The era check

    **Why we're looking.** Tasting language changed over three decades. A
    family could reflect *when* a note was written.

    **Method.** As in the keyword notebook: the check fires if Cramér's V
    between family and decade is at least 0.3, or any family has more than
    60% of its coffees in one decade.

    **What it shows.** V = **{era_v_em:.2f}**; the largest single-decade
    share is {_top["share"]:.0%} ({_top["family"]}, {_top["decade"]}).
    {_verdict}

    **So next.** Put the two kinds of family side by side.
    """),
            _fig,
        ]
    )
    return (era_v_em,)


@app.cell
def _(choose_k, matrix, pl, reduce, stability_scan):
    # The keyword families, rebuilt exactly as the keyword notebook builds
    # them (same vectors, same rule for k), so they can be compared here.
    kw_vectors = reduce(matrix).vectors
    _scan = stability_scan(kw_vectors, list(range(2, 21)), method="kmeans").with_columns(
        method=pl.lit("k-means")
    )
    kw_k = choose_k(_scan)
    return kw_k, kw_vectors


@app.cell
def _(
    adjusted_rand_score,
    chosen_k,
    cluster,
    family_names,
    kw_k,
    kw_vectors,
    labels_em,
    matrix,
    top_keywords,
    vectors,
):
    labels_kw = cluster(kw_vectors, kw_k, method="kmeans")
    names_kw = family_names(top_keywords(matrix, labels_kw), "K", kw_k)
    ari_chosen = float(adjusted_rand_score(labels_kw, labels_em))
    labels_em_shared = (
        labels_em if chosen_k == kw_k else cluster(vectors, kw_k, method="kmeans")
    )
    names_em_shared = family_names(top_keywords(matrix, labels_em_shared), "F", kw_k)
    ari_shared = float(adjusted_rand_score(labels_kw, labels_em_shared))
    return (
        ari_chosen,
        ari_shared,
        labels_em_shared,
        labels_kw,
        names_em_shared,
        names_kw,
    )


@app.cell
def _(
    ari_chosen,
    ari_reading,
    ari_shared,
    associations_of,
    chosen_k,
    era_v_em,
    kw_k,
    labels_em,
    labels_em_shared,
    labels_kw,
    mo,
    names_em,
    names_em_shared,
    names_kw,
    pl,
    profile_of,
    px,
    rating_share,
):
    _kw = [names_kw[c] for c in labels_kw.tolist()]
    _em = [names_em_shared[c] for c in labels_em_shared.tolist()]
    _cross = (
        pl.DataFrame({"keyword family": _kw, "embedding family": _em})
        .group_by("keyword family", "embedding family")
        .len()
        .with_columns(share=pl.col("len") / pl.col("len").sum().over("keyword family"))
    )
    _fig = px.density_heatmap(
        _cross.sort("keyword family", "embedding family"),
        x="embedding family",
        y="keyword family",
        z="share",
        histfunc="sum",
        text_auto=".0%",
        title=f"Where each keyword family's coffees go among the {kw_k} embedding families",
        height=450,
    )
    _best = (
        _cross.sort("share", descending=True)
        .group_by("keyword family", maintain_order=True)
        .first()
        .sort("keyword family")
    )
    _matched = _best.filter(pl.col("share") >= 0.75)
    def _decade_v(families):
        return float(
            associations_of(families).filter(pl.col("variable") == "decade")[
                "cramers_v"
            ][0]
        )

    # Every measure below is taken at the same k for both: more families
    # alone would raise each of them.
    kw_era_v, em_era_v = _decade_v(_kw), _decade_v(_em)
    _r_kw, _r_em = rating_share(_kw), rating_share(_em)

    def _price_ratio(families):
        p = profile_of(families).filter(pl.col("priced") > 0)["median_price_100g"]
        return float(p.max() / p.min())

    _p_kw, _p_em = _price_ratio(_kw), _price_ratio(_em)
    comparison = pl.DataFrame(
        {
            "measure": [
                "families (k)",
                "agreement with the other set (ARI)",
                "decade link (Cramér's V)",
                "rating against year explained",
                "highest / lowest median price",
            ],
            "keyword families": [
                str(kw_k),
                f"{ari_shared:.2f}",
                f"{kw_era_v:.2f}",
                f"{_r_kw:.1%}",
                f"{_p_kw:.2f}×",
            ],
            "embedding families": [
                str(kw_k),
                f"{ari_shared:.2f}",
                f"{em_era_v:.2f}",
                f"{_r_em:.1%}",
                f"{_p_em:.2f}×",
            ],
        }
    )
    _k_text = (
        f"Both pick k = {kw_k}, so the same labels serve both comparisons."
        if kw_k == chosen_k
        else f"The keyword families use k = {kw_k}, the embedding families "
        f"k = {chosen_k}; to compare like for like, the embeddings are also "
        f"cut at k = {kw_k} (families F1 to F{kw_k}), which agrees with the keyword families at ARI = "
        f"{ari_shared:.2f} ({ari_reading(ari_shared)})."
    )
    _era_text = (
        "Decade is tied about as strongly to both"
        if abs(kw_era_v - em_era_v) < 0.05
        else "Decade is tied more strongly to the "
        + ("embedding" if em_era_v > kw_era_v else "keyword")
        + " families"
    )
    _rating_text = (
        "the two explain about the same share of the variation in rating"
        if abs(_r_kw - _r_em) < 0.01
        else "the "
        + ("embedding" if _r_em > _r_kw else "keyword")
        + " families explain more of the variation in rating"
    )
    comparison_summary = {
        "ari_chosen": ari_chosen,
        "ari_shared": ari_shared,
        "matched": _matched.height,
        "of": _best.height,
        "era_text": _era_text,
        "rating_text": _rating_text,
        "kw_era_v": kw_era_v,
        "em_era_v": em_era_v,
        "k": kw_k,
    }
    mo.vstack(
        [
            mo.md(f"""
    ## 9. Embedding families against keyword families

    **Why we're looking.** This is the question the notebook set out to
    answer: do two very different readings of the notes find the same
    families?

    **Method.** The keyword families are rebuilt here exactly as in the
    keyword notebook (same vectors, same rule for k). Agreement is the
    adjusted Rand index (1 identical, 0 chance). The heat map shows, for
    each keyword family, how its coffees spread over the embedding
    families; a keyword family that is *found again* sends at least 75% of
    its coffees to one embedding family. The table compares what each set
    of families goes with, at the same k = {kw_k} for both, since more
    families alone would raise each measure.

    **What it shows.** At their own chosen k the two agree at ARI =
    **{ari_chosen:.2f}** ({ari_reading(ari_chosen)} agreement). {_k_text}
    {_matched.height} of {_best.height} keyword families
    {"is" if _matched.height == 1 else "are"} found again:
    {"; ".join(f"{r['keyword family']} → {r['embedding family']} ({r['share']:.0%})" for r in _matched.iter_rows(named=True)) or "none"}.

    At k = {kw_k}: {_era_text[0].lower() + _era_text[1:]} (V = {kw_era_v:.2f}
    for keywords, {em_era_v:.2f} for embeddings), and {_rating_text}
    ({_r_kw:.1%} against {_r_em:.1%}).

    **So next.** Pull it together.
    """),
            _fig,
            comparison,
            _best,
        ]
    )
    return comparison, comparison_summary


@app.cell
def _(
    MODEL,
    ari_methods,
    ari_reading,
    chosen_k,
    comparison_summary,
    era_v_em,
    matrix,
    mo,
    quality_em,
    quality_wd,
    scores,
):
    _trust = quality_em.filter(quality_em["grade"] == "trustworthy")["family"].to_list()
    _trust_wd = int((quality_wd["grade"] == "trustworthy").sum())
    _c = comparison_summary
    _verdict = (
        "The keyword families are largely **found again** by a method that "
        "reads the notes differently: they're in the descriptions, not an "
        "artefact of keyword extraction."
        if _c["ari_shared"] >= 0.5
        else "The keyword families are only **partly found again**: some "
        "families are shared, others depend on which reading of the notes "
        "is used."
        if _c["ari_shared"] >= 0.2
        else "The keyword families are mostly **not found again**: the two "
        "readings group the coffees differently, so neither set of families "
        "should be treated as the coffees' natural styles."
    )
    _sep = float(scores["silhouette"].max())
    mo.md(f"""
    ## 10. What we learned, and what's still open

    **Findings.**

    1. Embedded with `{MODEL}`, the tasting notes of {len(matrix.slugs):,}
       coffees again form a continuum rather than islands (silhouettes at
       most {_sep:.2f}), and k-means supports **{chosen_k} families** that
       reliably come back.
    2. {len(_trust)} of them grade trustworthy
       ({", ".join(_trust) or "none"}); Ward agrees with k-means at ARI =
       {ari_methods:.2f} ({ari_reading(ari_methods)}) and has {_trust_wd}
       trustworthy {"family" if _trust_wd == 1 else "families"}.
    3. Against the keyword families: ARI = {_c["ari_shared"]:.2f} at the
       same k, and {_c["matched"]} of {_c["of"]} keyword families
       {"is" if _c["matched"] == 1 else "are"} found again. {_verdict}
    4. At the same k = {_c["k"]}: {_c["era_text"][0].lower() + _c["era_text"][1:]}
       (V = {_c["kw_era_v"]:.2f} for keywords, {_c["em_era_v"]:.2f} for
       embeddings), and {_c["rating_text"]}. At its own k = {chosen_k}, the
       embedding families' decade link is V = {era_v_em:.2f}.

    **Limits.**

    - One general-purpose model, not trained on coffee writing; another
      model could group differently.
    - Tasting notes only, reduced to 50 dimensions.
    - Names and coherence come from keywords, so a family the embedding
      finds but keywords can't describe will look incoherent here.
    - Like the keyword families, these can't tell a change in how notes
      were written from a change in the coffees.
    """)


if __name__ == "__main__":
    app.run()
