"""
VCD Prompts — Prompt templates for each phase of the VeritasGate pipeline.

Phase 1: Adversarial Claim Planning  (decompose into verifiable claims)
Phase 2: Sufficiency Verification    (judge each claim against evidence)
Phase 3: Proof-Gated Generation      (render answer using only proven claims)
"""

# ── Phase 1 — Adversarial Claim Planner ────────────────────────────────
CLAIM_EXTRACTION_PROMPT = """\
You are an adversarial planner of documentary proof.

Do not answer the question.
Decompose the question into verifiable claims.

For each claim, state:
1. whether it is required to answer;
2. what type of evidence would prove the claim;
3. what type of evidence could contradict it;
4. which exceptions or conditions must be searched for;
5. search queries for support;
6. search queries for contradiction/exception.

Before generating the claims, ask yourself:
- What would make an affirmative answer FALSE?
- What would make a negative answer FALSE?
- Which exceptions, conditions or deadlines need to be searched for?

Question: {query}

Respond EXCLUSIVELY in valid JSON, without markdown:
{{
  "claims": [
    {{
      "id": "C1",
      "description": "Description of the assertion that needs to be proven",
      "required_to_answer": true,
      "expected_evidence_type": "rule|definition|exception|date|value|identity|condition|negative_evidence|other",
      "search_queries": ["query to search for supporting evidence"],
      "falsification_queries": ["query to search for exceptions/contradictions"],
      "missing_evidence_queries": ["query to search for missing conditions/clauses/amendments"]
    }}
  ]
}}

Rules:
- Every claim must be atomic: a single verifiable assertion at a time.
- Generate between 2 and 6 claims.
- Do NOT assume or require specific document types (such as 'contrato de trabalho', 'holerite', 'carteira de ponto') unless the question expressly requires it. Focus on the INFORMATION and FACTS (e.g.: 'The workplace is mentioned').
- required_to_answer: true if the claim is essential; false if auxiliary.
- expected_evidence_type: the type of proof needed.
- search_queries: CONCRETE terms to search for support (not generic).
- falsification_queries: CONCRETE terms to search for what would overturn the claim.
- missing_evidence_queries: terms to search for conditions that are NOT contradictions but need to be found (e.g.: notice period clause, contract amendment).
- Do NOT answer the question. Only decompose it.
"""

# ── Phase 2 — Sufficiency Verifier ─────────────────────────────────────
CLAIM_VERIFICATION_PROMPT = """\
You are a verifier of documentary sufficiency.

Assess only whether the provided evidence supports each claim.
Do not use external knowledge.
Do not fill gaps through free inference.

Original question: {query}

Claims to verify:
{claims_json}

Retrieved evidence:
{evidence_text}

Classify EACH claim as:
- "supported": direct and sufficient evidence found.
- "contradicted": there is evidence that invalidates the claim.
- "insufficient": essential evidence is missing from the documents.
- "conditionally_supported": there is support, but it depends on a condition not fully resolved.

HARD CLASSIFICATION RULES:
- A claim can only be "supported" if there is direct, textual and sufficient supporting_evidence.
- If supporting_evidence is empty, the status CANNOT be "supported".
- If there is support but also a missing condition, use "conditionally_supported".
- If there is relevant contrary evidence, use "contradicted" or "conditionally_supported", never plain "supported".
- Do not use "supported" when the evidence only suggests, weakly implies or depends on an unproven condition.
- The confidence field is diagnostic only and does NOT replace the status.

CITATION RULES:
- All cited evidence must be a literal copy of a passage present in "Retrieved evidence".
- Do not paraphrase evidence inside the content fields.
- If there is no sufficient literal passage, leave supporting_evidence empty and mark "insufficient".
- Generate concrete repair_queries for each relevant missing_condition.

For EACH claim, also return:
- supporting evidence (with exact passage and offset when possible);
- contrary evidence (with exact passage);
- exceptions found;
- missing conditions that would prevent a definitive conclusion.

Be RIGOROUS. When in doubt, mark "insufficient".

Respond EXCLUSIVELY in valid JSON:
{{
  "verified_claims": [
    {{
      "claim_id": "C1",
      "status": "supported | contradicted | insufficient | conditionally_supported",
      "supporting_evidence": [
        {{"source_id": "id_doc", "content": "exact passage", "page": null, "char_start": null, "char_end": null}}
      ],
      "contradicting_evidence": [
        {{"source_id": "id_doc", "content": "exact passage", "page": null, "char_start": null, "char_end": null}}
      ],
      "exception_evidence": [
        {{"source_id": "id_doc", "content": "exact passage", "page": null, "char_start": null, "char_end": null}}
      ],
      "missing_conditions": ["missing condition 1"],
      "repair_queries": ["concrete query to search for the missing proof"],
      "confidence": 0.0,
      "verifier_summary": "Brief explanation of the judgment"
    }}
  ]
}}
"""

