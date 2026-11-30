"""The one resource every asset takes: the project's settings."""

from __future__ import annotations

from pathlib import Path

import dagster as dg

from coffee_review.config import Settings


# ConfigurableResource is generic in its stubs but subclassed bare, as Dagster's
# docs do; it has no type parameters at runtime.
class CoffeeReviewSettings(dg.ConfigurableResource):  # type: ignore[type-arg]
    """Where the data folder is and how the clients reach their sources.

    ``get()`` loads the settings fresh on every call, from the environment and
    ``.env`` as the CLI does, so an edited ``.env`` applies on the next run
    without restarting ``dg dev``. Tests set ``data_dir`` to a temp folder.
    """

    data_dir: str | None = None

    def get(self) -> Settings:
        """The project's settings, with ``data_dir`` replaced when set."""
        settings = Settings()
        if self.data_dir is None:
            return settings
        return settings.model_copy(update={"data_dir": Path(self.data_dir)})
