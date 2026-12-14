import marimo

__generated_with = "0.26.0"
app = marimo.App(width="medium", app_title="Flavour families in tasting notes")


@app.cell
def _():
    import os
    from pathlib import Path

    import marimo as mo
    import numpy as np
    import plotly.express as px
    import plotly.graph_objects as go
    import polars as pl
    from scipy.cluster.hierarchy import dendrogram
    from sklearn.manifold import TSNE
    from sklearn.metrics import adjusted_rand_score

    from coffee_review.analysis.flags import FLAGS, price_flags
    from coffee_review.analysis.flavour import (
        COHERENT,
        DISSOLVING,
        MIN_SHARE,
        STABLE,
        ari_reading,
        cluster,
        cluster_quality,
        cluster_stability,
        cramers_v,
        era_reading,
        era_vocabulary,
        k_scores,
        keyword_matrix,
        load_context,
        load_structure_words,
        load_tasting_keywords,
        matched_vocabulary,
        reduce,
        stability_scan,
        top_keywords,
        ward_tree,
    )
    from coffee_review.dashboard.queries import connect

    return (
        COHERENT,
        DISSOLVING,
        FLAGS,
        MIN_SHARE,
        Path,
        STABLE,
        TSNE,
        adjusted_rand_score,
        ari_reading,
        cluster,
        cluster_quality,
        cluster_stability,
        connect,
        cramers_v,
        dendrogram,
        era_reading,
        era_vocabulary,
        go,
        k_scores,
        keyword_matrix,
        load_context,
        load_structure_words,
        load_tasting_keywords,
        matched_vocabulary,
        mo,
        np,
        os,
        pl,
        price_flags,
        px,
        reduce,
        stability_scan,
        top_keywords,
        ward_tree,
    )


@app.cell
def _(mo):
    mo.md(r"""
    # Flavour families in tasting notes

    Every Coffee Review review has a tasting note: the reviewer's account of
    what the coffee tastes like when cupped blind. The pipeline turns each
    note into a list of keywords ("dark chocolate", "bergamot", "crisp
    acidity"). This notebook asks whether those keywords fall into a small
    number of **flavour families**: groups of coffees described in a
    recognisably similar way.

    It's an exploration, so the answer is allowed to be "only partly".
    Each section says why we're looking, what the method does, shows the
    evidence, says what it shows, and says what that justifies next. Every
    number in the text is computed from the gold tables, so it stays true
    when the pipeline is re-run.

    Only keywords, counts, titles and roaster names appear here: review text
    never does.
    """)


@app.cell
def _(mo):
    mo.md(r"""
    ## 1. The question

    **Why we're looking.** A family is useful if it says something a reader
    could use: "coffees like this one", or "this origin tends to taste like
    that". But clustering always returns clusters, even from noise. So the
    real question has two halves: *what families do the keywords suggest*,
    and *which of them would survive a fair test*.

    **Method.** Only the tasting-note keywords define a family. Origin,
    process, roast, rating and price are kept out of the clustering on
    purpose, so that we can ask afterwards whether families line up with
    them. If they were inputs, finding that they line up would be circular.
    Two clustering methods are used (k-means and Ward's hierarchical
    clustering), and every cluster gets its own quality grade, not just the
    clustering as a whole.

    Coffees sold green (unroasted) are left out: their notes describe the
    reviewer's own roast, not the seller's.
    """)


@app.cell
def _(
    Path,
    connect,
    keyword_matrix,
    load_context,
    load_structure_words,
    load_tasting_keywords,
    os,
):
    _root = Path(__file__).resolve().parents[1]
    gold_path = Path(
        os.environ.get("COFFEE_REVIEW_GOLD_PATH", _root / "data/gold/coffee.duckdb")
    )
    _con = connect(gold_path)
    pairs = load_tasting_keywords(_con)
    context = load_context(_con)
    _con.close()
    matrix = keyword_matrix(pairs)
    structure_words = load_structure_words()
    return context, matrix, pairs, structure_words


