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
from sklearn.cluster import KMeans
from sklearn.decomposition import TruncatedSVD
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.metrics import (
    calinski_harabasz_score,
    davies_bouldin_score,
    silhouette_score,
)
from sklearn.preprocessing import normalize

if TYPE_CHECKING:
    from collections.abc import Sequence

    import duckdb

Method = Literal["kmeans", "ward"]
"""The two clustering methods compared."""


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
