"""The one resource every asset takes: the project's settings."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import dagster as dg

from coffee_review.config import Settings

if TYPE_CHECKING:
    from pydantic_settings import BaseSettings, PydanticBaseSettingsSource


class _FileFirstSettings(Settings):
    """The project's settings, with ``.env`` ahead of the environment.

    ``dg dev`` and ``dg launch`` copy ``.env`` into the environment once, when
    they start, and environment variables normally win over the file. So an
    edit to ``.env`` (a lower scrape rate after pushback, a new API key) would
    be ignored until a restart. Reading the file first makes the edit apply on
    the next run; a value set only in the environment still applies.
    """

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        """Init values first, then ``.env``, then the environment."""
        return init_settings, dotenv_settings, env_settings, file_secret_settings


class CoffeeReviewSettings(dg.ConfigurableResource):
    """Where the data folder is and how the clients reach their sources.

    ``get()`` loads the settings fresh on every call, with ``.env`` read first
    (see ``_FileFirstSettings``), so an edited ``.env`` applies on the next run
    without restarting ``dg dev``. Tests set ``data_dir`` to a temp folder.
    """

    data_dir: str | None = None

    def get(self) -> Settings:
        """The project's settings, with ``data_dir`` replaced when set."""
        settings: Settings = _FileFirstSettings()
        if self.data_dir is None:
            return settings
        return settings.model_copy(update={"data_dir": Path(self.data_dir)})