@app.cell
def _(matrix, mo, pairs, pl, px, structure_words):
    _counts = (
        pairs.group_by("keyword")
        .agg(reviews=pl.len())
        .with_columns(
            kind=pl.when(pl.col("keyword").is_in(list(structure_words)))
            .then(pl.lit("structure"))
            .otherwise(pl.lit("flavour"))
        )
        .sort("reviews", descending=True)
    )
    _per_review = pairs.group_by("slug").agg(keywords=pl.len())
    _top = _counts.head(30)
    _fig_top = px.bar(
        _top.reverse(),
        x="reviews",
        y="keyword",
        color="kind",
        orientation="h",
        title="The 30 commonest tasting-note keywords",
        height=700,
    )
    _fig_per = px.histogram(
        _per_review,
        x="keywords",
        nbins=40,
        title="Keywords per tasting note",
    )
    _vocab = set(matrix.keywords)
    _in_vocab = _counts.filter(pl.col("keyword").is_in(list(_vocab)))
    _structure_share = (_in_vocab["kind"] == "structure").mean()
    _structure_mentions = (
        _in_vocab.filter(pl.col("kind") == "structure")["reviews"].sum()
        / _in_vocab["reviews"].sum()
    )
    _structure_in_top = (_top["kind"] == "structure").sum()
    _rare_share = (_counts["reviews"] < 20).mean()
    _rare_word = (
        "Most keywords are rare"
        if _rare_share > 0.5
        else "Many keywords are rare"
        if _rare_share >= 0.25
        else "Few keywords are rare"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 2. The keywords

    **Why we're looking.** Clusters can only be as good as their inputs. Before
    clustering, check what the keywords are, how many each note has, and how
    many are too rare to help.

    **Method.** Counts of distinct reviews per keyword. Each keyword is also
    marked as *structure* (acidity, body, mouthfeel, finish, balance, such as
    "crisp" or "syrupy mouthfeel") or *flavour* (everything else), from a
    hand-kept list of {len(structure_words)} structure words. Both kinds stay
    in: structure is part of how a coffee tastes. The mark only helps read
    the families later.

    **What it shows.** {pairs["slug"].n_unique():,} tasting notes use
    {pairs["keyword"].n_unique():,} distinct keywords. The median note has
    {int(_per_review["keywords"].median())} keywords. {_rare_word}:
    {_rare_share:.0%} appear in fewer than 20 reviews. {_structure_in_top} of
    the 30 commonest are structure words.

    **So next.** A keyword in only a handful of reviews can't define a family,
    and it adds noise to every distance between coffees. The vocabulary is
    therefore limited to keywords in at least 20 reviews:
    **{len(matrix.keywords):,} keywords**. Of these, {_structure_share:.0%}
    are structure words, making up {_structure_mentions:.0%} of keyword
    mentions. Notes with fewer than 5 vocabulary keywords say too little to
    place, so they're set aside: **{len(matrix.dropped):,} reviews** are
    dropped, leaving **{len(matrix.slugs):,}** to cluster.
    """),
            _fig_top,
            _fig_per,
        ]
    )


@app.cell
def _(matrix, reduce):
    reduced = reduce(matrix)
    vectors = reduced.vectors
    return reduced, vectors


@app.cell
def _(matrix, mo, np, pl, px, reduced):
    _cumulative = np.cumsum(reduced.explained_variance_ratio)
    _first5 = _cumulative[4] / _cumulative[-1]
    _spread = (
        f"the first five keep only {_first5:.0%} of what the fifty keep: the "
        "variance is spread thinly, with no small set of dominant themes"
        if _first5 < 0.5
        else f"the first five keep {_first5:.0%} of what the fifty keep: a "
        "few themes dominate"
    )
    _fig = px.line(
        pl.DataFrame(
            {"components": np.arange(1, len(_cumulative) + 1), "share": _cumulative}
        ),
        x="components",
        y="share",
        markers=True,
        title="Share of the weighted keyword matrix's variance kept",
    )
    _fig.update_yaxes(tickformat=".0%")
    mo.vstack(
        [
            mo.md(f"""
    ## 3. From words to vectors

    **Why we're looking.** Clustering needs a distance between coffees. Raw
    keyword lists make a poor one: two notes saying "dark chocolate" and
    "chocolaty" share nothing word for word, and a word nearly everyone uses
    ("sweet") counts as much as a telling one ("bergamot").

    **Method.** Three steps, the standard recipe for short texts (latent
    semantic analysis):

    1. **A review × keyword matrix** of 1s and 0s ({matrix.matrix.shape[0]:,}
       × {matrix.matrix.shape[1]:,}).
    2. **TF-IDF weighting**, which shrinks keywords that most notes use and
       boosts rare, telling ones.
    3. **Truncated SVD to 50 dimensions.** This finds the 50 directions along
       which the notes vary most. Keywords that tend to appear together
       ("dark chocolate", "chocolaty", "cocoa") load on the same directions,
       so coffees described with near-synonyms end up close. Each coffee's
       vector is then scaled to length 1, so distance measures the *mix* of
       its description, not how long the note is.

    **What it shows.** The 50 components keep
    {_cumulative[-1]:.0%} of the weighted matrix's variance. The first
    component alone keeps {_cumulative[0]:.1%}, and {_spread}.

    **So next.** Keeping only {_cumulative[-1]:.0%} sounds low. The rest is
    spread over hundreds of further directions, each adding little (the
    50th adds {reduced.explained_variance_ratio[-1]:.2%}), so a coffee's
    vector is a summary of its note's main themes, not the whole note.
    Fifty is a conventional size for this, large enough for many themes and
    small enough for distances to mean something.
    Now: how many families do these vectors support?
    """),
            _fig,
        ]
    )


@app.cell
def _(k_scores, pl, stability_scan, vectors):
    k_range = list(range(2, 21))
    scores = pl.concat(
        [
            k_scores(vectors, k_range, method="kmeans").with_columns(
                method=pl.lit("k-means")
            ),
            k_scores(vectors, k_range, method="ward").with_columns(
                method=pl.lit("Ward")
            ),
        ]
    )
    scan = pl.concat(
        [
            stability_scan(vectors, k_range, method="kmeans").with_columns(
                method=pl.lit("k-means")
            ),
            stability_scan(vectors, k_range, method="ward").with_columns(
                method=pl.lit("Ward")
            ),
        ]
    )
    return k_range, scan, scores


@app.cell
def _(STABLE, pl, scan):
    # The rule: the largest k at which k-means' least stable family still
    # comes back in at least STABLE of resamples (Jaccard). Ward is shown
    # alongside; one shared k keeps the two methods comparable.
    _kmeans = scan.filter(pl.col("method") == "k-means")
    _ok = _kmeans.filter(pl.col("min_stability") >= STABLE)
    chosen_k = int(_ok["k"].max()) if _ok.height else 2
    return (chosen_k,)


@app.cell
def _(STABLE, chosen_k, mo, pl, px, scan, scores):
    _fig_sil = px.line(
        scores,
        x="k",
        y="silhouette",
        color="method",
        markers=True,
        title="Silhouette (higher is better; 1 = perfectly separated)",
    )
    _fig_db = px.line(
        scores,
        x="k",
        y="davies_bouldin",
        color="method",
        markers=True,
        title="Davies-Bouldin (lower is better)",
    )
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
    _sil = scores.filter(pl.col("method") == "k-means")
    _sil_ward = scores.filter(pl.col("method") == "Ward")
    _km = scan.filter(pl.col("method") == "k-means")
    _wd = scan.filter(pl.col("method") == "Ward")
    def _at(frame, k, col):
        return float(frame.filter(pl.col("k") == k)[col][0])

    _next = chosen_k + 1
    _ward_ok = _wd.filter(pl.col("min_stability") >= STABLE)["k"].to_list()
    _ward_text = (
        "Ward's least stable family stays below "
        f"{STABLE} at every k from 2 to 20 (its best is "
        f"{_wd['min_stability'].max():.2f}, at k = "
        f"{int(_wd.sort('min_stability', descending=True)['k'][0])})"
        if not _ward_ok
        else f"Ward passes the same bar at k = {', '.join(map(str, _ward_ok))}"
    )
    _next_text = (
        f"at k = {_next} it falls to {_at(_km, _next, 'min_stability'):.2f}"
        if _next in _km["k"].to_list()
        else "no larger k was scanned"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 4. How many families?

    **Why we're looking.** Both methods need a number of clusters, *k*. Pick
    it too small and distinct styles get merged; too large and we split
    noise into families that won't come back on another sample.

    **Method.** For every k from 2 to 20, both methods are run and scored
    three ways:

    - **Silhouette**: for each coffee, how much closer it is to its own
      family than to the next nearest, averaged (−1 to 1).
    - **Davies-Bouldin**: how spread out families are relative to how far
      apart they are (lower is better). Calinski-Harabasz is computed too,
      but it falls steadily with k on data like this and rarely helps.
    - **Stability**: resample the coffees with replacement, re-cluster, and
      see whether each family comes back (Jaccard overlap with its best
      match, averaged over 20 resamples). A family that's really in the data
      returns every time; one that's an artefact of this sample doesn't. The
      chart shows the *least* stable family at each k, because one
      dissolving family is enough to make a k untrustworthy.

    **What it shows.** Separation is weak at every k: the k-means silhouette
    runs from {_sil["silhouette"].min():.3f} to {_sil["silhouette"].max():.3f},
    and Ward's from {_sil_ward["silhouette"].min():.3f} to
    {_sil_ward["silhouette"].max():.3f}. Values near 0 mean coffees sit
    almost as close to a neighbouring family as to their own: tasting
    notes form a **continuum with denser regions**, not islands. Silhouette
    alone can't pick k here.

    Stability can. k-means' least stable family stays at or above {STABLE}
    up to k = {chosen_k} ({_at(_km, chosen_k, "min_stability"):.2f}), and
    {_next_text}. {_ward_text}.

    **So next.** We take **k = {chosen_k}**: the most families k-means can
    support while every one of them reliably comes back. The same k is used
    for Ward, so the two methods can be compared like for like, even though
    Ward is less stable there.
    """),
            _fig_stab,
            _fig_sil,
            _fig_db,
        ]
    )


