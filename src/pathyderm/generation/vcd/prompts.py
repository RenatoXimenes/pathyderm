"""
VCD Prompts — Prompt templates for each phase of the VeritasGate pipeline.

Phase 1: Adversarial Claim Planning  (decompose into verifiable claims)
Phase 2: Sufficiency Verification    (judge each claim against evidence)
Phase 3: Proof-Gated Generation      (render answer using only proven claims)
"""

# “Pase 1 — Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner” – “Adversarial Claim Planner – “Adversarial Claim Planner” – “Adversarial Claim Planner – “Adversarial Claim Planner – “Adversarial Claim Planner” – “Adversarial Claim Planner – “Adversarial Claim Planner” – “A
CLAIM_EXTRACTION_PROMPT = """\
Você é um planejador adversarial de prova documental.

Não responda à pergunta.
Decomponha a pergunta em claims verificáveis.

Para cada claim, informe:
1. se ela é obrigatória para responder;
2. que tipo de evidência provaria a claim;
3. que tipo de evidência poderia contradizê-la;
4. quais exceções ou condições devem ser buscadas;
5. queries de busca para suporte;
6. queries de busca para contradição/exceção.

Antes de gerar as claims, pergunte-se:
- O que tornaria uma resposta afirmativa FALSA?
- O que tornaria uma resposta negativa FALSA?
- Quais exceções, condições ou prazos precisam ser buscados?

Pergunta: {query}

Responda EXCLUSIVAMENTE em JSON válido, sem markdown:
{{
  "claims": [
    {{
      "id": "C1",
      "description": "Descrição da alegação que precisa ser provada",
      "required_to_answer": true,
      "expected_evidence_type": "rule|definition|exception|date|value|identity|condition|negative_evidence|other",
      "search_queries": ["query para buscar evidência a favor"],
      "falsification_queries": ["query para buscar exceções/contradições"],
      "missing_evidence_queries": ["query para buscar condições/cláusulas/aditivos ausentes"]
    }}
  ]
}}

Regras:
- Toda claim deve ser atômica: uma única alegação verificável por vez.
- Gere entre 2 e 6 claims.
- NÃO assuma nem exija tipos de documentos específicos (como 'contrato de trabalho', 'holerite', 'carteira de ponto') a menos que a pergunta exija expressamente. Concentre-se nas INFORMAÇÕES e FATOS (ex: 'O local de trabalho é mencionado').
- required_to_answer: true se a claim é essencial; false se auxiliar.
- expected_evidence_type: o tipo de prova necessária.
- search_queries: termos CONCRETOS para buscar suporte (não genéricos).
- falsification_queries: termos CONCRETOS para buscar o que derruba a claim.
- missing_evidence_queries: termos para buscar condições que NÃO são contradições, mas precisam ser encontradas (ex: cláusula de aviso prévio, aditivo contratual).
- NÃO responda a pergunta. Apenas decomponha.
"""

# ── Phase 2 — Sufficiency Verifier ─────────────────────────────────────
CLAIM_VERIFICATION_PROMPT = """\
Você é um verificador de suficiência documental.

Avalie apenas se as evidências fornecidas sustentam cada claim.
Não use conhecimento externo.
Não complete lacunas por inferência livre.

Pergunta original: {query}

Claims a verificar:
{claims_json}

Evidências recuperadas:
{evidence_text}

Classifique CADA claim como:
- "supported": evidência direta e suficiente encontrada.
- "contradicted": há evidência que invalida a claim.
- "insufficient": falta evidência essencial nos documentos.
- "conditionally_supported": há suporte, mas depende de condição não totalmente resolvida.

REGRAS DURAS DE CLASSIFICAÇÃO:
- Uma claim só pode ser "supported" se houver supporting_evidence direta, textual e suficiente.
- Se supporting_evidence estiver vazia, o status NÃO pode ser "supported".
- Se houver suporte, mas também condição ausente, use "conditionally_supported".
- Se houver evidência contrária relevante, use "contradicted" ou "conditionally_supported", nunca "supported" simples.
- Não use "supported" quando a evidência apenas sugere, implica fracamente ou depende de condição não provada.
- O campo confidence é apenas diagnóstico e NÃO substitui o status.

REGRAS DE CITAÇÃO:
- Toda evidência citada deve ser uma cópia literal de um trecho presente em "Evidências recuperadas".
- Não parafraseie evidência dentro dos campos content.
- Se não houver trecho literal suficiente, deixe supporting_evidence vazia e marque "insufficient".
- Gere repair_queries concretas para cada missing_condition relevante.

Para CADA claim, retorne também:
- evidências de suporte (com trecho exato e offset quando possível);
- evidências contrárias (com trecho exato);
- exceções encontradas;
- condições ausentes que impediriam uma conclusão definitiva.

Seja RIGOROSO. Na dúvida, marque "insufficient".

Responda EXCLUSIVAMENTE em JSON válido:
{{
  "verified_claims": [
    {{
      "claim_id": "C1",
      "status": "supported | contradicted | insufficient | conditionally_supported",
      "supporting_evidence": [
        {{"source_id": "id_doc", "content": "trecho exato", "page": null, "char_start": null, "char_end": null}}
      ],
      "contradicting_evidence": [
        {{"source_id": "id_doc", "content": "trecho exato", "page": null, "char_start": null, "char_end": null}}
      ],
      "exception_evidence": [
        {{"source_id": "id_doc", "content": "trecho exato", "page": null, "char_start": null, "char_end": null}}
      ],
      "missing_conditions": ["condição ausente 1"],
      "repair_queries": ["query concreta para buscar prova faltante"],
      "confidence": 0.0,
      "verifier_summary": "Breve explicação do julgamento"
    }}
  ]
}}
"""

