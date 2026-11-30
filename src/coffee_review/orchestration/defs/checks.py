"""Each table's contract as a blocking Dagster check.

The stages already refuse to write a table that breaks its contract, so these
normally pass. What they add is the result in the UI, a way to rerun the check
on its own, and a stop: a failed check on clean, fx or cpi keeps
``enriched_reviews`` from running in the same job.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import dagster as dg

from coffee_review.models.clean import CleanContractError, validate_clean
from coffee_review.models.economic import EconomicContractError, validate_economic
from coffee_review.models.enriched import EnrichContractError, validate_enriched
from coffee_review.orchestration.defs.economic import cpi, fx_rates
from coffee_review.orchestration.defs.reviews import clean_reviews, enriched_reviews
from coffee_review.orchestration.resources import CoffeeReviewSettings
from coffee_review.storage.clean_store import CleanLayerMissingError, open_clean_store
from coffee_review.storage.economic_store import (
    EconomicLayerMissingError,
    open_economic_store,
)
from coffee_review.storage.enriched_store import (
    EnrichedLayerMissingError,
    open_enriched_store,
)

if TYPE_CHECKING:
    from collections.abc import Callable

# A table that's missing, or breaks its contract, fails the check.
_FAILURES = (
    CleanContractError,
    EconomicContractError,
    EnrichContractError,
    CleanLayerMissingError,
    EconomicLayerMissingError,
    EnrichedLayerMissingError,
)


def _result(validate: Callable[[], object]) -> dg.AssetCheckResult:
    try:
        validate()
    except _FAILURES as exc:
        return dg.AssetCheckResult(passed=False, metadata={"problems": str(exc)})
    return dg.AssetCheckResult(passed=True)


@dg.asset_check(asset=clean_reviews, blocking=True)
def clean_tables_meet_contract(settings: CoffeeReviewSettings) -> dg.AssetCheckResult:
    """The clean roasted, green and log tables meet ``models/clean.py``."""
    store = open_clean_store(settings.get())

    def validate() -> None:
        for table in ("roasted", "green", "log"):
            validate_clean(store.read_table(table), table)

    return _result(validate)


@dg.asset_check(asset=fx_rates, blocking=True)
def fx_table_meets_contract(settings: CoffeeReviewSettings) -> dg.AssetCheckResult:
    """The exchange-rate table meets ``models/economic.py``."""
    store = open_economic_store(settings.get())
    return _result(lambda: validate_economic(store.read_table("fx"), "fx"))


@dg.asset_check(asset=cpi, blocking=True)
def cpi_table_meets_contract(settings: CoffeeReviewSettings) -> dg.AssetCheckResult:
    """The CPI table meets ``models/economic.py``."""
    store = open_economic_store(settings.get())
    return _result(lambda: validate_economic(store.read_table("cpi"), "cpi"))


@dg.asset_check(asset=enriched_reviews, blocking=True)
def enriched_tables_meet_contract(
    settings: CoffeeReviewSettings,
) -> dg.AssetCheckResult:
    """Both enriched tables meet ``models/enriched.py`` for the reference year."""
    config = settings.get()
    store = open_enriched_store(config)

    def validate() -> None:
        for table in ("roasted", "green"):
            validate_enriched(store.read_table(table), table, config.enrich.base_year)

    return _result(validate)