@app.cell
def _(chosen_k, cluster, matrix, top_keywords, vectors):
    labels_km = cluster(vectors, chosen_k, method="kmeans")
    tops_km = top_keywords(matrix, labels_km)
    return labels_km, tops_km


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
def _(
    MIN_SHARE,
    chosen_k,
    family_names,
    labels_km,
    mo,
    np,
    pl,
    structure_words,
    tops_km,
):
    names_km = family_names(tops_km, "K", chosen_k)
    _table = tops_km.with_columns(
        family=pl.col("cluster").replace_strict(names_km),
        kind=pl.when(pl.col("keyword").is_in(list(structure_words)))
        .then(pl.lit("structure"))
        .otherwise(pl.lit("flavour")),
    ).select("family", "rank", "keyword", "kind", "share", "lift")
    _sizes = np.bincount(labels_km)
    _structure = (
        _table.group_by("family")
        .agg(structure=(pl.col("kind") == "structure").mean())
        .sort("structure", descending=True)
    )
    _most = _structure.row(0, named=True)
    _least = _structure.row(-1, named=True)
    _sizes_text = ", ".join(
        f"{names_km[c].split(':')[0]} {int(n):,}" for c, n in enumerate(_sizes)
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 5. The k-means families

    **Why we're looking.** A family is only useful if we can say what it
    is. Here we name each one from the keywords that set it apart.

    **Method.** k-means with k = {chosen_k} (20 restarts, keeping the best).
    For each family, every keyword gets a **share** (the fraction of the
    family's coffees using it) and a **lift** (that share divided by its
    share among all coffees). Keywords are ranked by share × log(lift),
    counting only those used by at least {MIN_SHARE:.0%} of the family
    and more common there than overall. A rare word with a huge lift in a
    handful of notes can't name a family, and neither can a word every
    family uses. Each family is named after its top three.

    **What it shows.** Family sizes: {_sizes_text}. The names (top three
    keywords) are:

    {chr(10).join(f"- **{name}**" for name in names_km.values())}

    How much of each family's top-five list is structure rather than flavour
    varies: from {_most["structure"]:.0%} for {_most["family"]} to
    {_least["structure"]:.0%} for {_least["family"]}.

    **So next.** These names are a reading, not a finding: k-means will
    always return {chosen_k} families. Is the grouping a property of the
    data or of the method? Try a method that works differently.
    """),
            _table,
        ]
    )
    return (names_km,)


@app.cell
def _(chosen_k, cluster, matrix, top_keywords, vectors, ward_tree):
    tree = ward_tree(vectors)
    labels_wd = cluster(vectors, chosen_k, method="ward")
    tops_wd = top_keywords(matrix, labels_wd)
    return labels_wd, tops_wd, tree


@app.cell
def _(chosen_k, dendrogram, family_names, go, mo, tops_wd, tree):
    names_wd = family_names(tops_wd, "W", chosen_k)
    _d = dendrogram(tree, truncate_mode="lastp", p=30, no_plot=True)
    _fig = go.Figure()
    for _x, _y in zip(_d["icoord"], _d["dcoord"], strict=True):
        _fig.add_trace(
            go.Scatter(
                x=_x,
                y=_y,
                mode="lines",
                line={"color": "#555", "width": 1},
                hoverinfo="skip",
                showlegend=False,
            )
        )
    _cut = (tree[-chosen_k, 2] + tree[-(chosen_k - 1), 2]) / 2
    _fig.add_hline(y=_cut, line_dash="dash", annotation_text=f"cut: {chosen_k} families")
    _fig.update_layout(
        title="Ward tree, top 30 branches (height = merge cost)",
        xaxis={"showticklabels": False},
        yaxis_title="merge height",
        height=450,
    )
    _heights = tree[:, 2]
    _gap = _heights[-(chosen_k - 1)] / _heights[-chosen_k]
    _gap_text = (
        f"the next merge is {_gap:.2f} times as high as the last one kept: "
        "a clear jump, so the tree itself supports stopping here"
        if _gap >= 1.5
        else f"the next merge is only {_gap:.2f} times as high as the last "
        f"one kept, so the tree gives no strong signal for exactly {chosen_k} "
        "families"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 6. The hierarchical families

    **Why we're looking.** k-means assumes round families of similar size.
    Ward's method makes different assumptions, so if the two agree, the
    families are less likely to be artefacts of either.

    **Method.** Ward's agglomerative clustering starts with every coffee on
    its own and repeatedly merges the pair of groups whose merger adds the
    least within-group variance. The result is a tree: cutting it at a
    height gives a set of families. Cutting it to {chosen_k} families gives
    the labels compared below. The tree is shown with only its top 30
    branches, since nine thousand leaves would be unreadable.

    **What it shows.** If families were well separated, the tree would show
    a few long vertical branches before the cut: big jumps in merge height.
    At the cut, {_gap_text}. Ward's families, named the same way:

    {chr(10).join(f"- **{name}**" for name in names_wd.values())}

    **So next.** Compare the two sets of families directly.
    """),
            _fig,
        ]
    )
    return (names_wd,)


