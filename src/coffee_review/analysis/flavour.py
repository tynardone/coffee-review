"""Flavour families from tasting-note keywords: the tested parts of M9c.

The notebook ``notebooks/flavour_clusters.py`` tells the story; this module
holds the steps whose mistakes would turn into findings: which keywords and
reviews count, how they become vectors, the two clusterings, and the quality
measures that decide whether a family is real.

Only gold ``review_keywords`` for the tasting note (``blind_assessment``)
are clustered; review text is never read.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from importlib.resources import files
from typing import TYPE_CHECKING, Literal

import numpy as np
import polars as pl
from scipy import sparse
from scipy.cluster.hierarchy import fcluster, linkage
from scipy.stats import chi2_contingency
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_samples,
    silhouette_score,
)
from sklearn.preprocessing import normalize

if TYPE_CHECKING:
    from collections.abc import Sequence

    import duckdb

Method = Literal["kmeans", "ward"]
"""The two clustering methods compared."""

Grade = Literal["trustworthy", "tentative", "dissolving"]
"""How far a cluster can be believed."""

STABLE = 0.75
"""Bootstrap Jaccard stability at or above which a cluster is stable."""

DISSOLVING = 0.6
"""Stability below which a cluster dissolves under resampling."""

COHERENT = 0.8
"""Share of members carrying a top keyword for a cluster to be coherent."""

MIN_SHARE = 0.10
"""Share of a cluster's members a keyword needs to be one of its top keywords."""


