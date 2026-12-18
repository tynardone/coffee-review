"""The economic-data responses, kept exactly as received: the bronze tier.

- ``fx/openexchangerates/<YYYY-MM-DD>.json``: one file per day.
- ``cpi/bls/<series>/<YYYYMMDDTHHMMSSZ>_<start>-<end>.json``: one file per
  request, named by when it was made (UTC) and the years it asked for.

These files are the source of truth: the silver tables
(``storage/silver/economic_store.py``) are always rebuilt from them. Files whose
names don't fit are skipped with a warning.
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING

from coffee_review.models.economic import CpiFile
from coffee_review.storage.atomic import write_atomically
from coffee_review.storage.layers import layer_dir

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings

logger = logging.getLogger(__name__)

FX_NAME = re.compile(r"^(\d{4}-\d{2}-\d{2})\.json$")
CPI_NAME = re.compile(r"^(\d{8}T\d{6}Z)_(\d{4})-(\d{4})\.json$")
STAMP = "%Y%m%dT%H%M%SZ"


def open_economic_responses(settings: Settings) -> EconomicResponseStore:
    """The saved responses the pipeline uses."""
    return EconomicResponseStore(layer_dir(settings.data_dir, "raw"))


class EconomicResponseStore:
    """Saved exchange-rate and CPI responses, under ``folder``."""

    def __init__(self, folder: Path) -> None:
        self._fx = folder / "fx" / "openexchangerates"
        self._cpi = folder / "cpi" / "bls"

    # --- Exchange rates

    def save_fx(self, day: date, text: str) -> None:
        """Save one day's response, replacing any saved before for that day.

        Args:
            day: The day the response is for.
            text: The response as received.
        """
        _write_text(self._fx / f"{day:%Y-%m-%d}.json", text)

    def fx_days(self) -> list[date]:
        """Every day with a saved response, oldest first."""
        days: list[date] = []
        for path in _files(self._fx):
            match = FX_NAME.match(path.name)
            day = _parse_day(match.group(1)) if match else None
            if day is None:
                _skip(path)
            else:
                days.append(day)
        return days

    def read_fx(self, day: date) -> str:
        """The saved response for ``day``, as received."""
        return (self._fx / f"{day:%Y-%m-%d}.json").read_text(encoding="utf-8")

    # --- CPI

    def save_cpi(self, series: str, file: CpiFile, text: str) -> None:
        """Save one CPI response.

        Args:
            series: The series it's for.
            file: When it was fetched and the years it asked for.
            text: The response as received.
        """
        _write_text(self._cpi_path(series, file), text)

    def cpi_files(self, series: str) -> list[CpiFile]:
        """Every saved response for ``series``, oldest first."""
        found: list[CpiFile] = []
        for path in _files(self._cpi / series):
            match = CPI_NAME.match(path.name)
            fetched_at = _parse_stamp(match.group(1)) if match else None
            if match is None or fetched_at is None:
                _skip(path)
                continue
            found.append(
                CpiFile(
                    fetched_at=fetched_at,
                    start_year=int(match.group(2)),
                    end_year=int(match.group(3)),
                )
            )
        return sorted(found, key=lambda f: f.fetched_at)

    def read_cpi(self, series: str, file: CpiFile) -> str:
        """Read one saved CPI response.

        Args:
            series: The series it's for.
            file: When it was fetched and the years it asked for.

        Returns:
            The response as received.
        """
        return self._cpi_path(series, file).read_text(encoding="utf-8")

    def _cpi_path(self, series: str, file: CpiFile) -> Path:
        stamp = file.fetched_at.astimezone(UTC).strftime(STAMP)
        return self._cpi / series / f"{stamp}_{file.start_year}-{file.end_year}.json"


def _write_text(path: Path, text: str) -> None:
    write_atomically(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))


def _files(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    return sorted(path for path in folder.iterdir() if path.is_file())


def _parse_day(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _parse_stamp(text: str) -> datetime | None:
    try:
        return datetime.strptime(text, STAMP).replace(tzinfo=UTC)
    except ValueError:
        return None


def _skip(path: Path) -> None:
    logger.warning("skipping %s: not a saved economic response's name", path)
