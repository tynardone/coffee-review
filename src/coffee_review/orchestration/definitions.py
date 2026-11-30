"""The Dagster project's entry point: everything in ``defs/``, plus the resource."""

from __future__ import annotations

from pathlib import Path

import dagster as dg

from coffee_review.orchestration.resources import CoffeeReviewSettings


@dg.definitions
def defs() -> dg.Definitions:
    """The assets, checks and job in ``defs/``, bound to the settings resource."""
    return dg.Definitions.merge(
        dg.load_from_defs_folder(path_within_project=Path(__file__).parent),
        dg.Definitions(resources={"settings": CoffeeReviewSettings()}),
    )
