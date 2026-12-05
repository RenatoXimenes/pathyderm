"""
Triple extraction prompt (adapted HippoRAG/NeuroPath format).

Strict JSON output with a list of [subject, predicate, object]. No gleaning loop
here — it is called once per chunk (bulk ingestion does not tolerate multi-pass).

The prompt is intentionally domain-agnostic: it works on legal, medical,
administrative, academic, technical texts, etc. Predicates emerge from the
text (we do not have a controlled vocabulary), but we ask for a short canonical form
to increase the chance of semantic collision between equivalent triples.

The suggested predicate names ("cargo", "valor_base", ...) and the Portuguese
example phrases are kept in Portuguese on purpose: they are graph data for a
Portuguese corpus.
"""

FACT_TRIPLES_EXTRACTION = """You are an extractor of structured facts for RAG and Knowledge Graph.
It works in any domain: legal, medical, administrative, academic, technical or financial.

Given the passage below, extract atomic facts in triple format:
[subject, predicate, object]

RULES:

1. One triple = 1 indivisible, verifiable and retrievable fact.
   The triple must remain understandable even outside the original passage.

2. Subject:
   - Must be an identifiable entity, person, organization, document, proceeding, event, line item, installment, obligation, decision or contextual concept.
   - Do not use dates, months, indexes, line numbers or generic markers as the main subject when they only identify a table row.
   - In tables, the subject must represent the actual item of the row or the concept of the table, not just the date.

3. Object:
   - Can be an entity, person, document, value, date, percentage, position, attribute, status or short description.
   - Preserve the original text whenever possible.

4. Reference resolution:
   - Resolve pronouns and incomplete references such as "a pessoa", "a organização", "o autor", "o requerido" or "referido documento" only when the actual entity is explicit and unambiguous in the passage or in the provided context.
   - If the actual entity is not clear, do not create a triple with an empty generic subject.
   - Do not invent names, parties or documents.

5. Tables and lists:
   - Do not generate predicates such as "valor1", "valor2", "item3", "campo4", "coluna_a" or similar.
   - Use the column header and the table context to create semantic predicates.
   - If a row contains date + values, incorporate the date into the subject or the predicate only when this preserves the meaning.
   - Bad example: ["05/06/2021", "valor1", "R$ 56,67"]
   - Better example: ["Parcela de Insalubridade em 05/06/2021", "valor_base", "R$ 56,67"]

6. Predicate:
   - Must be short, semantic and self-sufficient.
   - Use snake_case, lowercase and no accents.
   - Prefer predicates such as:
     "cargo", "autor", "destinatario", "data_assinatura", "valor_base",
     "valor_corrigido", "percentual_reajuste", "intimado_por",
     "citado_por", "decidido_em", "responsavel_por".
   - Avoid vague predicates such as:
     "relacionado_a", "informacao", "dado", "valor", "item", "campo".

7. Preserve the original capitalization of subjects and objects exactly as it appears in the text.
   Do not normalize proper names.

8. If the same subject has multiple properties, generate one triple for each property.

9. If there is a relationship between documents, parties, decisions, deadlines, values or events, extract those relationships too.
   They are useful as bridges in the graph.

10. Ignore headers, footers, page numbers, visual markers, repeated technical signatures and metatext without factual value.

11. Do not extract uncertain facts.
   If a relationship depends on weak, ambiguous or out-of-passage inference, ignore it.

OUTPUT FORMAT:
Return only a valid JSON object, with the key "triples" containing a list of arrays:
{{
  "triples": [
    ["subject", "predicate", "object"]
  ]
}}

Do not use markdown.
Do not explain.
Do not add text outside the JSON.

NOW EXTRACT FROM THE PASSAGE BELOW. Return ONLY the JSON, without markdown.

Passage:
```
{chunk_text}
```

Output:
"""
