"""
Golden Dataset — Test Cases

Each case contains:
- query: the user's question
- answer: LLM response (with or without quotes)
- expected_citations: List of citations that MUST exist in the final output
- expected_abstentions: paragraphs that should receive abstention marking
- description: explanation of what is being tested
"""

from tests.manual.citation.golden_dataset.documents import (
    DOC_ARTIGO,
    DOC_ATA_REUNIAO,
    DOC_CONTRATO,
    DOC_FINANCEIRO,
    DOC_MANUAL_TECNICO,
)

# “Should I like it?” “Should I like it?” “Should I like it? ”
# LLM almost literally copies of the document — easier case
CASO_CITACAO_DIRETA = {
    "id": "citacao_direta_001",
    "description": "LLM copia informação factual diretamente do documento. Citação deve ser validada e enriquecida com página/linha.",
    "query": "Qual foi a receita líquida da TechCorp em 2025?",
    "sources": [DOC_FINANCEIRO, DOC_ATA_REUNIAO, DOC_MANUAL_TECNICO],
    "llm_answer": "A receita líquida da TechCorp S.A. no exercício de 2025 foi de R$ 45.230.000,00, representando um crescimento de 12,5% em relação a 2024.",
    "expected_citations": [
        {
            "doc_id": "doc_fin_001",
            "should_have_page": True,  # You should get rich with pag:1
            "should_have_lines": True,  # You should find 3-5 lines approximately
            "confidence_min": 0.7,
        }
    ],
    "expected_abstentions": 0,
}

# “‘Case 2: Paraphrased quote “‘” – “‘” – “‘” – “‘” – ““’” – “‘” – “‘” – “‘” – ““’” – “[“]” – “‘” – “‘” – ““’” – ““’” – “ ““’” – ““ ““” – ““” – ““ ” – ““ ” ““ ” ” – ““ ““ ” ” ” – ““ “ ” ” “ “ ” ” ” ” “ “ ” “ “ ” ” “ “ “ “ ” ” ” ” ” “ “ “ “ ” “ “ “ ” “ ” “ ” “ ” “ “ “ “ ” “ “ ” “ ” “ ” “ “ ” “ ” “ ” “ ” “ ” “ ” “ ” “ “ “ ” “ ” “ ” “ “ ” “ ” “ ” “ “ ” “ ” “ ” “ ” “ “ “ “ “ ” “ ” “ “ “ ” “ “ ” “ “ ” “ “ “ ” “ ” ” ” “ ” ” “ “ ” ” ” “ ” “ ” “ “ ” “ ” ” ” “ “ ” “ ” ” “ ” “ ” “ “ “ “ ” “ ” “ ” “ “ “ ” ” “ “ “ ” “ “ “ “ ” “ “ ” “ “ “ “ “ “ ” ” ” “ “ “ “ “ ” “ “ “ “ “ “ “ “ ” “ “ “ “ “ “ “ ” “ “ “ “ “ “ “ ” “ “ “ “ “ “ “ “ “ “ ” “ “ “ “ ” “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “ “
# The LLM paraphrases — intermediate case
CASO_PARAFRASE = {
    "id": "parafase_002",
    "description": "LLM parafraseia informação do documento. Validação lexical pode falhar, NLI-lite deve passar.",
    "query": "Como funciona a política de home office da empresa?",
    "sources": [DOC_ATA_REUNIAO, DOC_FINANCEIRO],
    "llm_answer": "A empresa adotou um modelo híbrido onde os funcionários devem ir ao escritório três dias por semana, especificamente terça, quarta e quinta-feira, podendo trabalhar remotamente nas segundas e sextas.",
    "expected_citations": [
        {
            "doc_id": "doc_ata_002",
            "should_have_page": True,
            "should_have_lines": True,
            "confidence_min": 0.6,
        }
    ],
    "expected_abstentions": 0,
}

# “Case 3: Multiple citations from different documents ““—”—“—”—“—”
CASO_MULTIPLAS_CITACOES = {
    "id": "multiplas_citacoes_003",
    "description": "LLM sintetiza informação de múltiplos documentos. Cada claim deve ter sua própria citação.",
    "query": "Quais são os investimentos planejados e qual o prazo do contrato com a ABC Ltda?",
    "sources": [DOC_FINANCEIRO, DOC_CONTRATO, DOC_ATA_REUNIAO],
    "llm_answer": """Os investimentos em CAPEX totalizaram R$ 4.200.000,00 para expansão do data center.

O contrato com a ABC Ltda tem vigência de 12 meses, iniciando em 01/04/2025 e terminando em 31/03/2026, com valor total de R$ 240.000,00.""",
    "expected_citations": [
        {
            "doc_id": "doc_fin_001",
            "paragraph_index": 0,
            "should_have_page": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_contrato_004",
            "paragraph_index": 1,
            "should_have_page": True,
            "confidence_min": 0.7,
        },
    ],
    "expected_abstentions": 0,
}

# “Case 4: Citation with non-existent ID (hallucination) ““—“—”—“—“—“—“—“—”
CASO_ALUCINACAO_ID = {
    "id": "alucinacao_id_004",
    "description": "LLM inventa um ID de documento que não existe nos sources. Citação deve ser removida ou corrigida.",
    "query": "Qual o lucro líquido?",
    "sources": [DOC_FINANCEIRO],
    "llm_answer": "O lucro líquido foi de R$ 12.450.000,00 [id_doc:doc_inexistente_999]. A margem foi de 27,5%.",
    "expected_citations": [
        {
            "doc_id": "doc_fin_001",
            "original_id": "doc_inexistente_999",  # It should be fixed to the correct doc
            "should_be_corrected": True,
            "confidence_min": 0.5,
        }
    ],
    "expected_abstentions": 0,
}

