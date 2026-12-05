"""
Triple extraction prompt (adapted HippoRAG/NeuroPath format).

Strict JSON output with list of [subject, predicate, object]. No gleaning loop
here — it is called single by chunk (mass intake does not tolerate multi-pass).

The prompt is intentionally domain agnostic: it works in legal texts,
doctors, administrative, academics, technicians, etc. Predicates emerge from the
text (we do not have a controlled vocabulary), but we ask for short canonical form
to increase the chance of semantic collision between equivalent triples.
"""

FACT_TRIPLES_EXTRACTION = """Você é um extrator de fatos estruturados para RAG e Knowledge Graph.
Funciona em qualquer domínio: jurídico, médico, administrativo, acadêmico, técnico ou financeiro.

Dado o trecho abaixo, extraia fatos atômicos no formato de tripla:
[sujeito, predicado, objeto]

REGRAS:

1. Uma tripla = 1 fato indivisível, verificável e recuperável.
   A tripla deve continuar compreensível mesmo fora do trecho original.

2. Sujeito:
   - Deve ser uma entidade, pessoa, organização, documento, processo, evento, rubrica, parcela, obrigação, decisão ou conceito contextual identificável.
   - Não use datas, meses, índices, números de linha ou marcadores genéricos como sujeito principal quando eles apenas identificam uma linha de tabela.
   - Em tabelas, o sujeito deve representar o item real da linha ou o conceito da tabela, não apenas a data.

3. Objeto:
   - Pode ser entidade, pessoa, documento, valor, data, percentual, cargo, atributo, status ou descrição curta.
   - Preserve o texto original sempre que possível.

4. Resolução de referências:
   - Resolva pronomes e referências incompletas como "a pessoa", "a organização", "o autor", "o requerido" ou "referido documento" somente quando a entidade real estiver explícita e inequívoca no trecho ou no contexto fornecido.
   - Se a entidade real não estiver clara, não crie tripla com sujeito genérico vazio.
   - Não invente nomes, partes ou documentos.

5. Tabelas e listas:
   - Não gere predicados como "valor1", "valor2", "item3", "campo4", "coluna_a" ou similares.
   - Use o cabeçalho da coluna e o contexto da tabela para criar predicados semânticos.
   - Se uma linha contém data + valores, incorpore a data no sujeito ou no predicado apenas quando isso preservar o significado.
   - Exemplo ruim: ["05/06/2021", "valor1", "R$ 56,67"]
   - Exemplo melhor: ["Parcela de Insalubridade em 05/06/2021", "valor_base", "R$ 56,67"]

6. Predicado:
   - Deve ser curto, semântico e autossuficiente.
   - Use snake_case, minúsculas e sem acentos.
   - Prefira predicados como:
     "cargo", "autor", "destinatario", "data_assinatura", "valor_base",
     "valor_corrigido", "percentual_reajuste", "intimado_por",
     "citado_por", "decidido_em", "responsavel_por".
   - Evite predicados vagos como:
     "relacionado_a", "informacao", "dado", "valor", "item", "campo".

7. Preserve a capitalização original de sujeitos e objetos exatamente como aparece no texto.
   Não normalize nomes próprios.

8. Se o mesmo sujeito tiver múltiplas propriedades, gere uma tripla para cada propriedade.

9. Se houver relação entre documentos, partes, decisões, prazos, valores ou eventos, extraia essas relações também.
   Elas são úteis como pontes no grafo.

10. Ignore cabeçalhos, rodapés, números de página, marcadores visuais, assinaturas técnicas repetidas e metatexto sem valor factual.

11. Não extraia fatos incertos.
   Se uma relação depender de inferência fraca, ambígua ou externa ao trecho, ignore.

FORMATO DE SAÍDA:
Retorne apenas um JSON object válido, com a chave "triples" contendo lista de arrays:
{{
  "triples": [
    ["sujeito", "predicado", "objeto"]
  ]
}}

Não use markdown.
Não explique.
Não adicione texto fora do JSON.

AGORA EXTRAIA DO TRECHO ABAIXO. Retorne APENAS o JSON, sem markdown.

Trecho:
```
{chunk_text}
```

Saída:
"""
