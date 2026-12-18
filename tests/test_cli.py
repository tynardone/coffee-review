"""Tests for the coffee-review command line."""

from __future__ import annotations

import re
from importlib.metadata import version
from typing import TYPE_CHECKING, Any

import polars as pl
import pytest
from typer.testing import CliRunner

from coffee_review import cli
from coffee_review.cli import app
from coffee_review.models.clean import (
    GREEN_SCHEMA,
    LOG_SCHEMA,
    ROASTED_SCHEMA,
    CleanContractError,
)
from coffee_review.models.scrape import ScrapeSummary
from coffee_review.pipeline.clean import CleanRunResult
from coffee_review.pipeline.economic import EconomicRunResult
from coffee_review.pipeline.enrich import EnrichRunResult
from coffee_review.pipeline.gold import GoldBuildError, GoldRunResult
from coffee_review.pipeline.keywords import KeywordsRunResult
from coffee_review.pipeline.parse import ParseRunResult
from coffee_review.pipeline.reports.clean import build_clean_report
from coffee_review.pipeline.reports.enrich import build_enrich_report
from coffee_review.pipeline.reports.keywords import build_keywords_report
from coffee_review.pipeline.reports.parse import build_parse_report
from coffee_review.pipeline.roasters import ApplyResult, InvalidReviewSheetError
from coffee_review.progress_display import RichRunProgress
from coffee_review.storage.bronze.parsed_store import ParsedLayerMissingError
from coffee_review.storage.bronze.raw_store import ManifestSchemaError
from coffee_review.storage.silver.clean_store import (
    CleanLayerMissingError,
    UnreadableReviewSheetError,
)
from coffee_review.transforms.enrich import IncompleteBaseYearError
from coffee_review.transforms.keywords import KEYWORD_SCHEMA
from tests.models.test_enriched_contract import enriched

ENRICHED_ROASTED, ENRICHED_GREEN = enriched("roasted"), enriched("green")

if TYPE_CHECKING:
    from pathlib import Path

    from coffee_review.config import Settings

# Plain output wherever the tests run: on CI, Rich sees GITHUB_ACTIONS (or
# FORCE_COLOR) and adds colour codes that break the text assertions below.
runner = CliRunner(
    env={"NO_COLOR": "1", "TERM": "dumb", "GITHUB_ACTIONS": None, "FORCE_COLOR": None}
)


def test_version_option() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.output.strip() == f"coffee-review {version('coffee-review')}"


def test_help_works_without_env() -> None:
    # clean_env (autouse, tests/conftest.py) guarantees no COFFEE_REVIEW_* vars.
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "coffeereview.com" in result.output


def canned_summary(outcome: str) -> ScrapeSummary:
    return ScrapeSummary.model_validate(
        {
            "outcome": outcome,
            "fetched": {},
            "unchanged": 0,
            "failed": 0,
            "gone_slugs": [],
            "delisted": 0,
            "relisted": 0,
            "remaining": 0,
            "reason": None if outcome == "finished" else "because",
        }
    )


class ScrapeSpy:
    """Stands in for pipeline.scrape: records what the CLI passed, returns a summary."""

    def __init__(self, outcome: str = "finished") -> None:
        self.outcome = outcome
        self.calls: list[dict[str, Any]] = []

    def __call__(self, settings: Settings, **kwargs: Any) -> ScrapeSummary:
        self.calls.append({"settings": settings, **kwargs})
        return canned_summary(self.outcome)


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> ScrapeSpy:
    fake = ScrapeSpy()
    monkeypatch.setattr(cli, "scrape", fake)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)
    return fake


@pytest.mark.parametrize(
    ("outcome", "code"),
    [("finished", 0), ("error", 1), ("stopped", 3)],
)
def test_scrape_exit_codes(spy: ScrapeSpy, outcome: str, code: int) -> None:
    spy.outcome = outcome

    assert runner.invoke(app, ["scrape"]).exit_code == code