def load_tasting_keywords(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """Distinct ``slug, keyword`` pairs from tasting notes, green coffees left out."""
    frame: pl.DataFrame = con.sql(
        """
        select distinct k.slug, k.keyword
        from review_keywords k
        join reviews r using (slug)
        where k.field = 'blind_assessment'
          and not coalesce(r.sold_green, false)
        order by k.slug, k.keyword
        """
    ).pl()
    return frame


def load_context(con: duckdb.DuckDBPyConnection) -> pl.DataFrame:
    """What the families are explained with, one row per non-green review.

    ``price_per_100g_real`` is null unless the price converted.
    ``notes_keywords`` is the sorted list of the review's notes-field
    keywords (empty when none), for the process flags.
    """
    frame: pl.DataFrame = con.sql(
        """
        with notes as (
            select slug, list(distinct keyword order by keyword) as keywords
            from review_keywords
            where field = 'notes'
            group by slug
        )
        select
            r.slug, r.title, r.roaster, r.review_year, r.origin_country,
            r.roast_level, r.rating,
            case when r.price_conversion = 'converted'
                 then r.price_per_100g_real end as price_per_100g_real,
            coalesce(n.keywords, []::varchar[]) as notes_keywords
        from reviews r
        left join notes n using (slug)
        where not coalesce(r.sold_green, false)
        order by r.slug
        """
    ).pl()
    return frame


@dataclass(frozen=True)
class KeywordMatrix:
    """Reviews × keywords, 1 where the review's tasting note has the keyword.

    ``dropped`` lists reviews left out for having too few vocabulary keywords.
    """

    matrix: sparse.csr_matrix
    slugs: tuple[str, ...]
    keywords: tuple[str, ...]
    dropped: tuple[str, ...]


def keyword_matrix(
    pairs: pl.DataFrame,
    *,
    min_reviews: int = 20,
    min_keywords: int = 5,
    vocabulary: frozenset[str] | None = None,
) -> KeywordMatrix:
    """The binary review × keyword matrix.

    Args:
        pairs: ``slug, keyword`` pairs.
        min_reviews: A keyword joins the vocabulary if at least this many
            distinct reviews use it.
        min_keywords: A review is kept if it has at least this many
            vocabulary keywords; the rest go to ``dropped``.
        vocabulary: If given, keywords outside it are left out too.
    """
    pairs = pairs.select("slug", "keyword").unique()
    counts = pairs.group_by("keyword").agg(reviews=pl.len())
    words = set(counts.filter(pl.col("reviews") >= min_reviews)["keyword"].to_list())
    if vocabulary is not None:
        words &= vocabulary
    kept = pairs.filter(pl.col("keyword").is_in(words))
    per_review = kept.group_by("slug").agg(n=pl.len())
    slugs = sorted(per_review.filter(pl.col("n") >= min_keywords)["slug"].to_list())
    dropped = sorted(set(pairs["slug"].to_list()) - set(slugs))
    keywords = sorted(words)
    row_of = {slug: i for i, slug in enumerate(slugs)}
    col_of = {keyword: j for j, keyword in enumerate(keywords)}
    cells = kept.filter(pl.col("slug").is_in(slugs))
    rows = np.array([row_of[s] for s in cells["slug"].to_list()], dtype=np.int64)
    cols = np.array([col_of[k] for k in cells["keyword"].to_list()], dtype=np.int64)
    matrix = sparse.csr_matrix(
        (np.ones(len(rows)), (rows, cols)), shape=(len(slugs), len(keywords))
    )
    return KeywordMatrix(matrix, tuple(slugs), tuple(keywords), tuple(dropped))


def era_vocabulary(
    pairs: pl.DataFrame, years: pl.DataFrame, *, min_share: float = 0.01
) -> frozenset[str]:
    """Keywords used in at least ``min_share`` of the reviews of every decade.

    Args:
        pairs: ``slug, keyword`` pairs.
        years: ``slug, review_year``; a decade is ``review_year // 10 * 10``.
        min_share: The share of a decade's reviews (those in ``pairs``) a
            keyword must reach in every decade.
    """
    dated = (
        pairs.select("slug", "keyword")
        .unique()
        .join(years.select("slug", "review_year"), on="slug")
        .with_columns(decade=pl.col("review_year") // 10 * 10)
    )
    sizes = dated.group_by("decade").agg(reviews=pl.col("slug").n_unique())
    shares = (
        dated.group_by("decade", "keyword")
        .agg(n=pl.col("slug").n_unique())
        .join(sizes, on="decade")
        .with_columns(share=pl.col("n") / pl.col("reviews"))
    )
    decades = sizes.height
    passing = (
        shares.filter(pl.col("share") >= min_share)
        .group_by("keyword")
        .agg(decades=pl.len())
        .filter(pl.col("decades") == decades)
    )
    return frozenset(passing["keyword"].to_list())


def load_structure_words() -> frozenset[str]:
    """Tasting-note keywords about structure, not flavour.

    From ``lookups/structure_words.csv``: acidity, body, mouthfeel, finish
    and balance terms. Any keyword not listed counts as flavour.
    """
    text = (
        files("coffee_review.analysis.lookups")
        .joinpath("structure_words.csv")
        .read_text(encoding="utf-8")
    )
    return frozenset(
        row["keyword"].strip().lower() for row in csv.DictReader(text.splitlines())
    )


@dataclass(frozen=True)
class Reduced:
    """Reviews as unit-length vectors, and the variance each component keeps."""

    vectors: np.ndarray
    explained_variance_ratio: np.ndarray


def reduce(matrix: KeywordMatrix, *, components: int = 50, seed: int = 0) -> Reduced:
    """TF-IDF, then truncated SVD (latent semantic analysis), then unit rows.

    With unit-length rows, Euclidean distance ranks pairs the same way as
    cosine distance, which is what k-means and Ward then use.
    ``components`` is capped at one less than the number of keywords.
    """
    weighted = TfidfTransformer().fit_transform(matrix.matrix)
    components = min(components, len(matrix.keywords) - 1)
    svd = TruncatedSVD(n_components=components, random_state=seed)
    vectors = normalize(svd.fit_transform(weighted))
    return Reduced(vectors, svd.explained_variance_ratio_)


def cluster_kmeans(
    vectors: np.ndarray, k: int, *, seed: int = 0, n_init: int = 20
) -> np.ndarray:
    """k-means labels, numbered 0..k-1."""
    labels: np.ndarray = KMeans(
        n_clusters=k, n_init=n_init, random_state=seed
    ).fit_predict(vectors)
    return labels


def ward_tree(vectors: np.ndarray) -> np.ndarray:
    """The Ward linkage tree (SciPy), to cut at any number of clusters."""
    tree: np.ndarray = linkage(vectors, method="ward")
    return tree


def cluster_ward(
    vectors: np.ndarray, k: int, *, tree: np.ndarray | None = None
) -> np.ndarray:
    """Ward labels at ``k`` clusters, numbered 0..k-1 in order of first row."""
    tree = ward_tree(vectors) if tree is None else tree
    raw = fcluster(tree, k, criterion="maxclust")
    order = {label: i for i, label in enumerate(dict.fromkeys(raw.tolist()))}
    return np.array([order[label] for label in raw.tolist()], dtype=np.int64)


def cluster(
    vectors: np.ndarray, k: int, *, method: Method, seed: int = 0, n_init: int = 20
) -> np.ndarray:
    """Labels from either method."""
    if method == "kmeans":
        return cluster_kmeans(vectors, k, seed=seed, n_init=n_init)
    return cluster_ward(vectors, k)


def k_scores(
    vectors: np.ndarray, ks: Sequence[int], *, method: Method, seed: int = 0
) -> pl.DataFrame:
    """Internal quality scores for each number of clusters.

    Silhouette (higher is better, -1 to 1), Calinski-Harabasz (higher is
    better) and Davies-Bouldin (lower is better). Ward reuses one tree.
    """
    tree = ward_tree(vectors) if method == "ward" else None
    rows = []
    for k in ks:
        labels = (
            cluster_kmeans(vectors, k, seed=seed)
            if method == "kmeans"
            else cluster_ward(vectors, k, tree=tree)
        )
        rows.append(
            {
                "k": k,
                "silhouette": float(silhouette_score(vectors, labels)),
                "calinski_harabasz": float(calinski_harabasz_score(vectors, labels)),
                "davies_bouldin": float(davies_bouldin_score(vectors, labels)),
            }
        )
    return pl.DataFrame(rows)


def _check_labels(labels: np.ndarray) -> int:
    """The number of clusters, after checking labels run 0..k-1 with none missing."""
    k = int(labels.max()) + 1 if len(labels) else 0
    if labels.min() < 0 or len(np.unique(labels)) != k:
        msg = "cluster labels must be numbered 0..k-1 with no gaps"
        raise ValueError(msg)
    return k


def _best_jaccard(
    labels: np.ndarray, present: np.ndarray, resampled: np.ndarray
) -> np.ndarray:
    """Each original cluster's best Jaccard match among the resample's clusters.

    Args:
        labels: Original labels 0..k-1 for every review.
        present: Which reviews were drawn into the resample.
        resampled: The resample's label for each drawn review (any value
            where ``present`` is false).

    A cluster with no members drawn scores 0.
    """
    k = int(labels.max()) + 1
    original = labels[present]
    fresh = resampled[present]
    m = int(fresh.max()) + 1
    table = np.zeros((k, m))
    np.add.at(table, (original, fresh), 1)
    sizes_a = table.sum(axis=1, keepdims=True)
    sizes_b = table.sum(axis=0, keepdims=True)
    union = sizes_a + sizes_b - table
    jaccard = np.divide(table, union, out=np.zeros_like(table), where=union > 0)
    best: np.ndarray = jaccard.max(axis=1)
    return best


def _resample_labels(
    vectors: np.ndarray,
    idx: np.ndarray,
    ks: Sequence[int],
    *,
    method: Method,
    seed: int,
    n_init: int,
) -> dict[int, np.ndarray]:
    """Per-review labels from clustering one bootstrap resample at each k.

    A review drawn more than once takes its copies' label (identical points
    always share one); undrawn reviews get -1.
    """
    sample = vectors[idx]
    tree = ward_tree(sample) if method == "ward" else None
    out = {}
    for k in ks:
        drawn = (
            cluster_kmeans(sample, k, seed=seed, n_init=n_init)
            if method == "kmeans"
            else cluster_ward(sample, k, tree=tree)
        )
        label_of = np.full(len(vectors), -1, dtype=np.int64)
        label_of[idx] = drawn
        out[k] = label_of
    return out


def cluster_stability(
    vectors: np.ndarray,
    labels: np.ndarray,
    *,
    method: Method,
    boots: int = 50,
    seed: int = 0,
    n_init: int = 20,
) -> pl.DataFrame:
    """Bootstrap Jaccard stability of each cluster (Hennig 2007).

    Each draw resamples the reviews with replacement, clusters the resample
    with the same method and k, and scores each original cluster by its best
    Jaccard overlap with a resample cluster, counting only drawn reviews.
    Stability is the mean over draws: near 1 means the cluster comes back
    every time.
    """
    k = _check_labels(labels)
    rng = np.random.default_rng(seed)
    n = len(vectors)
    scores = np.zeros((boots, k))
    for b in range(boots):
        idx = rng.integers(0, n, n)
        present = np.zeros(n, dtype=bool)
        present[idx] = True
        resampled = _resample_labels(
            vectors, idx, [k], method=method, seed=seed + b, n_init=n_init
        )[k]
        scores[b] = _best_jaccard(labels, present, resampled)
    return pl.DataFrame({"cluster": np.arange(k), "stability": scores.mean(axis=0)})


def stability_scan(
    vectors: np.ndarray,
    ks: Sequence[int],
    *,
    method: Method,
    boots: int = 20,
    seed: int = 0,
    n_init: int = 5,
) -> pl.DataFrame:
    """Mean and minimum cluster stability at each k, for choosing k.

    Lighter than :func:`cluster_stability` (fewer draws, fewer k-means
    restarts); Ward builds one tree per draw and cuts it at every k.
    """
    rng = np.random.default_rng(seed)
    n = len(vectors)
    tree = ward_tree(vectors) if method == "ward" else None
    originals = {
        k: (
            cluster_kmeans(vectors, k, seed=seed, n_init=n_init)
            if method == "kmeans"
            else cluster_ward(vectors, k, tree=tree)
        )
        for k in ks
    }
    scores: dict[int, list[np.ndarray]] = {k: [] for k in ks}
    for b in range(boots):
        idx = rng.integers(0, n, n)
        present = np.zeros(n, dtype=bool)
        present[idx] = True
        resampled = _resample_labels(
            vectors, idx, ks, method=method, seed=seed + b, n_init=n_init
        )
        for k in ks:
            scores[k].append(_best_jaccard(originals[k], present, resampled[k]))
    rows = []
    for k in ks:
        per_cluster = np.mean(scores[k], axis=0)
        rows.append(
            {
                "k": k,
                "mean_stability": float(per_cluster.mean()),
                "min_stability": float(per_cluster.min()),
            }
        )
    return pl.DataFrame(rows)


def top_keywords(
    matrix: KeywordMatrix,
    labels: np.ndarray,
    *,
    n: int = 5,
    min_share: float = MIN_SHARE,
) -> pl.DataFrame:
    """Each cluster's most distinctive keywords.

    A keyword's ``share`` is the fraction of the cluster's members carrying
    it, ``lift`` that share over its share among all reviews, and ``score``
    is ``share * log(lift)``. Only keywords with ``share >= min_share`` and
    ``lift > 1`` count, so a rare word with a big lift in a handful of
    reviews can't name a family, nor can a word every family uses.
    """
    dense = matrix.matrix
    overall = np.asarray(dense.mean(axis=0)).ravel()
    rows: list[dict[str, object]] = []
    for c in np.unique(labels):
        share = np.asarray(dense[labels == c].mean(axis=0)).ravel()
        lift = np.divide(share, overall, out=np.zeros_like(share), where=overall > 0)
        keep = (share >= min_share) & (lift > 1)
        score = np.where(keep, share * np.log(np.where(lift > 0, lift, 1.0)), -np.inf)
        order = [j for j in np.argsort(-score, kind="stable")[:n] if keep[j]]
        rows.extend(
            {
                "cluster": int(c),
                "rank": rank,
                "keyword": matrix.keywords[j],
                "share": float(share[j]),
                "lift": float(lift[j]),
                "score": float(score[j]),
            }
            for rank, j in enumerate(order, start=1)
        )
    schema = {
        "cluster": pl.Int64,
        "rank": pl.Int64,
        "keyword": pl.String,
        "share": pl.Float64,
        "lift": pl.Float64,
        "score": pl.Float64,
    }
    return pl.DataFrame(rows, schema=schema)


def grade(stability: float, mean_silhouette: float, coherence: float) -> Grade:
    """Trustworthy, tentative or dissolving, from the three measures."""
    if stability < DISSOLVING:
        return "dissolving"
    if stability >= STABLE and mean_silhouette > 0 and coherence >= COHERENT:
        return "trustworthy"
    return "tentative"


def cluster_quality(
    vectors: np.ndarray,
    labels: np.ndarray,
    matrix: KeywordMatrix,
    *,
    stability: pl.DataFrame,
) -> pl.DataFrame:
    """One row per cluster: size, separation, stability, coherence, grade.

    ``coherence`` is the share of members carrying at least one of the
    cluster's top keywords (0 when it has none).
    """
    silhouettes = silhouette_samples(vectors, labels)
    tops = top_keywords(matrix, labels)
    column = {keyword: j for j, keyword in enumerate(matrix.keywords)}
    stable = dict(stability.select("cluster", "stability").iter_rows())
    rows = []
    for c in sorted(np.unique(labels).tolist()):
        members = labels == c
        words = tops.filter(pl.col("cluster") == c)["keyword"].to_list()
        if words:
            cols = [column[w] for w in words]
            carries = np.asarray(matrix.matrix[members][:, cols].sum(axis=1)).ravel()
            coherence = float((carries > 0).mean())
        else:
            coherence = 0.0
        sil = silhouettes[members]
        stab = float(stable[c])
        rows.append(
            {
                "cluster": c,
                "size": int(members.sum()),
                "mean_silhouette": float(sil.mean()),
                "negative_silhouette_share": float((sil < 0).mean()),
                "stability": stab,
                "coherence": coherence,
                "top_keywords": ", ".join(words),
                "grade": grade(stab, float(sil.mean()), coherence),
            }
        )
    return pl.DataFrame(rows)


def cramers_v(a: Sequence[object], b: Sequence[object]) -> float:
    """Bias-corrected Cramér's V (Bergsma 2013) between two categoricals.

    0 means no association and 1 complete association. Returns 0 when
    either variable has only one level.
    """
    _, rows = np.unique(np.array([str(x) for x in a]), return_inverse=True)
    _, cols = np.unique(np.array([str(x) for x in b]), return_inverse=True)
    table = np.zeros((rows.max() + 1, cols.max() + 1))
    np.add.at(table, (rows, cols), 1)
    r, k = table.shape
    if r < 2 or k < 2:
        return 0.0
    n = table.sum()
    chi2 = chi2_contingency(table, correction=False)[0]
    phi2 = max(0.0, chi2 / n - (k - 1) * (r - 1) / (n - 1))
    r_corr = r - (r - 1) ** 2 / (n - 1)
    k_corr = k - (k - 1) ** 2 / (n - 1)
    denominator = min(k_corr - 1, r_corr - 1)
    if denominator <= 0:
        return 0.0
    return float(np.sqrt(phi2 / denominator))


def ari_reading(ari: float) -> Literal["weak", "partial", "close"]:
    """Words for an adjusted Rand index: below 0.3 weak, from 0.65 close."""
    if ari >= 0.65:
        return "close"
    if ari >= 0.3:
        return "partial"
    return "weak"


def era_reading(
    before: float, after: float, *, margin: float = 0.1
) -> Literal["carried_by_era_words", "persists", "rises"]:
    """What re-clustering on all-era keywords did to the family-decade link.

    Args:
        before: Cramér's V between the original families and decade.
        after: The same for the families from the all-era vocabulary,
            computed on the same coffees as ``before``.
        margin: How far V must move to count as a change.
    """
    if after <= before - margin:
        return "carried_by_era_words"
    if after >= before + margin:
        return "rises"
    return "persists"


def matched_vocabulary(
    matrix: KeywordMatrix, target: frozenset[str], *, seed: int = 0, pool: int = 5
) -> frozenset[str]:
    """A random control vocabulary, frequency-matched to ``target``.

    For each target keyword (commonest first), picks at random one of the
    ``pool`` unused non-target keywords whose review counts are closest.
    The result is disjoint from ``target`` and, while keywords last, the
    same size. Used to see how much re-clustering on any vocabulary that
    small changes the families.
    """
    rng = np.random.default_rng(seed)
    counts = np.asarray(matrix.matrix.sum(axis=0)).ravel()
    count_of = dict(zip(matrix.keywords, counts.tolist(), strict=True))
    available = [k for k in matrix.keywords if k not in target]
    chosen: set[str] = set()
    for keyword in sorted(target & set(count_of), key=lambda k: -count_of[k]):
        if not available:
            break
        nearest = sorted(available, key=lambda k: abs(count_of[k] - count_of[keyword]))
        pick = nearest[int(rng.integers(0, min(pool, len(nearest))))]
        chosen.add(pick)
        available.remove(pick)
    return frozenset(chosen)
