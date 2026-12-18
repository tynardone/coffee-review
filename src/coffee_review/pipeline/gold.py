"""The gold stage: the enriched tables → the gold tables, built by dbt.

``run_gold`` checks the enriched layer is there and was built for the
configured reference year, then runs ``dbt build`` on the project in ``dbt/``
(models and their tests) into a DuckDB file, ``data/gold/coffee.duckdb``.
dbt reshapes and summarises; it doesn't clean (ADR 0012). The gold tables:

- ``reviews``: one row per roasted review, without the review text;
- ``roasters``: one row per roaster, summarised from ``reviews``;
- ``green_reviews``: one row per green-coffee review.
"""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import polars as pl

from coffee_review.storage.layers import layer_dir
from coffee_review.storage.silver.enriched_store import EnrichedLayerMissingError
from coffee_review.storage.silver.keywords_store import KeywordsLayerMissingError

if TYPE_CHECKING:
    from collections.abc import Callable

    from coffee_review.config import Settings

logger = logging.getLogger(__name__)

# The repo's dbt/ folder, found from this file (src/coffee_review/pipeline/),
# so the stage works from any working directory.
DBT_PROJECT_DIR = Path(__file__).resolve().parents[3] / "dbt"
GOLD_TABLES = ("reviews", "roasters", "green_reviews", "review_keywords")
GOLD_PATH_VARIABLE = "COFFEE_REVIEW_GOLD_PATH"
_YEAR_COLUMN = re.compile(r"^price_usd_(\d{4})$")


class GoldBuildError(Exception):
    """dbt couldn't build the gold tables, or one of their tests failed."""


class BaseYearMismatchError(Exception):
    """The enriched tables were built for a different reference year."""


@dataclass(frozen=True)
class GoldRunResult:
    """What a gold run produced.

    Attributes:
        rows: Rows in each gold table.
        tests_passed: How many dbt tests passed.
        elapsed_seconds: How long the run took.
        location: Where the gold DuckDB file is.
    """

    rows: dict[str, int]
    tests_passed: int
    elapsed_seconds: float
    location: str

    def summary(self) -> str:
        """One line: rows per table and the tests that passed."""
        return (
            f"gold: {self.rows['reviews']:,} reviews"
            f" · {self.rows['roasters']:,} roasters"
            f" · {self.rows['green_reviews']:,} green reviews"
            f" · {self.rows['review_keywords']:,} review keywords"
            f" · {self.tests_passed:,} tests passed"
        )


def gold(settings: Settings) -> GoldRunResult:
    """Build the gold tables from the project's data folder."""
    paths = gold_paths(settings)
    return run_gold(
        enriched_dir=paths.enriched_dir,
        keywords_dir=paths.keywords_dir,
        gold_path=paths.gold_path,
        base_year=settings.enrich.base_year,
    )


@dataclass(frozen=True)
class GoldPaths:
    """What gold reads (the silver tables) and where it writes."""

    enriched_dir: Path
    keywords_dir: Path
    gold_path: Path


def gold_paths(settings: Settings) -> GoldPaths:
    """Gold's paths in the project's data folder."""
    return GoldPaths(
        enriched_dir=layer_dir(settings.data_dir, "enriched"),
        keywords_dir=layer_dir(settings.data_dir, "keywords"),
        gold_path=layer_dir(settings.data_dir, "gold") / "coffee.duckdb",
    )


