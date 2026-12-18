"""The hand-kept lookup tables that ship with the code.

They're small CSVs in ``transforms/lookups/``, versioned with the code and
grown from the clean report's "to review" list, the way the parser's alias table
(``parsers/field_aliases.py``) was.
They're code, not pipeline data, so reading them here doesn't break the rule
that only ``storage/`` knows data formats.

- ``countries.csv``: every country and its spellings, generated from ISO 3166
  by ``scripts/generate_lookup_tables.py``, so a country no review has mentioned
  yet is still known;
- ``places.csv``: hand-kept: other spellings, Hawaiʻi, islands, broad areas,
  US states and Canadian provinces, with each place's standard name, the
  country it's in, and what kind of place it is;
- ``areas.csv``: hand-kept: the countries in each broad area ("Central
  America"), so an area next to its own country is context, not a blend;
- ``currency_codes.csv``: every ISO 4217 code, generated the same way;
- ``currencies.csv``: hand-kept: other ways prices write a currency (``NT``,
  ``£``, ``Kč``), and the code each means;
- ``roaster_currencies.csv``: symbols that mean different currencies in
  different countries (``$``, ``¥``), read using the roaster's country;
  a ``*`` row is the symbol's meaning everywhere else;
- ``units.csv``: every way prices write a unit, its standard name, its kind
  (weight, volume or count), and grams per unit for weights;
- ``roasters.csv``: hand-kept: a roaster spelling and the roaster it is, from
  the clean report's roaster items (see ``transforms/clean/roasters.py``);
- ``distinct_roasters.csv``: hand-kept: pairs of spellings that are different
  roasters, so they're never merged or listed again.
- ``origin_regions.csv``: hand-kept: for the 15 biggest origin countries, each
  spelling of a growing region and the region it means, or nothing for a name
  broader than a region (see ``transforms/clean/growing_regions.py``).

``scripts/generate_lookup_tables.py`` writes the two generated tables.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal, cast

if TYPE_CHECKING:
    from collections.abc import Mapping

    from coffee_review.transforms.clean.growing_regions import GrowingRegions

type PlaceKind = Literal["country", "state", "province", "island", "region", "area"]
type UnitKind = Literal["weight", "volume", "count"]
MULTIPLE = "Multiple"  # the "country" of a broad area or blend

_APOSTROPHES = str.maketrans({"’": "'", "‘": "'", "ʻ": "'", "`": "'", "´": "'"})
_QUOTES = re.compile(r"[\"“”]")


@dataclass(frozen=True)
class Place:
    """What one spelling of a place stands for.

    ``country`` is the place's coffee-origin country (Hawaiʻi is its own);
    ``roaster_country`` is the country for a roaster's address (Hawaiʻi is in
    the United States). They differ only for Hawaiʻi.
    """

    name: str
    country: str
    kind: PlaceKind
    roaster_country: str


def normalise_place(text: str) -> str:
    """A place spelling in a form that ignores case, quotes and punctuation.

    ``“Big Island” of Hawai’i.`` and ``"Big Island" of Hawai'i`` both become
    ``big island of hawai'i``.
    """
    text = _QUOTES.sub("", text.translate(_APOSTROPHES))
    return " ".join(text.split()).strip(" .,;:").lower()


@dataclass(frozen=True)
class Unit:
    """A unit a price can be quoted in."""

    name: str  # the standard name: "ounce", "fluid ounce", "capsule"
    kind: UnitKind
    grams: float | None  # grams per unit, for weights only


def normalise_symbol(text: str) -> str:
    """A currency as written, without case, spaces or full stops: ``NT $`` → ``NT$``."""
    return "".join(text.split()).replace(".", "").upper()


def normalise_unit(text: str) -> str:
    """A unit as written, ignoring case, full stops and asterisks: ``oz.`` → ``oz``."""
    return " ".join(text.replace(".", " ").replace("*", " ").split()).lower()


@cache
def load_currencies() -> Mapping[str, str]:
    """Every currency spelling → its ISO 4217 code, keyed by ``normalise_symbol``.

    Every ISO code means itself; ``currencies.csv`` adds other spellings.
    Symbols whose meaning depends on the country (``$``, ``¥``) aren't here: see
    ``load_roaster_currencies``.
    """
    currencies = {row["code"]: row["code"] for row in _read_csv("currency_codes.csv")}
    for row in _read_csv("currencies.csv"):
        currencies[normalise_symbol(row["alias"])] = row["currency"]
    return MappingProxyType(currencies)


@cache
def load_roaster_currencies() -> Mapping[str, Mapping[str, str]]:
    """Symbol → {roaster country, or ``*`` for anywhere else → ISO code}."""
    by_symbol: dict[str, dict[str, str]] = {}
    for row in _read_csv("roaster_currencies.csv"):
        symbol = normalise_symbol(row["symbol"])
        by_symbol.setdefault(symbol, {})[row["roaster_country"]] = row["currency"]
    return MappingProxyType(
        {symbol: MappingProxyType(rows) for symbol, rows in by_symbol.items()}
    )


@cache
def load_units() -> Mapping[str, Unit]:
    """Every unit spelling, keyed by ``normalise_unit``."""
    return MappingProxyType(
        {
            normalise_unit(row["alias"]): Unit(
                name=row["name"],
                kind=cast("UnitKind", row["kind"]),
                grams=float(row["grams"]) if row["grams"] else None,
            )
            for row in _read_csv("units.csv")
        }
    )


@cache
def load_area_countries() -> Mapping[str, frozenset[str]]:
    """Broad area → the countries in it (``areas.csv``).

    An area next to one of its own countries is only context ("Guatemala,
    Central America"); next to any other it means a blend. A country missing
    from an area's list makes it a blend: the safe way to be wrong.
    """
    members: dict[str, set[str]] = {}
    for row in _read_csv("areas.csv"):
        members.setdefault(row["area"], set()).add(row["country"])
    return MappingProxyType({area: frozenset(c) for area, c in members.items()})


@cache
def load_country_codes() -> Mapping[str, str]:
    """Each standard country name's ISO 3166 alpha-3 code (for maps)."""
    return MappingProxyType(
        {row["name"]: row["iso3"] for row in _read_csv("countries.csv")}
    )


@cache
def load_places() -> Mapping[str, Place]:
    """Every place spelling in both tables, keyed by ``normalise_place``."""
    places: dict[str, Place] = {}
    for row in _read_csv("countries.csv"):
        name = row["name"]
        places[normalise_place(row["alias"])] = Place(name, name, "country", name)
    for row in _read_csv("places.csv"):
        places[normalise_place(row["alias"])] = Place(
            name=row["name"],
            country=row["country"],
            kind=cast("PlaceKind", row["kind"]),
            roaster_country=row["roaster_country"] or row["country"],
        )
    return MappingProxyType(places)


@cache
def load_listed_roasters() -> Mapping[str, str]:
    """``roasters.csv``: each spelling → the roaster it is, as written there."""
    return MappingProxyType(
        {row["spelling"]: row["roaster"] for row in _read_csv("roasters.csv")}
    )


@cache
def load_distinct_roasters() -> tuple[tuple[str, str], ...]:
    """``distinct_roasters.csv``: pairs of spellings that are different roasters."""
    return tuple(
        (row["spelling"], row["other"]) for row in _read_csv("distinct_roasters.csv")
    )


@cache
def load_growing_regions() -> GrowingRegions:
    """``origin_regions.csv``: the growing region each spelling means, by country."""
    # Imported here: growing_regions imports MULTIPLE from this module.
    from coffee_review.transforms.clean.growing_regions import build_growing_regions

    return build_growing_regions(
        (row["country"], row["alias"], row["region"] or None)
        for row in _read_csv("origin_regions.csv")
    )


def _read_csv(name: str) -> list[dict[str, str]]:
    text = (
        files("coffee_review.transforms.lookups")
        .joinpath(name)
        .read_text(encoding="utf-8")
    )
    return list(csv.DictReader(text.splitlines()))


def load_keyword_stopwords() -> frozenset[str]:
    """Keywords that say nothing about a coffee, from ``keyword_stopwords.csv``."""
    return frozenset(
        row["keyword"].strip().lower() for row in _read_csv("keyword_stopwords.csv")
    )


def load_keyword_filler_heads() -> frozenset[str]:
    """Nouns dropped from the end of a keyword phrase ("floral note" → floral).

    From ``keyword_filler_heads.csv``.
    """
    return frozenset(
        row["keyword"].strip().lower() for row in _read_csv("keyword_filler_heads.csv")
    )


def load_allowed_names() -> frozenset[str]:
    """Keywords the name recogniser tags as people that aren't (varieties, places).

    From ``keyword_allowed_names.csv``.
    """
    return frozenset(
        row["keyword"].strip().lower() for row in _read_csv("keyword_allowed_names.csv")
    )
