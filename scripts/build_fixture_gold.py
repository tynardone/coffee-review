"""Build gold from the synthetic fixture data, for rendering the dashboard in CI.

Writes the fixture enriched tables into FOLDER, runs the gold stage there, and
prints the gold file's path. Run it as a module from the repo root (it
imports the fixture from tests/):

    COFFEE_REVIEW_GOLD_PATH=$(uv run python -m scripts.build_fixture_gold FOLDER) \\
        uv run quarto render dashboard
"""

from __future__ import annotations

import sys
from pathlib import Path

from coffee_review.pipeline.gold import run_gold
from tests.gold_fixture import write_fixture_enriched, write_fixture_keywords


def main(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    write_fixture_enriched(folder)
    write_fixture_keywords(folder)
    gold_path = folder / "gold" / "coffee.duckdb"
    run_gold(
        enriched_dir=folder / "enriched",
        keywords_dir=folder / "keywords",
        gold_path=gold_path,
        base_year=2025,
    )
    print(gold_path.resolve())


if __name__ == "__main__":
    main(Path(sys.argv[1]))
