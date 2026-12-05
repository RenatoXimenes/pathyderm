"""Submodules extracted from citation_validator.py (Strangler Fig).

Each module has a clear responsibility:
    - matching.py: tokenization, similarity, clay scoring, line span
    - (future slices can add rebind.py, enrichment.py, coverage.py)

The `citation_validator.py` knife remains the public entrance with
`validate_and_fix_citations` e `apply_abstention`.
"""