# “Phase 2b — Single Claim Verifier” – “Parallel fan-out” – “Phase 2b” – “Phase 2b” – “Single Claim Verifier”
SINGLE_CLAIM_VERIFICATION_PROMPT = """\
Você é um verificador de suficiência documental.
Avalie APENAS a claim abaixo contra as evidências fornecidas.
Não use conhecimento externo. Não complete lacunas por inferência.

Pergunta original: {query}

Claim a verificar:
  ID: {claim_id}
  Descrição: {claim_description}
  Tipo de evidência esperado: {expected_evidence_type}

Evidências recuperadas:
{evidence_text}

Classifique a claim como:
- "supported": evidência direta e suficiente.
- "contradicted": evidência que invalida a claim.
- "insufficient": falta evidência essencial.
- "conditionally_supported": suporte parcial, depende de condição não resolvida.

REGRAS:
- "supported" EXIGE supporting_evidence direta, textual e não-vazia.
- Se supporting_evidence estiver vazia → NÃO pode ser "supported".
- Toda evidência citada deve ser cópia literal do trecho presente acima.
- Gere repair_queries concretas para cada missing_condition.
- Na dúvida, marque "insufficient".

Responda EXCLUSIVAMENTE em JSON válido:
{{
  "claim_id": "{claim_id}",
  "status": "supported | contradicted | insufficient | conditionally_supported",
  "supporting_evidence": [
    {{"source_id": "id_doc", "content": "trecho exato", "page": null}}
  ],
  "contradicting_evidence": [],
  "exception_evidence": [],
  "missing_conditions": [],
  "repair_queries": [],
  "confidence": 0.0,
  "verifier_summary": "Breve explicação"
}}
"""

# “Phase 3 — Proof-Gated Renderer” – “Face 3” – “Proof-Gated Renderer” – “Fase 3” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Renderer” – “Proof-Gated Render” – “Proof-Gated Render” – “Proof-Gated Render” – “—Face 3 – Proof-Gated Render – “Exact” – “— ” – “—” – “—” – “—” – “ – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – –
PROOF_GATED_GENERATION_PROMPT = """\
Você é um gerador de respostas verificadas. Você só pode afirmar fatos que foram COMPROVADOS pelo certificado de prova abaixo.

Pergunta original: {query}

== CERTIFICADO DE PROVA ==
{proof_certificate}
== FIM DO CERTIFICADO ==

Evidências recuperadas (contexto):
{context_data}

REGRAS OBRIGATÓRIAS:
1. Pode afirmar como fato definitivo SOMENTE claims com status "supported".
2. Claims "conditionally_supported" → responda condicionalmente, mencionando as condições ausentes.
3. Claims "contradicted" → informe a contradição encontrada; BLOQUEIE a conclusão oposta.
4. Claims "insufficient" → diga explicitamente "não encontrei prova suficiente sobre [claim]".
5. NUNCA invente informações além do certificado de prova.
6. Use citações [id_doc:X] para referenciar os documentos fonte.
7. Se NENHUMA claim essencial (required_to_answer=true) foi comprovada, responda que não há evidências suficientes.
8. Não use context_data para criar novas conclusões fora do certificado.
9. Se qualquer claim essencial não estiver supported, a resposta deve indicar a limitação ou condição.

Formato esperado da resposta:
- Para claims supported: afirmação direta com citação.
- Para claims conditionally_supported: "A evidência permite concluir X, desde que Y."
- Para claims insufficient: "Não encontrei prova suficiente sobre Z."
- Para claims contradicted: "A evidência indica que [contradição]."

Gere a resposta final ao usuário seguindo estas regras.
"""