@app.cell
def _(
    adjusted_rand_score,
    ari_reading,
    labels_km,
    labels_wd,
    mo,
    names_km,
    names_wd,
    pl,
    px,
):
    ari = float(adjusted_rand_score(labels_km, labels_wd))
    _pairs = pl.DataFrame(
        {
            "k-means": [names_km[c] for c in labels_km.tolist()],
            "Ward": [names_wd[c] for c in labels_wd.tolist()],
        }
    )
    _cross = (
        _pairs.group_by("k-means", "Ward")
        .len()
        .with_columns(share=pl.col("len") / pl.col("len").sum().over("k-means"))
    )
    _wide = (
        _cross.pivot(on="Ward", index="k-means", values="share")
        .fill_null(0)
        .sort("k-means")
    )
    _ward_cols = sorted(c for c in _wide.columns if c != "k-means")
    _fig = px.imshow(
        _wide.select(_ward_cols).to_numpy(),
        x=_ward_cols,
        y=_wide["k-means"].to_list(),
        text_auto=".0%",
        color_continuous_scale="Blues",
        aspect="auto",
        title="Where each k-means family's coffees land among Ward's families",
    )
    _best = _cross.sort("share", descending=True).group_by("k-means").first()
    _matched = _best.filter(pl.col("share") >= 0.75)
    agreement = ari_reading(ari)
    mo.vstack(
        [
            mo.md(f"""
    ## 7. Do the methods agree?

    **Why we're looking.** Agreement between methods with different
    assumptions is evidence that a family is in the data.

    **Method.** The **adjusted Rand index** (ARI) compares two labellings of
    the same coffees: 1 means identical groupings, 0 means no more
    agreement than chance. The cross-table shows, for each k-means family,
    how its coffees split among Ward's families.

    **What it shows.** ARI = **{ari:.2f}**, {agreement} agreement.
    {_matched.height} of {_best.height} k-means families land mostly
    (at least 75%) in a single Ward family:
    {", ".join(f"{r['k-means']} → {r['Ward']} ({r['share']:.0%})" for r in _matched.iter_rows(named=True)) or "none"}.
    The others split across several.

    **So next.** Agreement is family by family, not all or nothing. That's
    why each family needs its own grade.
    """),
            _fig,
        ]
    )
    return agreement, ari


@app.cell
def _(cluster_stability, labels_km, labels_wd, vectors):
    stability_km = cluster_stability(vectors, labels_km, method="kmeans")
    stability_wd = cluster_stability(vectors, labels_wd, method="ward")
    return stability_km, stability_wd


