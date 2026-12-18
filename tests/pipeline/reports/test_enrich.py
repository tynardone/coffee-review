"""Tests for coffee_review.pipeline.reports.enrich."""

from __future__ import annotations

from datetime import date

import polars as pl

from coffee_review.pipeline.reports.enrich import (
    build_enrich_report,
    render_enrich_report,
)
from tests.models.test_enriched_contract import enriched


def roasted(*conversions: str) -> pl.DataFrame:
    rows = [
        enriched("roasted", slug=f"s{i}")
        if c == "converted"
        else enriched(
            "roasted",
            slug=f"s{i}",
            price_usd=None,
            price_usd_2025=None,
            price_per_100g_usd_2025=None,
            price_conversion=c,
        )
        for i, c in enumerate(conversions)
    ]
    return pl.concat(rows) if rows else enriched("roasted").clear()


NO_GREEN = enriched("green").clear()


def empty(base_year: int) -> tuple[pl.DataFrame, pl.DataFrame]:
    return enriched("roasted", base_year).clear(), enriched("green", base_year).clear()


def test_scale_line_names_the_year() -> None:
    report = build_enrich_report(*empty(2019), base_year=2019, filled_months=())

    assert report.scale_line() == (
        "Prices in 2019 US dollars (CPI-U, US city average, annual mean of 2019)."
    )


def test_scale_line_names_an_estimated_base_month() -> None:
    report = build_enrich_report(
        roasted(), NO_GREEN, base_year=2025, filled_months=(date(2025, 10, 1),)
    )

    assert report.scale_line() == (
        "Prices in 2025 US dollars (CPI-U, US city average, annual mean of 2025;"
        " October 2025 estimated from September and November)."
    )


def test_filled_month_outside_the_base_year_not_in_the_scale_line() -> None:
    report = build_enrich_report(
        *empty(2019), base_year=2019, filled_months=(date(2025, 10, 1),)
    )

    assert "estimated" not in report.scale_line()


def test_counts_every_reason() -> None:
    report = build_enrich_report(
        roasted("converted", "converted", "no_fx_rate"),
        NO_GREEN,
        base_year=2025,
        filled_months=(),
    )

    assert report.conversions == {
        "no_price": 0,
        "no_review_month": 0,
        "no_fx_rate": 1,
        "no_cpi_month": 0,
        "converted": 2,
    }


def test_summary_line_exact() -> None:
    report = build_enrich_report(
        roasted("converted", "converted", "no_fx_rate", "no_price"),
        NO_GREEN,
        base_year=2025,
        filled_months=(),
    )

    assert report.summary() == (
        "enrich finished: 2 of 3 prices converted · prices in 2025 US dollars"
    )


def test_markdown_starts_with_the_scale() -> None:
    report = build_enrich_report(
        roasted("converted"), NO_GREEN, base_year=2025, filled_months=()
    )

    lines = [line for line in render_enrich_report(report).splitlines() if line]

    assert lines[0] == "# Enrich report"
    assert lines[1] == report.scale_line()


def test_scale_line_names_the_neighbours_year_at_a_year_boundary() -> None:
    report = build_enrich_report(
        *empty(2019), base_year=2019, filled_months=(date(2019, 1, 1),)
    )

    assert report.scale_line().endswith(
        "January 2019 estimated from December 2018 and February)."
    )
