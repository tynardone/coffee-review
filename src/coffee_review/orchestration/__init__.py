"""The pipeline as Dagster assets: a thin layer over the existing stages.

Each asset calls the stage function the CLI calls (``scrape``, ``parse``,
``clean``, ``fx``, ``cpi``, ``enrich``) and records what it returned. The
stages keep reading and writing their own files. Run ``dg dev`` for the UI.
See ADR 0011.
"""
