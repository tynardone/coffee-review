"""The enrich stage: clean tables + exchange rates + CPI → prices in one year's dollars.

``run_enrich`` reads both clean tables and the two economic tables, fills
single-month CPI gaps, converts every price (``transforms/enrich.py``),
checks both tables against their contract (``models/enriched.py``), and writes
them with the report. Nothing is written unless every step succeeds.

The reference year is ``Settings.enrich.base_year``
(``COFFEE_REVIEW_ENRICH__BASE_YEAR``); it names the year columns, and the
report's first line says which year's dollars the prices are in.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from coffee_review.models.enriched import validate_enriched
from coffee_review.pipeline.reports.enrich import (
    build_enrich_report,
    render_enrich_report,
)
from coffee_review.storage.silver.clean_store import open_clean_store
from coffee_review.storage.silver.economic_store import open_economic_tables
from coffee_review.storage.silver.enriched_store import open_enriched_store
from coffee_review.transforms.enrich import convert_prices, fill_cpi_gaps

if TYPE_CHECKING:
    from collections.abc import Callable

    from coffee_review.config import Settings
    from coffee_review.models.enriched import EnrichedTable
    from coffee_review.pipeline.reports.enrich import EnrichReport
    from coffee_review.storage.silver.clean_store import CleanStore
    from coffee_review.storage.silver.economic_store import EconomicTableStore
    from coffee_review.storage.silver.enriched_store import EnrichedStore

logger = logging.getLogger(__name__)


class MissingCpiSeriesError(Exception):
    """The CPI table has no rows for the configured series."""


@dataclass(frozen=True)
class EnrichRunResult:
    """What an enrich run produced.

    Attributes:
        report: The enrich report's contents.
        elapsed_seconds: How long the run took.
        report_location: Where the Markdown report was written.
    """

    report: EnrichReport
    elapsed_seconds: float
    report_location: str


def enrich(settings: Settings) -> EnrichRunResult:
    """Enrich the clean tables with the real stores."""
    clean = open_clean_store(settings)
    try:
        enriched = open_enriched_store(settings)
        try:
            return run_enrich(
                clean=clean,
                economic=open_economic_tables(settings),
                enriched=enriched,
                base_year=settings.enrich.base_year,
                cpi_series=settings.economic.cpi_series,
            )
        finally:
            enriched.close()
    finally:
        clean.close()


def run_enrich(
    *,
    clean: CleanStore,
    economic: EconomicTableStore,
    enriched: EnrichedStore,
    base_year: int,
    cpi_series: str,
    clock: Callable[[], float] = time.monotonic,
) -> EnrichRunResult:
    """Convert both clean tables' prices, check them, and write them with a report.

    Args:
        clean: Where to read the clean tables.
        economic: Where to read the FX and CPI tables.
        enriched: Where to write the enriched tables and report.
        base_year: The reference year prices are put in.
        cpi_series: The CPI series to use (``Settings.economic.cpi_series``).
        clock: Seconds counter for timing the run (tests pass a fake).

    Returns:
        The report, how long the run took, and where the report went.

    Raises:
        IncompleteBaseYearError: If the reference year is missing CPI months.
        EnrichContractError: If a table breaks its contract.
        CleanLayerMissingError: If there's no clean data yet.
        EconomicLayerMissingError: If there's no FX or CPI table yet.
        MissingCpiSeriesError: If the CPI table has no rows for ``cpi_series``.
    """
    started = clock()
    fx = economic.read_table("fx")
    series = economic.read_table("cpi").filter(pl.col("series") == cpi_series)
    if series.is_empty():
        msg = (
            f"no rows for CPI series {cpi_series} in {economic.location('cpi')}:"
            " run coffee-review cpi after changing COFFEE_REVIEW_ECONOMIC__CPI_SERIES"
        )
        raise MissingCpiSeriesError(msg)
    cpi = fill_cpi_gaps(series)
    tables: dict[EnrichedTable, pl.DataFrame] = {
        name: validate_enriched(
            convert_prices(frame.lazy(), fx, cpi, base_year).collect(), name, base_year
        )
        for name, frame in _clean_tables(clean).items()
    }
    filled = tuple(cpi.filter(pl.col("estimated"))["month"].to_list())
    report = build_enrich_report(
        tables["roasted"], tables["green"], base_year=base_year, filled_months=filled
    )
    enriched.write(tables["roasted"], tables["green"], render_enrich_report(report))
    elapsed = clock() - started
    logger.info("%s · in %.0fs", report.summary(), elapsed)
    return EnrichRunResult(
        report=report,
        elapsed_seconds=elapsed,
        report_location=enriched.report_location(),
    )


def _clean_tables(clean: CleanStore) -> dict[EnrichedTable, pl.DataFrame]:
    return {"roasted": clean.read_table("roasted"), "green": clean.read_table("green")}