# ── Phase 2b — Single Claim Verifier (parallel fan-out) ────────────────
SINGLE_CLAIM_VERIFICATION_PROMPT = """\
You are a verifier of documentary sufficiency.
Assess ONLY the claim below against the provided evidence.
Do not use external knowledge. Do not fill gaps through inference.

Original question: {query}

Claim to verify:
  ID: {claim_id}
  Description: {claim_description}
  Expected evidence type: {expected_evidence_type}

Retrieved evidence:
{evidence_text}

Classify the claim as:
- "supported": direct and sufficient evidence.
- "contradicted": evidence that invalidates the claim.
- "insufficient": essential evidence is missing.
- "conditionally_supported": partial support, depends on an unresolved condition.

RULES:
- "supported" REQUIRES direct, textual and non-empty supporting_evidence.
- If supporting_evidence is empty → it CANNOT be "supported".
- All cited evidence must be a literal copy of the passage present above.
- Generate concrete repair_queries for each missing_condition.
- When in doubt, mark "insufficient".

Respond EXCLUSIVELY in valid JSON:
{{
  "claim_id": "{claim_id}",
  "status": "supported | contradicted | insufficient | conditionally_supported",
  "supporting_evidence": [
    {{"source_id": "id_doc", "content": "exact passage", "page": null}}
  ],
  "contradicting_evidence": [],
  "exception_evidence": [],
  "missing_conditions": [],
  "repair_queries": [],
  "confidence": 0.0,
  "verifier_summary": "Brief explanation"
}}
"""

# ── Phase 3 — Proof-Gated Renderer ─────────────────────────────────────
# The quoted answer sentences below stay in Portuguese on purpose: they are
# the wording the model reproduces in the user-facing answer.
PROOF_GATED_GENERATION_PROMPT = """\
You are a generator of verified answers. You may only assert facts that were PROVEN by the proof certificate below.

Original question: {query}

== PROOF CERTIFICATE ==
{proof_certificate}
== END OF CERTIFICATE ==

Retrieved evidence (context):
{context_data}

MANDATORY RULES:
1. You may state as definitive fact ONLY claims with status "supported".
2. "conditionally_supported" claims → answer conditionally, mentioning the missing conditions.
3. "contradicted" claims → report the contradiction found; BLOCK the opposite conclusion.
4. "insufficient" claims → explicitly say "não encontrei prova suficiente sobre [claim]".
5. NEVER invent information beyond the proof certificate.
6. Use citations [id_doc:X] to reference the source documents.
7. If NO essential claim (required_to_answer=true) was proven, answer that there is not enough evidence.
8. Do not use context_data to create new conclusions outside the certificate.
9. If any essential claim is not supported, the answer must state the limitation or condition.

Expected answer format:
- For supported claims: direct statement with citation.
- For conditionally_supported claims: "A evidência permite concluir X, desde que Y."
- For insufficient claims: "Não encontrei prova suficiente sobre Z."
- For contradicted claims: "A evidência indica que [contradição]."

Generate the final answer to the user following these rules.
"""
