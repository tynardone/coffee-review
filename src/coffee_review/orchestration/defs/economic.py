"""Exchange rates and CPI as Dagster assets: ``coffee-review fx`` and ``cpi``."""

from __future__ import annotations

from typing import TYPE_CHECKING

import dagster as dg

from coffee_review.orchestration.metadata import fail_unless_finished
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.pipeline import economic as stages

if TYPE_CHECKING:
    from coffee_review.pipeline.economic import EconomicRunResult

KINDS = {"python", "polars", "parquet"}


def _metadata(result: EconomicRunResult) -> dict[str, dg.RawMetadataValue]:
    return {
        "summary": result.describe(),
        "requests": result.fetched,
        "already_saved": result.already,
        "failed": result.failed,
        "rows": result.rows,
        "first": str(result.first) if result.first else None,
        "last": str(result.last) if result.last else None,
        "gaps": ", ".join(result.gaps) or "none",
        "table": dg.MetadataValue.path(result.location),
    }


def _materialize(result: EconomicRunResult) -> dg.MaterializeResult[None]:
    metadata = _metadata(result)
    fail_unless_finished(result.outcome, result.reason, metadata)
    return dg.MaterializeResult(metadata=metadata)


@dg.asset(group_name="economic", kinds=KINDS)
def fx_rates(settings: CoffeeReviewSettings) -> dg.MaterializeResult[None]:
    """Exchange rates on the 1st of every month: the same as ``coffee-review fx``.

    Asks OpenExchangeRates only for days not saved yet (needs the API key, and
    spends the monthly quota).
    """
    return _materialize(stages.fx(settings.get()))


@dg.asset(group_name="economic", kinds=KINDS)
def cpi(settings: CoffeeReviewSettings) -> dg.MaterializeResult[None]:
    """US CPI-U by month: the same as ``coffee-review cpi``.

    Asks the BLS only for months not saved yet; no key needed.
    """
    return _materialize(stages.cpi(settings.get()))