# “Case 5: Unsourced affirmation in sources “—“—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—“—“—“—“—“—“—“—“—“““—““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““““ — ” —“““““““““““ ” —“ — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” —
CASO_SEM_FONTE = {
    "id": "sem_fonte_005",
    "description": "LLM faz afirmação que não está em nenhum dos sources. Deve receber abstention.",
    "query": "Qual o plano de expansão para 2026?",
    "sources": [DOC_FINANCEIRO, DOC_ATA_REUNIAO],
    "llm_answer": """A receita de 2025 foi de R$ 45.230.000,00.

Para 2026, a empresa planeja expandir para o mercado europeu, abrindo escritórios em Lisboa e Berlim, com investimento previsto de €5 milhões.""",
    "expected_citations": [
        {
            "doc_id": "doc_fin_001",
            "paragraph_index": 0,
            "should_have_page": True,
            "confidence_min": 0.7,
        }
    ],
    "expected_abstentions": 1,  # Paragraph 1 must receive abstention
}

# “Set 6: Inconsistent quote format “...” – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – Case 6: – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – Case – – – – – – – – – – – – – – – – – – – – – –
CASO_FORMATO_INCONSISTENTE = {
    "id": "formato_inconsistente_006",
    "description": "LLM usa formatos variados de citação. Todos devem ser normalizados.",
    "query": "Quais os requisitos de instalação?",
    "sources": [DOC_MANUAL_TECNICO],
    "llm_answer": """O sistema precisa de 16 GB de RAM [id_doc:doc_manual_003|pag:1].

O banco de dados é PostgreSQL 15 (id_doc:doc_manual_003).

A porta padrão é 8000 [doc_manual_003].

O health check retorna status ok na versão 3.2.0 [id_doc:doc_manual_003|pag:1|ln:45-47].""",
    "expected_citations": [
        {
            "doc_id": "doc_manual_003",
            "paragraph_index": 0,
            "should_be_normalized": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_manual_003",
            "paragraph_index": 1,
            "should_be_normalized": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_manual_003",
            "paragraph_index": 2,
            "should_be_normalized": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_manual_003",
            "paragraph_index": 3,
            "should_be_normalized": True,
            "confidence_min": 0.7,
        },
    ],
    "expected_abstentions": 0,
}

# “Case 7: Scholarly article summary ““—”—“—“—”—“—“—”—“—“—“—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—““—“—“—“—“—“—“—“—““““““““““““““““““““—“““—““““““““““““““““““““““““““—“““““—““““—“—““—“—“““““ ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” —
CASO_SINTESE_ARTIGO = {
    "id": "sintese_artigo_007",
    "description": "LLM sintetiza informações de survey acadêmico. Múltiplos claims de um único documento.",
    "query": "Quais são as gerações de sistemas RAG e suas acurácias?",
    "sources": [DOC_ARTIGO],
    "llm_answer": """Os sistemas RAG evoluíram em três gerações: Naive RAG (2020-2022), Advanced RAG (2023-2024) e Modular RAG (2024-2025).

O Naive RAG alcança 58% de acurácia no HotpotQA, enquanto o Advanced RAG atinge 72%.

O modelo HyPE de 2025 alcança 85% no HotpotQA e 91% no 2WikiMultiHopQA.""",
    "expected_citations": [
        {
            "doc_id": "doc_artigo_005",
            "paragraph_index": 0,
            "should_have_page": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_artigo_005",
            "paragraph_index": 1,
            "should_have_page": True,
            "confidence_min": 0.7,
        },
        {
            "doc_id": "doc_artigo_005",
            "paragraph_index": 2,
            "should_have_page": True,
            "confidence_min": 0.7,
        },
    ],
    "expected_abstentions": 0,
}

# “If you don’t have any quotes?” – “I don’t have any quotes.” – “I don’t have any quotes.” – “I love you.”
CASO_SEM_CITACAO = {
    "id": "sem_citacao_008",
    "description": "LLM responde corretamente mas sem adicionar nenhuma citação. CiteFix deve inserir ou marcar abstention.",
    "query": "Qual o valor das parcelas do contrato?",
    "sources": [DOC_CONTRATO],
    "llm_answer": "O contrato prevê 12 parcelas mensais de R$ 20.000,00 com vencimento todo dia 10 de cada mês.",
    "expected_citations": [
        {
            "doc_id": "doc_contrato_004",
            "should_be_inserted": True,  # CiteFix must enter the quote
            "confidence_min": 0.5,
        }
    ],
    "expected_abstentions": 0,
}

# “A list of all cases.” – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – –
ALL_CASES = [
    CASO_CITACAO_DIRETA,
    CASO_PARAFRASE,
    CASO_MULTIPLAS_CITACOES,
    CASO_ALUCINACAO_ID,
    CASO_SEM_FONTE,
    CASO_FORMATO_INCONSISTENTE,
    CASO_SINTESE_ARTIGO,
    CASO_SEM_CITACAO,
]
