"""The one job: every asset, in dependency order, with their checks."""

from __future__ import annotations

import dagster as dg

refresh_everything = dg.define_asset_job(
    "refresh_everything",
    selection=dg.AssetSelection.all(),
    description=(
        "Scrape, parse, clean, fetch FX and CPI, and enrich. Makes real requests"
        " to coffeereview.com, OpenExchangeRates and the BLS."
    ),
)
