"""Regression tests for narrative claim anchoring.

These tests are derived from real chat citations where the previous scoring
(only CNPJ/date/email/R$ entities) collapsed to near-zero for narrative
claims that name multi-word proper nouns (e.g. "Hospital Central",
"Neurotrauma Intensive Care Unit", "ACMEHI"), letting unrelated
header lines win by lexical overlap.

The fix extends `_extract_exact_entities` to detect proper noun phrases
(>=9 chars, multi-word capitalized) and parenthetical abbreviations.
This unlocks `max_window=7` for narrative claims with 2+ entities,
allowing the scorer to consider windows that cover the actual subject
of the claim.

Source rows below are extracted from the live corpus (DB rows from
rag_documents) and frozen as inline fixtures.
"""

from pathyderm.generation.citations.matching import (
    _extract_exact_entities,
    _find_best_line_span_for_claim,
)

# ─────────────────────────────────────────────────────────────────
# Entity extraction
# ─────────────────────────────────────────────────────────────────


def test_entity_extractor_captures_proper_noun_phrases():
    """Multi-word capitalized phrases must be detected as entities."""
    ents = _extract_exact_entities(
        "trabalha no **Instituto Acme de Saúde do Distrito "
        "Norte (ACMEHI)**, especificamente na **Unidade "
        "Central do Hospital Central**."
    )
    assert "instituto acme de saúde do distrito norte" in ents
    assert "acmehi" in ents  # parenthetical abbreviation
    assert any("hospital central" in e for e in ents)


def test_entity_extractor_preserves_existing_extracts():
    """Dates, currency and emails must still be extracted (no regression)."""
    ents = _extract_exact_entities(
        "Em 11/09/2018 recebeu R$ 2.818,34 — contato: testuser@example.com"
    )
    assert "11/09/2018" in ents
    assert any("2.818,34" in e for e in ents)
    assert "testuser@example.com" in ents


def test_entity_extractor_skips_short_or_connector_only_phrases():
    """Single-word capitals and pure connectors must NOT become entities."""
    ents = _extract_exact_entities("Maria de Souza Solicitante Brasília")
    # connectors-only or single-word should not pollute
    assert "de" not in ents
    # this is fine as a real entity:
    assert any(len(e) >= 9 for e in ents)


# ─────────────────────────────────────────────────────────────────
# Line-window selection on real corpus fixtures
# ─────────────────────────────────────────────────────────────────


# Synthetic fixture modeled on doc-192::p5::c7 — Neurotrauma ICU
DOC192_P5_C7_NUMBERED = (
    "[ln:128] <!-- Page 5 -->\n"
    "[ln:129] The claimant worked in the Neurotrauma Intensive Care "
    "Unit of Central Hospital, a unit dedicated exclusively "
    "to patients with traumatic clinical conditions.\n"
    "[ln:130]\n"
    "[ln:131] This unit does not serve patients with infectious "
    "diseases.\n"
    "[ln:132]\n"
    "[ln:133] The Neurotrauma ICU is distinct from the General ICU, both at Central "
    "Hospital.\n"
    "[ln:134]\n"
    "[ln:135] There is no habitual contact with patients under "
    "isolation.\n"
)


def test_narrative_uti_neurotrauma_wins_over_unrelated_window():
    """Narrative claim about the Neurotrauma ICU must anchor
    to a window covering the actual mention, not a near-zero score."""
    claim = (
        "The claimant worked in the Neurotrauma Intensive Care "
        "Unit of Central Hospital, a unit dedicated "
        "exclusively to patients with traumatic clinical conditions."
    )
    start, end, score = _find_best_line_span_for_claim("", "", claim, DOC192_P5_C7_NUMBERED)
    # window must overlap line 129 (the actual mention)
    assert start is not None
    assert start <= 129 <= end, (
        f"Expected window to cover ln:129, got ln:{start}-{end} (score={score:.3f})"
    )
    # and produce a meaningful score (not collapsed near zero)
    assert score >= 0.15, f"Score collapsed: {score:.3f}"


# Synthetic fixture modeled on doc-197::p9::c20 — ACMEHI + ICU claim
DOC197_P9_C20_NUMBERED = (
    "[ln:257] <!-- Page 9 -->\n"
    "[ln:258] # Instituto Acme de Saúde do Distrito Norte\n"
    "[ln:259]\n"
    "[ln:260] Superintendência Jurídica\n"
    "[ln:261]\n"
    "[ln:262] </div>\n"
    "[ln:263]\n"
    "[ln:264] em curto espaço de tempo, sem maior análise documental.\n"
    "[ln:265]\n"
    "[ln:266] No caso concreto, a Solicitante exerce suas atividades em "
    "Unidade de Terapia Intensiva (UTI) geral, onde não há permanência "
    "habitual de pacientes em isolamento por doenças infectocontagiosas.\n"
    "[ln:267]\n"
    "[ln:268] O setor de UTI geral atende pacientes diversos.\n"
)


def test_narrative_acmehi_icu_does_not_anchor_to_header_only_line():
    """Claim names ACMEHI + ICU but the chunk has ACMEHI as a
    repeated page header (ln:258) and the real ICU mention at ln:266.
    Scorer must prefer ln:266 (substance) over ln:258 (boilerplate)."""
    claim = (
        "A solicitante trabalhava no Instituto Acme de Saúde do "
        "Distrito Norte - ACMEHI, especificamente na Unidade "
        "de Terapia Intensiva."
    )
    start, end, score = _find_best_line_span_for_claim("", "", claim, DOC197_P9_C20_NUMBERED)
    assert start is not None
    # The fix should select a window covering the actual UTI mention (ln:266),
    # not just the header (ln:258)
    assert start <= 266 <= end, (
        f"Expected window to cover ln:266 (actual mention), got ln:{start}-{end} "
        f"(score={score:.3f}). Likely anchoring to repeated page header."
    )


# ─────────────────────────────────────────────────────────────────
# Anti-regression: Label:Value still works
# ─────────────────────────────────────────────────────────────────


DOC197_TABLE_NUMBERED = (
    "[ln:130]\n"
    "[ln:131] 03/03/2021 165 ACMEHI 999 General\n"
    "[ln:132] 01/11/2022 165 ACMEHI ICU Nursing Service 3\n"
    "[ln:133] 01/10/2023 165 ACMEHI ICU Nursing Unit\n"
)


def test_label_value_admission_date_still_works():
    """Anti-regression: a label:value claim with a date entity must still
    anchor correctly. This was the pattern protected by the April 2026
    fix and must continue to work."""
    start, end, score = _find_best_line_span_for_claim(
        "Admissão",
        "3 de março de 2021",
        "**Admissão:** 3 de março de 2021",
        DOC197_TABLE_NUMBERED,
    )
    # the admission row is ln:131 (the 03/03/2021 entry)
    assert start is not None
    assert 131 in (start, end) or (start <= 131 <= end), (
        f"Expected anchor at ln:131, got ln:{start}-{end} (score={score:.3f})"
    )
    # score should still be meaningful for label:value claims
    # (date format mismatch DD/MM/YYYY vs "DD de mes de YYYY" naturally
    # lowers entity_hits — the test ensures the line is still chosen)
    assert score >= 0.20, f"Label/value scoring collapsed: {score:.3f}"
