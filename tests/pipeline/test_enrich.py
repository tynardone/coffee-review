"""Tests for coffee_review.pipeline.enrich, over the in-memory clean and enriched
stores and a real economic store in a temp folder."""

from __future__ import annotations

from datetime import date
from typing import TYPE_CHECKING

import polars as pl
import pytest

from coffee_review.models.economic import CPI_SCHEMA, FX_SCHEMA
from coffee_review.models.enriched import EnrichContractError, validate_enriched
from coffee_review.pipeline import enrich as enrich_module
from coffee_review.pipeline.clean import run_clean
from coffee_review.pipeline.enrich import MissingCpiSeriesError, run_enrich
from coffee_review.storage.silver.economic_store import (
    EconomicLayerMissingError,
    EconomicTableStore,
)
from coffee_review.transforms.enrich import IncompleteBaseYearError, convert_prices
from tests.fakes import InMemoryCleanStore, InMemoryEnrichedStore
from tests.pipeline.test_clean import green, parsed_with, roasted

if TYPE_CHECKING:
    from pathlib import Path

SERIES = "CUUR0000SA0"


def clean_store() -> InMemoryCleanStore:
    clean = InMemoryCleanStore()
    run_clean(
        parsed=parsed_with(
            roasted("a", price="$20.00/12 ounces", review_date="June 2014"),
            roasted("b", price="NT $700/200 grams", review_date="June 2014"),
            green("g", price="$9.00/1 pound", review_date="June 2014"),
        ),
        clean=clean,
    )
    return clean


def cpi_rows(series: str, years: dict[int, float]) -> list[tuple[date, str, float]]:
    return [
        (date(year, m, 1), series, value)
        for year, value in years.items()
        for m in range(1, 13)
    ]


def economic_store(
    tmp_path: Path, cpi: list[tuple[date, str, float]] | None = None
) -> EconomicTableStore:
    economic = EconomicTableStore(tmp_path)
    economic.write_table(
        "fx",
        pl.DataFrame([(date(2014, 6, 1), "TWD", 30.0)], schema=FX_SCHEMA, orient="row"),
    )
    rows = cpi or cpi_rows(SERIES, {2014: 200.0, 2019: 220.0, 2025: 250.0})
    economic.write_table("cpi", pl.DataFrame(rows, schema=CPI_SCHEMA, orient="row"))
    return economic


def enrich(
    tmp_path: Path,
    *,
    base_year: int = 2025,
    economic: EconomicTableStore | None = None,
) -> tuple[InMemoryEnrichedStore, str]:
    enriched = InMemoryEnrichedStore()
    result = run_enrich(
        clean=clean_store(),
        economic=economic or economic_store(tmp_path),
        enriched=enriched,
        base_year=base_year,
        cpi_series=SERIES,
    )
    return enriched, result.report.scale_line()


def test_enriches_both_tables(tmp_path: Path) -> None:
    enriched, _ = enrich(tmp_path)

    roasted_table = enriched.read_table("roasted")
    validate_enriched(roasted_table, "roasted", 2025)
    validate_enriched(enriched.read_table("green"), "green", 2025)
    usd = roasted_table.filter(pl.col("slug") == "a").row(0, named=True)
    assert usd["price_conversion"] == "converted"
    assert usd["price_usd_2025"] == pytest.approx(25.0)
    twd = roasted_table.filter(pl.col("slug") == "b").row(0, named=True)
    assert twd["price_usd"] == pytest.approx(700 / 30)


def test_another_base_year_renames_the_columns(tmp_path: Path) -> None:
    enriched, scale = enrich(tmp_path, base_year=2019)

    columns = enriched.read_table("roasted").columns
    assert "price_usd_2019" in columns
    assert "price_usd_2025" not in columns
    assert scale.startswith("Prices in 2019 US dollars")


def test_only_the_configured_cpi_series_is_used(tmp_path: Path) -> None:
    other = cpi_rows("CUUR0000SA0L1E", {2014: 100.0, 2019: 100.0, 2025: 900.0})
    mine = cpi_rows(SERIES, {2014: 200.0, 2019: 220.0, 2025: 250.0})

    enriched, _ = enrich(tmp_path, economic=economic_store(tmp_path, other + mine))

    usd = enriched.read_table("roasted").filter(pl.col("slug") == "a")
    assert usd["price_usd_2025"].to_list() == [pytest.approx(25.0)]


def test_incomplete_base_year_writes_nothing(tmp_path: Path) -> None:
    enriched = InMemoryEnrichedStore()

    with pytest.raises(IncompleteBaseYearError):
        run_enrich(
            clean=clean_store(),
            economic=economic_store(tmp_path),
            enriched=enriched,
            base_year=2026,
            cpi_series=SERIES,
        )

    assert enriched.writes == 0


def test_missing_economic_table_raises(tmp_path: Path) -> None:
    with pytest.raises(EconomicLayerMissingError):
        run_enrich(
            clean=clean_store(),
            economic=EconomicTableStore(tmp_path),
            enriched=InMemoryEnrichedStore(),
            base_year=2025,
            cpi_series=SERIES,
        )


def test_summary_logged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level("INFO", logger="coffee_review")

    enrich(tmp_path)

    assert "enrich finished: 3 of 3 prices converted" in caplog.text


def test_elapsed_from_clock(tmp_path: Path) -> None:
    ticks = iter([10.0, 12.5])

    result = run_enrich(
        clean=clean_store(),
        economic=economic_store(tmp_path),
        enriched=InMemoryEnrichedStore(),
        base_year=2025,
        cpi_series=SERIES,
        clock=lambda: next(ticks),
    )

    assert result.elapsed_seconds == 2.5


def test_a_cpi_series_with_no_rows_says_so(tmp_path: Path) -> None:
    with pytest.raises(MissingCpiSeriesError, match="no rows for CPI series OTHER"):
        run_enrich(
            clean=clean_store(),
            economic=economic_store(tmp_path),
            enriched=InMemoryEnrichedStore(),
            base_year=2025,
            cpi_series="OTHER",
        )


def test_a_contract_break_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        enrich_module,
        "convert_prices",
        lambda *args: convert_prices(*args).drop("price_conversion"),
    )
    enriched = InMemoryEnrichedStore()

    with pytest.raises(EnrichContractError):
        run_enrich(
            clean=clean_store(),
            economic=economic_store(tmp_path),
            enriched=enriched,
            base_year=2025,
            cpi_series=SERIES,
        )
    assert enriched.writes == 0
