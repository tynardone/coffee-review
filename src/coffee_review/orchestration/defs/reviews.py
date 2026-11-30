"""The review stages as Dagster assets: scrape → parse → clean → enrich.

Each asset is the same as one ``coffee-review`` command. It calls that
stage's function and records what came back; the stages read and write their
own files, so the dependencies here only order the runs.
"""

# No `from __future__ import annotations` here: Dagster can't read a
# dg.Config's field types (ScrapeConfig) from postponed string annotations.
# Python 3.14 evaluates annotations lazily on its own.

from datetime import UTC, datetime

import dagster as dg

from coffee_review.models.enriched import PRICE_CONVERSIONS
from coffee_review.orchestration.defs.economic import cpi, fx_rates
from coffee_review.orchestration.metadata import fail_unless_finished, report_markdown
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.pipeline import clean as clean_stage
from coffee_review.pipeline import enrich as enrich_stage
from coffee_review.pipeline import parse as parse_stage
from coffee_review.pipeline import scrape as scrape_stage

KINDS = {"python", "polars", "parquet"}
NO_NEW_VALUES = "no_new_values_to_review"


class ScrapeConfig(dg.Config):
    """Options for one scrape, as ``--full`` and ``--limit`` on the CLI."""

    full: bool = False
    limit: int | None = None


@dg.asset(group_name="reviews", kinds=KINDS | {"sqlite"})
def raw_reviews(
    context: dg.AssetExecutionContext,
    config: ScrapeConfig,
    settings: CoffeeReviewSettings,
) -> dg.MaterializeResult:
    """Review pages from coffeereview.com: the same as ``coffee-review scrape``.

    Fetches only new and changed pages (all of them with ``full``), and stops
    at the first sign of pushback. Makes real requests to the site.
    """
    summary = scrape_stage.scrape(
        settings.get(), full=config.full, limit=config.limit, now=datetime.now(UTC)
    )
    metadata: dict[str, dg.RawMetadataValue] = {
        "summary": summary.describe(),
        "fetched": sum(summary.fetched.values()),
        "unchanged": summary.unchanged,
        "failed": summary.failed,
        "gone": len(summary.gone_slugs),
        "delisted": summary.delisted,
        "remaining": summary.remaining,
    }
    fail_unless_finished(summary.outcome, summary.reason, metadata)
    context.log.info(summary.describe())
    return dg.MaterializeResult(metadata=metadata)


@dg.asset(group_name="reviews", kinds=KINDS, deps=[raw_reviews])
def parsed_reviews(settings: CoffeeReviewSettings) -> dg.MaterializeResult:
    """Every saved page parsed into text fields: the same as ``coffee-review parse``."""
    result = parse_stage.parse(settings.get())
    report = result.report
    return dg.MaterializeResult(
        metadata={
            "summary": report.summary_line(result.elapsed_seconds),
            "roasted": report.by_dataset.get("roasted", 0),
            "green": report.by_dataset.get("green", 0),
            "issues": sum(report.issues_by_kind.values()),
            "report": report_markdown(result.report_location),
        }
    )


@dg.asset(
    group_name="reviews",
    kinds=KINDS,
    deps=[parsed_reviews],
    check_specs=[dg.AssetCheckSpec(NO_NEW_VALUES, asset="clean_reviews")],
)
def clean_reviews(settings: CoffeeReviewSettings) -> dg.MaterializeResult:
    """Typed tables and the cleaning log: the same as ``coffee-review clean``.

    Also reports a warning check when the run listed values to review that the
    last run didn't (whether a value is new is only known during a clean run).
    """
    result = clean_stage.clean(settings.get())
    report = result.report
    new = sum(report.new_to_review.values())
    return dg.MaterializeResult(
        metadata={
            "summary": report.summary_line(result.elapsed_seconds),
            "roasted": report.rows_by_dataset.get("roasted", 0),
            "green": report.rows_by_dataset.get("green", 0),
            "log_rows": report.log_rows,
            "to_review": len(report.to_review),
            "new_to_review": new,
            "report": report_markdown(result.report_location),
        },
        check_results=[
            dg.AssetCheckResult(
                check_name=NO_NEW_VALUES,
                passed=new == 0,
                severity=dg.AssetCheckSeverity.WARN,
                metadata={"new": new},
            )
        ],
    )


@dg.asset(group_name="reviews", kinds=KINDS, deps=[clean_reviews, fx_rates, cpi])
def enriched_reviews(settings: CoffeeReviewSettings) -> dg.MaterializeResult:
    """Prices in reference-year US dollars: the same as ``coffee-review enrich``."""
    result = enrich_stage.enrich(settings.get())
    report = result.report
    return dg.MaterializeResult(
        metadata={
            "summary": report.summary(),
            "scale": report.scale_line(),
            **{value: report.conversions[value] for value in PRICE_CONVERSIONS},
            "report": report_markdown(result.report_location),
        }
    )