def test_scrape_passes_options(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape", "--full", "--limit", "5"])

    assert spy.calls[0]["full"] is True
    assert spy.calls[0]["limit"] == 5


def test_scrape_defaults(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape"])

    site = spy.calls[0]["settings"].coffee_site
    assert spy.calls[0]["full"] is False
    assert spy.calls[0]["limit"] is None
    assert (site.rate_per_sec, site.max_concurrency) == (5.0, 5)


def test_scrape_rejects_zero_limit(spy: ScrapeSpy) -> None:
    result = runner.invoke(app, ["scrape", "--limit", "0"])

    assert result.exit_code == 2  # Click's usage-error code
    assert spy.calls == []


def test_scrape_rate_option_sets_rate_and_concurrency(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape", "--rate", "3"])

    site = spy.calls[0]["settings"].coffee_site
    assert (site.rate_per_sec, site.max_concurrency) == (3.0, 3)


def test_scrape_rate_and_concurrency_together(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape", "--rate", "3", "--concurrency", "5"])

    assert spy.calls[0]["settings"].coffee_site.max_concurrency == 5


def test_scrape_concurrency_requires_rate(spy: ScrapeSpy) -> None:
    result = runner.invoke(app, ["scrape", "--concurrency", "4"])

    assert result.exit_code == 2
    assert "--concurrency needs --rate" in result.output
    assert spy.calls == []


def test_scrape_rejects_unreachable_concurrency(spy: ScrapeSpy) -> None:
    result = runner.invoke(app, ["scrape", "--rate", "5", "--concurrency", "2"])

    assert result.exit_code == 2
    assert "use at least 5" in result.output
    assert spy.calls == []


def test_scrape_rejects_rate_above_ceiling(spy: ScrapeSpy) -> None:
    result = runner.invoke(app, ["scrape", "--rate", "50"])

    assert result.exit_code == 2
    assert "10" in result.output
    assert spy.calls == []


def test_scrape_passes_allow_delisting(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape", "--allow-delisting"])

    assert spy.calls[0]["allow_delisting"] is True


def test_scrape_does_not_allow_delisting_by_default(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape"])

    assert spy.calls[0]["allow_delisting"] is False


def test_scrape_draws_a_progress_bar(spy: ScrapeSpy) -> None:
    runner.invoke(app, ["scrape"])

    progress = spy.calls[0]["progress"]
    assert isinstance(progress, RichRunProgress)
    assert progress.label == "scraping"


def test_scrape_help_keeps_speed_options_together() -> None:
    help_text = runner.invoke(app, ["scrape", "--help"]).output
    order = ["--full", "--limit", "--rate", "--concurrency", "--allow-delisting"]

    positions = [help_text.index(option) for option in order]
    assert positions == sorted(positions)


# --- parse ---------------------------------------------------------------------


class ParseSpy:
    """Stands in for pipeline.parse: records the call, returns a canned result."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def __call__(self, settings: Settings, **kwargs: Any) -> ParseRunResult:
        self.calls.append({"settings": settings, **kwargs})
        if self.error is not None:
            raise self.error
        report = build_parse_report([], [], pages=0, skipped=0)
        return ParseRunResult(
            report=report,
            elapsed_seconds=1.0,
            report_location="data/bronze/parsed/report.md",
        )


@pytest.fixture
def parse_spy(monkeypatch: pytest.MonkeyPatch) -> ParseSpy:
    fake = ParseSpy()
    monkeypatch.setattr(cli, "parse", fake)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)
    return fake


def test_parse_command_exit_code_and_progress(parse_spy: ParseSpy) -> None:
    result = runner.invoke(app, ["parse"])

    assert result.exit_code == 0
    progress = parse_spy.calls[0]["progress"]
    assert isinstance(progress, RichRunProgress)
    assert progress.label == "parsing"


def test_parse_command_prints_report_location(parse_spy: ParseSpy) -> None:
    result = runner.invoke(app, ["parse"])

    assert "report: data/bronze/parsed/report.md" in result.output


def test_parse_command_error_exits_1(parse_spy: ParseSpy) -> None:
    parse_spy.error = ManifestSchemaError("manifest schema version 99")

    result = runner.invoke(app, ["parse"])

    assert result.exit_code == 1
    assert "manifest schema version 99" in result.output


class CleanSpy:
    """Stands in for pipeline.clean: records the call, returns a canned result."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[Settings] = []

    def __call__(self, settings: Settings) -> CleanRunResult:
        self.calls.append(settings)
        if self.error is not None:
            raise self.error
        empty = pl.DataFrame(schema=LOG_SCHEMA)
        report = build_clean_report(
            pl.DataFrame(schema=ROASTED_SCHEMA),
            pl.DataFrame(schema=GREEN_SCHEMA),
            empty,
            empty,
        )
        return CleanRunResult(
            report=report,
            elapsed_seconds=1.0,
            report_location="data/silver/clean/report.md",
        )


@pytest.fixture
def clean_spy(monkeypatch: pytest.MonkeyPatch) -> CleanSpy:
    fake = CleanSpy()
    monkeypatch.setattr(cli, "clean", fake)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)
    return fake


def test_clean_success_prints_report(clean_spy: CleanSpy) -> None:
    result = runner.invoke(app, ["clean"])

    assert result.exit_code == 0
    assert "report: data/silver/clean/report.md" in result.output
    assert len(clean_spy.calls) == 1


def test_clean_missing_parsed_layer(clean_spy: CleanSpy) -> None:
    clean_spy.error = ParsedLayerMissingError(
        "no parsed data at data/bronze/parsed/roasted/reviews.parquet: run parse first"
    )

    result = runner.invoke(app, ["clean"])

    assert result.exit_code == 1
    assert "clean failed:" in result.output
    assert "run parse first" in result.output


def test_clean_contract_failure(clean_spy: CleanSpy) -> None:
    clean_spy.error = CleanContractError(
        "clean roasted table broke its contract:\n  rating: less_than_or_equal_to(100)"
    )

    result = runner.invoke(app, ["clean"])

    assert result.exit_code == 1
    assert "rating: less_than_or_equal_to(100)" in result.output


@pytest.mark.parametrize("command", ["parse", "clean"])
def test_error_shown_once(
    command: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fails(*args: object, **kwargs: object) -> None:
        raise ManifestSchemaError("manifest schema version 99")

    monkeypatch.setattr(cli, command, fails)
    monkeypatch.setattr(cli, "run_log_path", lambda *args: tmp_path / "run.log")

    result = runner.invoke(app, [command])

    assert result.output.count("manifest schema version 99") == 1
    assert "manifest schema version 99" in (tmp_path / "run.log").read_text()


# --- enrich


@pytest.mark.parametrize(
    ("error", "code", "text"),
    [
        (None, 0, "report: data/silver/enriched/report.md"),
        (
            IncompleteBaseYearError("CPI for 2026 is missing 2026-11, 2026-12"),
            1,
            "enrich failed: CPI for 2026 is missing 2026-11, 2026-12",
        ),
    ],
    ids=["finished", "incomplete-base-year"],
)
def test_enrich_reports_and_fails_cleanly(
    error: Exception | None, code: int, text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_enrich(settings: Settings) -> EnrichRunResult:
        if error is not None:
            raise error
        report = build_enrich_report(
            ENRICHED_ROASTED.clear(),
            ENRICHED_GREEN.clear(),
            base_year=2025,
            filled_months=(),
        )
        return EnrichRunResult(
            report=report,
            elapsed_seconds=0.1,
            report_location="data/silver/enriched/report.md",
        )

    monkeypatch.setattr(cli, "enrich", fake_enrich)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)

    result = runner.invoke(app, ["enrich"])

    assert result.exit_code == code
    assert text in result.output


# --- keywords


@pytest.mark.parametrize(
    ("error", "code", "text"),
    [
        (None, 0, "report: data/silver/keywords/report.md"),
        (
            CleanLayerMissingError(
                "no clean data at data/silver/clean: run clean first"
            ),
            1,
            "keywords failed: no clean data at data/silver/clean: run clean first",
        ),
    ],
    ids=["finished", "no-clean-data"],
)
def test_keywords_reports_and_fails_cleanly(
    error: Exception | None, code: int, text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_keywords(settings: Settings, *, progress: object) -> KeywordsRunResult:
        if error is not None:
            raise error
        found = pl.DataFrame(schema=KEYWORD_SCHEMA)
        return KeywordsRunResult(
            report=build_keywords_report(found, reviews=0, min_reviews=20),
            elapsed_seconds=0.1,
            report_location="data/silver/keywords/report.md",
        )

    monkeypatch.setattr(cli, "keywords", fake_keywords)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)

    result = runner.invoke(app, ["keywords"])

    assert result.exit_code == code
    assert text in result.output


# --- gold


@pytest.mark.parametrize(
    ("error", "code", "text"),
    [
        (None, 0, "gold: data/gold/coffee.duckdb"),
        (
            GoldBuildError("unique_reviews_slug failed; gold is incomplete"),
            1,
            "gold failed: unique_reviews_slug failed",
        ),
    ],
    ids=["finished", "dbt-test-failed"],
)
def test_gold_reports_and_fails_cleanly(
    error: Exception | None, code: int, text: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_gold(settings: Settings) -> GoldRunResult:
        if error is not None:
            raise error
        return GoldRunResult(
            rows={"reviews": 6, "roasters": 3, "green_reviews": 1},
            tests_passed=22,
            elapsed_seconds=0.1,
            location="data/gold/coffee.duckdb",
        )

    monkeypatch.setattr(cli, "gold", fake_gold)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)

    result = runner.invoke(app, ["gold"])

    assert result.exit_code == code
    assert text in result.output


# --- fx and cpi


def economic_result(kind: str, outcome: str) -> EconomicRunResult:
    return EconomicRunResult(
        kind=kind,  # type: ignore[arg-type]
        outcome=outcome,  # type: ignore[arg-type]
        reason="openexchangerates: HTTP 429" if outcome == "stopped" else None,
        fetched=1,
        already=0,
        failed=0,
        gaps=(),
        rows=1,
        first=None,
        last=None,
        location="data/silver/economic/fx.parquet",
    )


@pytest.mark.parametrize("kind", ["fx", "cpi"])
@pytest.mark.parametrize(("outcome", "code"), [("finished", 0), ("stopped", 3)])
def test_economic_command_exit_codes(
    monkeypatch: pytest.MonkeyPatch, kind: str, outcome: str, code: int
) -> None:
    calls: list[Settings] = []

    def fake(settings: Settings) -> EconomicRunResult:
        calls.append(settings)
        return economic_result(kind, outcome)

    monkeypatch.setattr(cli, kind, fake)
    monkeypatch.setattr(cli, "configure_logging", lambda *args, **kwargs: None)

    result = runner.invoke(app, [kind])

    assert result.exit_code == code
    assert len(calls) == 1


def test_fx_command_without_key_exits_1_with_the_message() -> None:
    result = runner.invoke(app, ["fx"])

    assert result.exit_code == 1
    assert "fx failed:" in result.output
    assert "COFFEE_REVIEW_OPENEXCHANGERATES__API_KEY" in result.output


@pytest.mark.parametrize(
    "command",
    ["scrape", "parse", "clean", "enrich", "keywords", "gold", "fx", "cpi", "roasters"],
)
def test_every_command_in_help(command: str) -> None:
    output = runner.invoke(app, ["--help"]).output

    # A command row, not the word in the app's description.
    assert re.search(rf"^\W*{command}\s", output, re.MULTILINE)


@pytest.mark.parametrize("command", ["fx", "cpi"])
def test_bad_start_setting_is_one_clear_line(
    command: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("COFFEE_REVIEW_ECONOMIC__FX_START", "2010-01-15")

    result = runner.invoke(app, [command])

    assert result.exit_code == 1
    assert f"{command} failed: fx_start must be the 1st of a month" in result.output
    assert "Traceback" not in result.output


class ApplySpy:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def __call__(self, settings: Settings) -> ApplyResult:
        if self.error is not None:
            raise self.error
        return ApplyResult((("Hula Daddy", "Hula Daddy Kona Coffee"),), (), 2)


def test_roasters_apply_prints_what_it_added(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cli, "apply_roaster_review", ApplySpy())

    result = runner.invoke(app, ["roasters", "apply"])

    assert result.exit_code == 0
    assert "added 1 row to roasters.csv" in result.output
    assert "coffee-review clean" in result.output


def test_roasters_apply_error_exits_1(monkeypatch: pytest.MonkeyPatch) -> None:
    error = InvalidReviewSheetError("row 2 (Lamill): decision 'x'")
    monkeypatch.setattr(cli, "apply_roaster_review", ApplySpy(error))

    result = runner.invoke(app, ["roasters", "apply"])

    assert result.exit_code == 1
    assert "decision 'x'" in result.output


def test_roasters_apply_unreadable_sheet_exits_1(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    error = UnreadableReviewSheetError(
        "data/silver/clean/roaster_review.csv isn't UTF-8"
    )
    monkeypatch.setattr(cli, "apply_roaster_review", ApplySpy(error))

    result = runner.invoke(app, ["roasters", "apply"])

    assert result.exit_code == 1
    assert "isn't UTF-8" in result.output
