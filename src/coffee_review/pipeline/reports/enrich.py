"""The enrich report: which year's dollars prices are in, and what was converted.

Written to ``data/silver/enriched/report.md`` on every run. Its first line names the
scale, so nobody reads a ``price_usd_2025`` without knowing what it means:

    Prices in 2025 US dollars (CPI-U, US city average, annual mean of 2025;
    October 2025 estimated from September and November).

Then: how many prices were converted and why the rest weren't, the converted
prices by currency, the CPI months that were estimated, and the median price
per 100 g by year, as a quick check that the numbers look right.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

import polars as pl

from coffee_review.models.enriched import (
    CONVERSION_DESCRIPTIONS,
    PRICE_CONVERSIONS,
    year_columns,
)
from coffee_review.pipeline.reports.markdown import cell

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import date


def _previous(month: date) -> date:
    if month.month == 1:
        return month.replace(year=month.year - 1, month=12)
    return month.replace(month=month.month - 1)


def _neighbour(month: date, of: date) -> str:
    """A neighbouring month's name, with its year when it isn't ``of``'s."""
    return f"{month:%B}" if month.year == of.year else f"{month:%B %Y}"


def _next(month: date) -> date:
    if month.month == 12:
        return month.replace(year=month.year + 1, month=1)
    return month.replace(month=month.month + 1)


@dataclass(frozen=True)
class EnrichReport:
    """What an enrich run converted.

    Attributes:
        base_year: The reference year.
        filled_months: CPI months estimated from their neighbours.
        conversions: Rows per ``price_conversion`` value, both tables, every
            value listed.
        converted_by_currency: Converted rows per original currency, most first.
        rows_in_filled_months: Reviews dated in a filled month.
        median_per_100g_by_year: Review year → median price per 100 g in
            reference-year dollars, years ascending.
    """

    base_year: int
    filled_months: tuple[date, ...]
    conversions: dict[str, int]
    converted_by_currency: list[tuple[str, int]]
    rows_in_filled_months: int
    median_per_100g_by_year: list[tuple[int, float]]

    def scale_line(self) -> str:
        """The report's first line: the scale every converted price is on."""
        year = self.base_year
        estimated = [
            f"{m:%B %Y} estimated from {_neighbour(_previous(m), m)}"
            f" and {_neighbour(_next(m), m)}"
            for m in self.filled_months
            if m.year == year
        ]
        note = f"; {', '.join(estimated)}" if estimated else ""
        return (
            f"Prices in {year} US dollars (CPI-U, US city average, annual mean of"
            f" {year}{note})."
        )

    def summary(self) -> str:
        """One line for the terminal and the log."""
        converted = self.conversions["converted"]
        priced = sum(self.conversions.values()) - self.conversions["no_price"]
        return (
            f"enrich finished: {converted:,} of {priced:,} prices converted ·"
            f" prices in {self.base_year} US dollars"
        )


def build_enrich_report(
    roasted: pl.DataFrame,
    green: pl.DataFrame,
    *,
    base_year: int,
    filled_months: Sequence[date],
) -> EnrichReport:
    """Count what the run converted, from the two enriched tables.

    Args:
        roasted: The enriched roasted table.
        green: The enriched green table.
        base_year: The reference year the tables are in.
        filled_months: The CPI months estimated from their neighbours.
    """
    _, per_100g = year_columns(base_year)
    columns = ("review_month", "price_currency", "price_conversion", per_100g)
    rows = pl.concat([roasted.select(columns), green.select(columns)])
    counts = dict(
        rows.group_by(pl.col("price_conversion").cast(pl.String)).len().iter_rows()
    )
    converted = rows.filter(pl.col("price_conversion") == "converted")
    by_currency = (
        converted.group_by("price_currency")
        .len()
        .sort(["len", "price_currency"], descending=[True, False])
    )
    medians = (
        converted.drop_nulls(per_100g)
        .group_by(pl.col("review_month").dt.year().alias("year"))
        .agg(pl.col(per_100g).median())
        .sort("year")
    )
    return EnrichReport(
        base_year=base_year,
        filled_months=tuple(sorted(filled_months)),
        conversions={value: counts.get(value, 0) for value in PRICE_CONVERSIONS},
        converted_by_currency=list(by_currency.iter_rows()),
        rows_in_filled_months=rows.filter(
            pl.col("review_month").is_in(list(filled_months))
        ).height,
        median_per_100g_by_year=list(medians.iter_rows()),
    )


def render_enrich_report(report: EnrichReport) -> str:
    """The full report as Markdown."""
    _, per_100g = year_columns(report.base_year)
    sections = [
        ["# Enrich report", "", report.scale_line()],
        [
            "## Prices converted",
            "",
            "| Result | Rows | Meaning |",
            "|---|---|---|",
            *(
                f"| {value} | {report.conversions[value]:,} |"
                f" {cell(CONVERSION_DESCRIPTIONS[value])} |"
                for value in PRICE_CONVERSIONS
            ),
        ],
        [
            "## Converted by currency",
            "",
            "| Currency | Rows |",
            "|---|---|",
            *(f"| {cell(c)} | {n:,} |" for c, n in report.converted_by_currency),
        ],
        [
            "## Estimated CPI months",
            "",
            *(
                [f"- {m:%Y-%m}" for m in report.filled_months]
                or ["None: every month a review needed was published."]
            ),
            "",
            f"Reviews dated in an estimated month: {report.rows_in_filled_months:,}.",
        ],
        [
            "## Price per 100 g by year",
            "",
            f"Median `{per_100g}`, prices by weight only.",
            "",
            "| Year | Median |",
            "|---|---|",
            *(f"| {y} | ${m:,.2f} |" for y, m in report.median_per_100g_by_year),
        ],
    ]
    return "\n\n".join("\n".join(section) for section in sections) + "\n"