@app.cell
def _(
    COHERENT,
    DISSOLVING,
    STABLE,
    cluster_quality,
    labels_km,
    labels_wd,
    matrix,
    mo,
    names_km,
    names_wd,
    pl,
    stability_km,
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

    quality_km = _named(
        cluster_quality(vectors, labels_km, matrix, stability=stability_km), names_km
    )
    quality_wd = _named(
        cluster_quality(vectors, labels_wd, matrix, stability=stability_wd), names_wd
    )

    def _count(quality, grade):
        return int((quality["grade"] == grade).sum())

    def _list(quality, grade):
        return ", ".join(quality.filter(pl.col("grade") == grade)["family"]) or "none"

    trustworthy_km = quality_km.filter(pl.col("grade") == "trustworthy")["family"].to_list()
    _weakest = quality_km.sort("mean_silhouette").row(0, named=True)
    mo.vstack(
        [
            mo.md(f"""
    ## 8. The quality of every family

    **Why we're looking.** An overall score can hide one solid family next
    to two that are noise. Each family is graded on its own.

    **Method.** Four measures per family:

    - **Separation**: its mean silhouette, and the share of its coffees with
      a negative silhouette (closer to another family than to their own).
    - **Stability**: bootstrap Jaccard, now with 50 resamples.
    - **Coherence**: the share of its coffees that use at least one of its
      top five keywords. A family described by words most of its members
      don't use is a statistical average, not a style.

    The grade: **trustworthy** if stability ≥ {STABLE}, mean silhouette
    above 0 and coherence ≥ {COHERENT}; **dissolving** if stability
    below {DISSOLVING}; **tentative** otherwise. The thresholds are conventions
    (Hennig's for stability), so every measure is shown and a reader can
    disagree with a grade.

    **What it shows.** k-means: {_count(quality_km, "trustworthy")}
    trustworthy, {_count(quality_km, "tentative")} tentative,
    {_count(quality_km, "dissolving")} dissolving. Ward:
    {_count(quality_wd, "trustworthy")} trustworthy,
    {_count(quality_wd, "tentative")} tentative,
    {_count(quality_wd, "dissolving")} dissolving.

    Trustworthy k-means families: {_list(quality_km, "trustworthy")}.
    Tentative: {_list(quality_km, "tentative")}.

    The least separated k-means family is {_weakest["family"]}:
    {_weakest["negative_silhouette_share"]:.0%} of its coffees sit closer to
    another family. Families like this behave as a *catch-all* for notes
    that don't strongly match any style.

    **So next.** Look at the families on a map, keeping in mind that a map
    can only show what the grades allow.
    """),
            mo.md("**k-means**"),
            quality_km,
            mo.md("**Ward**"),
            quality_wd,
        ]
    )
    return quality_km, quality_wd, trustworthy_km


@app.cell
def _(TSNE, vectors):
    tsne_xy = TSNE(
        n_components=2, perplexity=30, random_state=0, init="pca", learning_rate="auto"
    ).fit_transform(vectors)
    return (tsne_xy,)


@app.cell
def _(FLAGS, context, matrix, pl, price_flags):
    # Everything the families are compared with, one row per clustered
    # coffee, in the same order as the vectors.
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
def _(labels_km, names_km, np, pl, quality_km, tsne_xy):
    # How well the map keeps families together: for each coffee, the share
    # of its 15 nearest neighbours on the map that are in its own family.
    from sklearn.neighbors import NearestNeighbors

    _nn = NearestNeighbors(n_neighbors=16).fit(tsne_xy)
    _idx = _nn.kneighbors(tsne_xy, return_distance=False)[:, 1:]
    _same = (labels_km[_idx] == labels_km[:, None]).mean(axis=1)
    map_agreement = (
        pl.DataFrame(
            {"family": [names_km[c] for c in labels_km.tolist()], "same": _same}
        )
        .group_by("family")
        .agg(neighbours_in_family=pl.col("same").mean())
        .join(quality_km.select("family", "grade"), on="family")
        .sort("family")
    )
    _shares = np.bincount(labels_km) / len(labels_km)
    map_chance = float((_shares**2).sum())
    return map_agreement, map_chance


@app.cell
def _(
    explain,
    labels_km,
    labels_wd,
    map_agreement,
    map_chance,
    mo,
    names_km,
    names_wd,
    pl,
    px,
    tsne_xy,
):
    _frame = explain.select("title", "origin", "process", "decade").with_columns(
        x=pl.Series(tsne_xy[:, 0]),
        y=pl.Series(tsne_xy[:, 1]),
        kmeans=pl.Series([names_km[c] for c in labels_km.tolist()]),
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

    _by_grade = map_agreement.group_by("grade").agg(pl.col("neighbours_in_family").mean())
    _grade_text = "; ".join(
        f"{r['grade']} families {r['neighbours_in_family']:.0%}"
        for r in _by_grade.sort("grade", descending=True).iter_rows(named=True)
    )
    _grade_means = dict(_by_grade.iter_rows())
    _map_reading = (
        " Trustworthy families are more compact on the map than tentative "
        "ones, as the grades would predict."
        if _grade_means.get("trustworthy", 0) > _grade_means.get("tentative", 1)
        else " Trustworthy families are *not* more compact on the map than "
        "tentative ones: t-SNE draws tidy regions either way, which is why "
        "compactness on a map is no evidence on its own."
    )
    _best = map_agreement.sort("neighbours_in_family", descending=True).row(0, named=True)
    _worst = map_agreement.sort("neighbours_in_family").row(0, named=True)
    mo.vstack(
        [
            mo.md(f"""
    ## 9. Maps

    **Why we're looking.** Fifty dimensions can't be seen. A map gives an
    intuition for how the families sit relative to each other and whether
    other variables follow the same regions.

    **Method.** **t-SNE** squeezes the 50-D vectors into 2-D while trying to
    keep each coffee's *nearest neighbours* nearby (perplexity 30, roughly
    the number of neighbours it attends to). It's computed once and reused
    for every colouring, so the maps are directly comparable.

    Read it with care. t-SNE preserves **who is near whom**, not distances
    between far-apart groups, not group sizes, and not density: two blobs
    far apart on the map may be no further apart in 50-D than two blobs
    that touch. It also tends to draw clumps even in data with no clusters.
    So the map illustrates the families; the grades in section 8 are the
    evidence.

    To put a number on the picture: for each coffee, the share of its 15
    nearest neighbours *on the map* that belong to its own k-means family.
    If families were scattered at random it would be about
    {map_chance:.0%}.

    **What it shows.** On average: {_grade_text}.{_map_reading} The most compact family on
    the map is {_best["family"]} ({_best["neighbours_in_family"]:.0%} of
    neighbours shared); the least is {_worst["family"]}
    ({_worst["neighbours_in_family"]:.0%}). Use the tabs to see whether
    origin, process or decade follow the same regions; section 10 measures
    it.

    **So next.** Measure what the families go with.
    """),
            map_agreement,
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
def _(FLAGS, cramers_v, explain, labels_km, mo, names_km, pl, px):
    _with = explain.with_columns(family=pl.Series([names_km[c] for c in labels_km.tolist()]))
    _families = _with["family"].to_list()
    _variables = {
        "origin": _with["origin"].to_list(),
        "roast": _with["roast"].to_list(),
        "decade": _with["decade"].to_list(),
        "process": _with["process"].to_list(),
        **{f"flag: {f}": _with[f].to_list() for f in FLAGS},
    }
    associations = pl.DataFrame(
        {
            "variable": list(_variables),
            "cramers_v": [cramers_v(_families, values) for values in _variables.values()],
        }
    ).sort("cramers_v", descending=True)

    def _top(column):
        return (
            _with.group_by("family", column)
            .len()
            .with_columns(share=pl.col("len") / pl.col("len").sum().over("family"))
            .sort("share", descending=True)
            .group_by("family")
            .first()
            .select("family", pl.format("{} ({}%)", column, (pl.col("share") * 100).round(0).cast(pl.Int64)).alias(f"top {column}"))
        )

    _profile = (
        _with.group_by("family")
        .agg(
            coffees=pl.len(),
            rating_vs_year=pl.col("rating_vs_year").mean().round(2),
            median_price_100g=pl.col("price_per_100g_real").median().round(2),
            priced=pl.col("price_per_100g_real").is_not_null().sum(),
            **{f: (pl.col(f).mean() * 100).round(1) for f in FLAGS},
        )
        .join(_top("origin"), on="family")
        .join(_top("roast"), on="family")
        .sort("family")
    )
    _fig = px.bar(
        associations,
        x="cramers_v",
        y="variable",
        orientation="h",
        title="How strongly each variable goes with the k-means family (Cramér's V)",
    )
    _fig.update_yaxes(categoryorder="total ascending")
    _strongest = associations.row(0, named=True)
    _ratings = _profile.sort("rating_vs_year")
    _prices = _profile.filter(pl.col("priced") > 0).sort("median_price_100g")
    _low_r, _high_r = _ratings.row(0, named=True), _ratings.row(-1, named=True)
    _low_p, _high_p = _prices.row(0, named=True), _prices.row(-1, named=True)
    _decade_rank = associations["variable"].to_list().index("decade") + 1
    _decade_v = float(associations.filter(pl.col("variable") == "decade")["cramers_v"][0])
    _next = (
        f"Decade ranks first of {associations.height} variables (V = {_decade_v:.2f}): "
        "the families might partly be *eras of writing* rather than styles "
        "of coffee. That needs its own check."
        if _decade_rank == 1
        else f"Decade ranks {_decade_rank} of {associations.height} variables "
        f"(V = {_decade_v:.2f}). Even so, check directly whether any family "
        "is mostly one era's vocabulary."
    )
    _strength = (
        "strong" if _strongest["cramers_v"] >= 0.3 else "moderate" if _strongest["cramers_v"] >= 0.15 else "weak"
    )
    mo.vstack(
        [
            mo.md(f"""
    ## 10. What the families go with

    **Why we're looking.** Families defined only by words become interesting
    if they line up with things the words didn't use: where a coffee is
    from, how it was processed, how dark it's roasted, how well it scored,
    what it cost.

    **Method.** For each k-means family: the commonest origin and roast with
    their shares, the share of coffees with each process flag (from the
    title and notes, as in the price analysis), the mean rating relative to
    its review year's mean (so families from high-scoring years don't look
    better just for that), and the median inflation-adjusted price per
    100 g among coffees with a converted price (the *priced* column).
    Origins in fewer than 30 coffees are pooled as Other.

    How strongly a variable goes with the families is measured by
    **Cramér's V** (bias-corrected): 0 means the variable's mix is the same
    in every family, 1 means the family determines it. Roughly, 0.1 is weak,
    0.3 strong.

    **What it shows.** The strongest association is with
    **{_strongest["variable"]}** (V = {_strongest["cramers_v"]:.2f}, {_strength}).
    Ratings differ by family: {_high_r["family"]} averages
    {_high_r["rating_vs_year"]:+.2f} points against its year,
    {_low_r["family"]} {_low_r["rating_vs_year"]:+.2f}. So do prices: median
    \\${_high_p["median_price_100g"]:.2f} per 100 g for {_high_p["family"]},
    \\${_low_p["median_price_100g"]:.2f} for {_low_p["family"]}.

    **So next.** {_next}
    """),
            _fig,
            _profile,
        ]
    )
    return (associations,)


@app.cell
def _(explain, labels_km, pl):
    # The era check's numbers, shared by the next two cells.
    _with = explain.with_columns(family=pl.Series(labels_km.tolist()))
    decade_mix = (
        _with.group_by("family", "decade")
        .len()
        .with_columns(share=pl.col("len") / pl.col("len").sum().over("family"))
    )
    top_decade_share = float(decade_mix["share"].max())
    return decade_mix, top_decade_share


@app.cell
def _(
    adjusted_rand_score,
    ari_reading,
    associations,
    chosen_k,
    cluster,
    context,
    cramers_v,
    era_reading,
    era_vocabulary,
    explain,
    keyword_matrix,
    labels_km,
    matched_vocabulary,
    matrix,
    np,
    pairs,
    pl,
    reduce,
    top_decade_share,
):
    era_v = float(associations.filter(pl.col("variable") == "decade")["cramers_v"][0])
    era_triggered = era_v >= 0.3 or top_decade_share > 0.6
    remedy = None
    if era_triggered:
        _index = {slug: i for i, slug in enumerate(matrix.slugs)}
        _decade_of = np.array(explain["decade"].to_list())

        def _recluster(vocabulary):
            # Re-cluster on a restricted vocabulary; return the new labels and
            # the positions of their coffees among the original ones.
            restricted = keyword_matrix(pairs, vocabulary=vocabulary)
            keep = [i for i, slug in enumerate(restricted.slugs) if slug in _index]
            labels = cluster(reduce(restricted).vectors, chosen_k, method="kmeans")
            positions = np.array([_index[restricted.slugs[i]] for i in keep])
            return restricted, labels[keep], positions

        _vocabulary = era_vocabulary(pairs, context.select("slug", "review_year"))
        _era_matrix, _era_labels, _pos = _recluster(_vocabulary)
        _original = labels_km[_pos]
        _decades = _decade_of[_pos].tolist()
        _v_same = cramers_v(_original.tolist(), _decades)
        _v_after = cramers_v(_era_labels.tolist(), _decades)
        _ari = float(adjusted_rand_score(_original, _era_labels))
        _controls = []
        for _seed in range(5):
            _m, _l, _p = _recluster(
                matched_vocabulary(matrix, frozenset(_era_matrix.keywords), seed=_seed)
            )
            _controls.append(float(adjusted_rand_score(labels_km[_p], _l)))
        _removed = sorted(set(matrix.keywords) - set(_era_matrix.keywords))
        _old = (
            pairs.filter(pl.col("keyword").is_in(_removed))
            .group_by("keyword")
            .len()
            .sort("len", descending=True)
            .head(12)["keyword"]
            .to_list()
        )
        _reading = era_reading(_v_same, _v_after)
        _link = {
            "carried_by_era_words": (
                f"On the same coffees, the family-decade link falls from "
                f"V = {_v_same:.2f} to {_v_after:.2f} once only all-era words "
                "are used: it is carried by words that weren't used in every "
                "decade. That fits a change in *how notes were written*, but "
                "equally a change in *the coffees* (if, say, coffees described "
                "with cocoa nib and juicy acidity are mostly recent). This test "
                "can't tell the two apart"
            ),
            "persists": (
                f"On the same coffees, the family-decade link stays about the "
                f"same (V = {_v_same:.2f}, then {_v_after:.2f}) with only "
                "all-era words: the families differ by decade in ways that "
                "words used in every decade also see, so it isn't only new "
                "vocabulary"
            ),
            "rises": (
                f"On the same coffees, the family-decade link rises (V = "
                f"{_v_same:.2f}, then {_v_after:.2f}) with only all-era words, "
                "so era-specific words aren't what links families to decades"
            ),
        }[_reading]
        _low, _high = min(_controls), max(_controls)
        _vs_control = (
            f"about as much as same-sized, frequency-matched random "
            f"vocabularies change them (ARI {_low:.2f} to {_high:.2f}), so the "
            f"change in the families is mostly what shrinking the vocabulary "
            f"to {len(_era_matrix.keywords)} words does, not evidence about era"
            if _low <= _ari <= _high
            else f"more than same-sized, frequency-matched random vocabularies "
            f"change them (ARI {_low:.2f} to {_high:.2f}): losing the "
            f"era-specific words in particular reshapes the families"
            if _ari < _low
            else f"less than same-sized, frequency-matched random vocabularies "
            f"change them (ARI {_low:.2f} to {_high:.2f}): the all-era words "
            f"keep more of the family structure than chance would"
        )
        remedy = {
            "keywords": len(_era_matrix.keywords),
            "removed": len(_removed),
            "old": _old,
            "coffees": len(_pos),
            "ari": _ari,
            "agreement": ari_reading(_ari),
            "v_same": _v_same,
            "v_after": _v_after,
            "reading": _reading,
            "link": _link,
            "vs_control": _vs_control,
        }
    return era_triggered, era_v, remedy


@app.cell
def _(
    decade_mix,
    era_triggered,
    era_v,
    mo,
    names_km,
    pairs,
    pl,
    px,
    remedy,
    top_decade_share,
):
    _fig = px.bar(
        decade_mix.with_columns(
            family=pl.col("family").replace_strict(names_km)
        ).sort("decade"),
        x="share",
        y="family",
        color="decade",
        orientation="h",
        title="Each k-means family's coffees by decade reviewed",
    )
    _fig.update_xaxes(tickformat=".0%")
    if not era_triggered:
        _result = f"""
    **What it shows.** Cramér's V between family and decade is
    {era_v:.2f}, and no family has more than 60% of its coffees in one
    decade (the largest share is {top_decade_share:.0%}). The check doesn't
    fire, so the families stand as they are.
    """
    else:
        _result = f"""
    **What it shows.** Cramér's V between family and decade is
    **{era_v:.2f}**, and the largest single-decade share of a family is
    {top_decade_share:.0%}. The check fires.

    **The remedy.** Keep only keywords used in at least 1% of reviews in
    every decade, so no family can be defined by a word that only one era
    used, and re-cluster with the same k. That rule is harsh here: it keeps
    only **{remedy["keywords"]:,} keywords** ({remedy["removed"]:,} removed;
    the most used of those are {", ".join(remedy["old"])}), and only
    {remedy["coffees"]:,} coffees still have 5 or more of them. So two extra
    precautions:

    - **Like for like.** The decade link is measured before and after on
      the same {remedy["coffees"]:,} coffees.
    - **A control.** Five times, pick a random vocabulary of the same size,
      matched keyword by keyword on how often the words are used, and
      re-cluster. That shows how much any vocabulary this small changes the
      families, era or not.

    **Result.** The all-era families agree with the originals at ARI =
    **{remedy["ari"]:.2f}** ({remedy["agreement"]} agreement). That's
    {remedy["vs_control"]}.

    {remedy["link"]}.
    """
    mo.vstack(
        [
            mo.md(
                r"""
    ## 11. The era check

    **Why we're looking.** The reviews span three decades, and tasting
    language changed over that time: some words fell out of use, others
    arrived. A family could reflect *when* a note was written rather than
    how the coffee tasted.

    **Method.** Cramér's V between family and decade, plus each family's
    decade mix. The check fires if V ≥ 0.3 or any family has more than 60%
    of its coffees in one decade.
    """
                + _result
                + r"""
    **So next.** Pull it together.
    """
            ),
            _fig,
        ]
    )


@app.cell
def _(
    agreement,
    ari,
    associations,
    chosen_k,
    era_triggered,
    era_v,
    matrix,
    mo,
    quality_km,
    quality_wd,
    remedy,
    scores,
    trustworthy_km,
):
    _strongest = associations.row(0, named=True)
    _max_sil = float(scores["silhouette"].max())
    _separation = (
        f"silhouettes stay at or below {_max_sil:.2f} at every k, for both methods"
        if _max_sil < 0.25
        else f"silhouettes reach {_max_sil:.2f}, so some k separates them reasonably"
    )
    _stab_km = float(quality_km["stability"].mean())
    _stab_wd = float(quality_wd["stability"].mean())
    _stability = (
        "less stable" if _stab_wd < _stab_km else "at least as stable"
    ) + f" (mean family stability {_stab_wd:.2f}, against {_stab_km:.2f})"
    _ward_trust = int((quality_wd["grade"] == "trustworthy").sum())
    _era = (
        f"Family and decade go together (V = {era_v:.2f}). Re-clustering on "
        f"the {remedy['keywords']} keywords used in every decade changes the "
        f"families {remedy['vs_control']}. {remedy['link']}."
        if era_triggered
        else f"Families don't mostly reflect when a note was written (V = {era_v:.2f})."
    )
    mo.md(f"""
    ## 12. What we learned, and what's still open

    **Findings.**

    1. Tasting notes from {len(matrix.slugs):,} coffees form a **continuum
       with denser regions**, not separate islands: {_separation}.
    2. Even so, k-means finds **{chosen_k} families that reliably come back**
       under resampling. {len(trustworthy_km)} of them pass every quality
       test ({", ".join(trustworthy_km) or "none"}); the rest are
       tentative or dissolving, and the table in section 8 says why.
    3. Ward's method, with different assumptions, shows {agreement}
       agreement with k-means (ARI = {ari:.2f}) and is {_stability}: {_ward_trust} of its
       {quality_wd.height} families grade trustworthy, against
       {int((quality_km["grade"] == "trustworthy").sum())} for k-means.
    4. The families go most strongly with **{_strongest["variable"]}**
       (Cramér's V = {_strongest["cramers_v"]:.2f}).
    5. {_era}

    **Limits.**

    - Keywords are extracted from the notes by the pipeline, and synonyms
      ("chocolate", "chocolaty", "cocoa") count as separate words until the
      SVD step merges what it can.
    - One reviewer's vocabulary dominates: these are families in *how
      Coffee Review describes coffee*, which isn't the same as how coffee
      tastes.
    - k is chosen for stability, which favours fewer, broader families.
      Finer styles may exist inside them but can't be separated reliably
      with keywords alone.

    **Next.** The design's next step is **text embeddings**: represent each
    note with a sentence-embedding model, which knows that "cocoa" and
    "chocolaty" mean nearly the same thing, and re-run the same pipeline
    (k scan, both methods, the same quality grades, the same era check). The
    comparison with this notebook is the point: whether embeddings give
    clearer, more stable families, or the same ones with less work.
    """)


if __name__ == "__main__":
    app.run()
