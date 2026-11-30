"""Turning a stage's result into what Dagster shows: metadata, or a failed run."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import dagster as dg

if TYPE_CHECKING:
    from collections.abc import Mapping


def fail_unless_finished(
    outcome: str, reason: str | None, metadata: Mapping[str, dg.RawMetadataValue]
) -> None:
    """Fail the run, with the reason and the run's numbers, unless it finished.

    A stage that stopped (the source pushed back or refused) or hit an error
    keeps what it saved; the run shows red, and nothing downstream runs.
    Nothing is retried.

    Raises:
        dagster.Failure: If ``outcome`` isn't ``finished``.
    """
    if outcome != "finished":
        raise dg.Failure(description=f"{outcome}: {reason}", metadata=dict(metadata))


def report_markdown(location: str) -> dg.MetadataValue:
    """A stage's Markdown report, shown as rendered Markdown in the UI."""
    return dg.MetadataValue.md(Path(location).read_text(encoding="utf-8"))