def run_gold(
    *,
    enriched_dir: Path,
    keywords_dir: Path,
    gold_path: Path,
    base_year: int,
    project_dir: Path = DBT_PROJECT_DIR,
    clock: Callable[[], float] = time.monotonic,
) -> GoldRunResult:
    """Run ``dbt build`` over the enriched and keyword tables, writing gold.

    Args:
        enriched_dir: The enriched layer (``<dir>/{roasted,green}/reviews.parquet``).
        keywords_dir: The keyword layer (``<dir>/review_keywords.parquet``).
        gold_path: The DuckDB file to build the gold tables in.
        base_year: The reference year the enriched price columns are named for.
        project_dir: The dbt project.
        clock: Seconds counter for timing the run (tests pass a fake).

    Returns:
        Rows per gold table, tests passed, how long it took, and where it went.

    Raises:
        EnrichedLayerMissingError: If there's no enriched data yet.
        KeywordsLayerMissingError: If there's no keyword table yet.
        BaseYearMismatchError: If the enriched tables are for another year.
        GoldBuildError: If a model or a dbt test fails.
    """
    started = clock()
    roasted = _enriched_file(enriched_dir, "roasted")
    _enriched_file(enriched_dir, "green")
    _check_base_year(roasted, base_year)
    keyword_file = keywords_dir / "review_keywords.parquet"
    if not keyword_file.exists():
        msg = f"no keyword data at {keyword_file}: run keywords first"
        raise KeywordsLayerMissingError(msg)
    gold_path.parent.mkdir(parents=True, exist_ok=True)
    # dbt builds into a side file, which replaces the gold file only when every
    # model and test passed: a failed run leaves the last good gold in place,
    # never a half-built or mixed one that the dashboard would publish.
    building = gold_path.with_name(gold_path.name + ".building")
    _remove(building)
    variables = {
        "enriched_dir": str(enriched_dir.resolve()),
        "keywords_dir": str(keywords_dir.resolve()),
        "base_year": base_year,
    }
    try:
        with tempfile.TemporaryDirectory(prefix="coffee-review-dbt-") as scratch:
            completed = _dbt_build(project_dir, variables, building, Path(scratch))
            results = _run_results(Path(scratch) / "run_results.json")
        failed = [r for r in results if r["status"] in {"error", "fail"}]
        if completed.returncode != 0 or failed:
            raise GoldBuildError(_failure_message(failed, completed.stdout))
        building.replace(gold_path)
    finally:
        _remove(building)
    passed = sum(
        1
        for r in results
        if r["unique_id"].startswith("test.") and r["status"] == "pass"
    )
    rows = _row_counts(gold_path)
    elapsed = clock() - started
    result = GoldRunResult(
        rows=rows,
        tests_passed=passed,
        elapsed_seconds=elapsed,
        location=str(gold_path),
    )
    logger.info("%s · in %.0fs", result.summary(), elapsed)
    return result


def _remove(database: Path) -> None:
    """Delete a DuckDB file and its write-ahead log, if they exist."""
    database.unlink(missing_ok=True)
    database.with_name(database.name + ".wal").unlink(missing_ok=True)


def _enriched_file(enriched_dir: Path, table: str) -> Path:
    path = enriched_dir / table / "reviews.parquet"
    if not path.exists():
        msg = f"no enriched data at {path}: run enrich first"
        raise EnrichedLayerMissingError(msg)
    return path


def _check_base_year(roasted: Path, base_year: int) -> None:
    years = [
        match.group(1)
        for name in pl.read_parquet_schema(roasted)
        if (match := _YEAR_COLUMN.match(name))
    ]
    if str(base_year) not in years:
        found = ", ".join(years) or "none"
        msg = (
            f"the enriched tables are in {found} dollars, but the reference year"
            f" is {base_year} (COFFEE_REVIEW_ENRICH__BASE_YEAR):"
            " rerun coffee-review enrich"
        )
        raise BaseYearMismatchError(msg)


def _dbt_build(
    project_dir: Path, variables: dict[str, Any], gold_path: Path, scratch: Path
) -> subprocess.CompletedProcess[str]:
    """Run ``dbt build`` in a child process.

    A child process keeps dbt's global state, and the DuckDB connection
    dbt-duckdb holds open, out of this one. dbt's target and log folders go in
    ``scratch``, so a run leaves nothing in the repo.
    """
    dbt = Path(sys.executable).with_name("dbt")
    args = [
        str(dbt),
        "build",
        "--project-dir",
        str(project_dir),
        "--profiles-dir",
        str(project_dir),
        "--target-path",
        str(scratch),
        "--log-path",
        str(scratch),
        "--vars",
        json.dumps(variables),
        "--log-level",
        "error",
    ]
    environment = os.environ | {GOLD_PATH_VARIABLE: str(gold_path.resolve())}
    return subprocess.run(
        args, env=environment, capture_output=True, text=True, check=False
    )


def _run_results(path: Path) -> list[dict[str, Any]]:
    """Each node's result from dbt's run_results.json (empty if dbt never ran)."""
    if not path.exists():
        return []
    results: list[dict[str, Any]] = json.loads(path.read_text(encoding="utf-8"))[
        "results"
    ]
    return results


def _failure_message(failed: list[dict[str, Any]], output: str) -> str:
    lines = [f"{r['unique_id'].split('.')[2]}: {r['message']}" for r in failed]
    if not lines:
        lines = [line.strip() for line in output.splitlines() if line.strip()][-3:]
    detail = "; ".join(lines) or "dbt build failed"
    return f"{detail}; gold is incomplete: fix and rerun coffee-review gold"


def _row_counts(gold_path: Path) -> dict[str, int]:
    with duckdb.connect(str(gold_path), read_only=True) as con:
        counts: dict[str, int] = {}
        for table in GOLD_TABLES:
            [(count,)] = con.sql(f"select count(*) from {table}").fetchall()
            counts[table] = int(count)
        return counts
