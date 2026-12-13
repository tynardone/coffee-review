r"""Data for the dashboard's Observable JS cells, safe to embed in the page.

Quarto's own ``ojs_define`` writes ``json.dumps(...)`` straight into a
``<script>`` tag, so a scraped title holding ``</script>`` would end the tag
and turn the rest of the data into live HTML. Here ``<``, ``>`` and ``&`` are
written as JSON escapes (``\u003c``…), which parse back to the same text.
"""

from __future__ import annotations

import json

_UNSAFE = {"<": "\\u003c", ">": "\\u003e", "&": "\\u0026"}


def ojs_define_script(**values: object) -> str:
    """The ``<script type="ojs-define">`` tag Quarto reads, its JSON escaped.

    Each keyword becomes an Observable JS variable of that name.
    """
    contents = {"contents": [{"name": k, "value": v} for k, v in values.items()]}
    text = json.dumps(contents)
    for char, escaped in _UNSAFE.items():
        text = text.replace(char, escaped)
    return f'<script type="ojs-define">{text}</script>'
