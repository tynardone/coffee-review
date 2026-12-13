"""Tests for handing data to the page's Observable JS cells."""

from __future__ import annotations

import json
import re

from coffee_review.dashboard.ojs import ojs_define_script


def test_scraped_text_cannot_close_the_script_tag() -> None:
    title = "Evil </script><b>bold</b> & co"

    script = ojs_define_script(coffees=[{"title": title}], price_year=2025)

    assert script.startswith('<script type="ojs-define">')
    assert script.count("</script>") == 1
    assert script.endswith("</script>")
    assert not re.search(
        r"[<>&]",
        script.removeprefix('<script type="ojs-define">').removesuffix("</script>"),
    )


def test_data_round_trips() -> None:
    script = ojs_define_script(coffees=[{"title": "A <i>", "rating": None}], n=3)
    body = script.removeprefix('<script type="ojs-define">').removesuffix("</script>")

    assert json.loads(body) == {
        "contents": [
            {"name": "coffees", "value": [{"title": "A <i>", "rating": None}]},
            {"name": "n", "value": 3},
        ]
    }
