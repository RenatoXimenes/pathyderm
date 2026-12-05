"""
Golden Dataset — Controlled Test Documents

Each document is small (1-2 pages), with clear factual content
(data, names, numbers) so that the expected citations are unambiguous.
"""

# “Document 1: Financial Report “—”—“—”—“—“—”—“—“—”—“—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“— ”—“—“— ”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—“—“—““—“—““—“—“—“—“—“—“—“—“—“—““—“—“—“—“—“—“—“—“—“—““—“—“““—““—“““—“—“—“““““““““—““—“““““—“—“—“““““““—“—“—“—“—“—“—“—“ — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — ” — — ” — ” — ” — ” — ” —
DOC_FINANCEIRO = {
    "id": "doc_fin_001",
    "filename": "relatorio_financeiro_2025.pdf",
    "page_number": 1,
    "start_line": 1,
    "end_line": 40,
    "content": """<!-- Page 1 -->
# Relatório Financeiro Anual — Exercício 2025

## 1. Receita Líquida

A receita líquida da empresa TechCorp S.A. no exercício de 2025 foi de R$ 45.230.000,00 (quarenta e cinco milhões, duzentos e trinta mil reais), representando um crescimento de 12,5% em relação ao exercício anterior (2024), quando a receita foi de R$ 40.204.444,00.

## 2. Despesas Operacionais

As despesas operacionais totalizaram R$ 28.150.000,00, distribuídas da seguinte forma:

- Pessoal e encargos: R$ 15.800.000,00
- Tecnologia e infraestrutura: R$ 6.350.000,00
- Marketing e vendas: R$ 3.200.000,00
- Administrativo: R$ 2.800.000,00

## 3. Lucro Líquido

O lucro líquido do exercício foi de R$ 12.450.000,00, com margem líquida de 27,5%. O EBITDA atingiu R$ 17.080.000,00, com margem EBITDA de 37,8%.

## 4. Endividamento

A dívida líquida em 31/12/2025 era de R$ 8.900.000,00, resultando em uma relação Dívida Líquida/EBITDA de 0,52x. O índice de liquidez corrente era de 2,1.

## 5. Investimentos

Os investimentos em CAPEX totalizaram R$ 4.200.000,00, destinados principalmente à expansão do data center em São Paulo e à aquisição de novos servidores.
""".strip(),
}

# “Document 2: Minutes of Meeting “—”—“—”—“—”—“—“—”—“—”—“—“—“—”—“—“—”—“—“—“—“—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—”—“—”—“—“—“—”—“—“—”—“—“—”—“—“—“—”—“ ”—“ ”—“ ”—“ ”—“—“ ”— ”—“ ”—“ ”—“ ”—“ ”—“ ”—“—“ ”—“ ”—“ ”—“ ”—“ ”—“ ”—“ ” ”—“ ”—“ ”—“ ”—“ ” ” ”—“ ” ” ” ” ”—“ ”—“ ”—“ ”—“ ”“ ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” — ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” “ ” ” ” ” ” ” ” ” “ ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” ” “ ” ” ” “ ” ” “ ” ” ” ” “ ” “ ” ” “ ” “ ” “ ” “ ” “
DOC_ATA_REUNIAO = {
    "id": "doc_ata_002",
    "filename": "ata_reuniao_diretoria_2025_03.pdf",
    "page_number": 1,
    "start_line": 1,
    "end_line": 35,
    "content": """<!-- Page 1 -->
# Ata da Reunião Ordinária da Diretoria — Março/2025

**Data:** 15 de março de 2025
**Horário:** 14h00 às 16h30
**Local:** Sala de Reuniões 3, Edifício Sede

## Presentes

- Maria Silva (Diretora Presidente)
- João Santos (Diretor Financeiro)
- Ana Oliveira (Diretora de Tecnologia)
- João Silva (Diretor Comercial)

## Pauta e Deliberações

### 1. Aprovação do Orçamento 2025

O Diretor Financeiro apresentou o orçamento para 2025, com previsão de receita de R$ 50.000.000,00 e despesas de R$ 35.000.000,00. O orçamento foi aprovado por unanimidade.

### 2. Expansão do Data Center

A Diretora de Tecnologia propôs a expansão do data center de São Paulo com investimento de R$ 3.500.000,00, a ser concluído até dezembro de 2025. A proposta foi aprovada com a condição de que o ROI seja apresentado trimestralmente.

### 3. Política de Home Office

Ficou definido que a política de home office será mantida com 3 dias presenciais obrigatórios por semana (terça, quarta e quinta). Os demais dias (segunda e sexta) serão remotos.

### 4. Contratações

O Diretor Comercial solicitou a contratação de 15 novos vendedores para a região Nordeste, com início previsto para abril de 2025. Aprovado.
""".strip(),
}

# “Document 3: Technical Manual “—”—“—”—“—“—“—”—“—“—“—”—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“— ”—“—“—“—“—“—“— ”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—“—“—“—“—“—“—“ —“—“—“ —“—“ —“—“—“ —“ —“ — ” — ” — ” — ” — ” — ” — ” — ” — ” —“
DOC_MANUAL_TECNICO = {
    "id": "doc_manual_003",
    "filename": "manual_instalacao_sistema_v3.pdf",
    "page_number": 1,
    "start_line": 1,
    "end_line": 50,
    "content": """<!-- Page 1 -->
# Manual de Instalação — Sistema PathRAG v3.2

## 1. Requisitos Mínimos

- Processador: 4 núcleos (x86_64)
- Memória RAM: 16 GB
- Armazenamento: 100 GB SSD
- Sistema Operacional: Ubuntu 22.04 LTS ou superior

## 2. Instalação do Docker

Execute os seguintes comandos:

```bash
sudo apt update
sudo apt install docker.io docker-compose
sudo systemctl enable docker
sudo systemctl start docker
```

## 3. Configuração do Banco de Dados

O sistema utiliza PostgreSQL 15 como banco de dados principal. A string de conexão deve ser configurada na variável de ambiente DATABASE_URL:

```
DATABASE_URL=postgresql://pathrag:senha123@localhost:5432/pathrag_db
```

## 4. Variáveis de Ambiente Obrigatórias

| Variável | Descrição | Exemplo |
|---|---|---|
| DATABASE_URL | String de conexão PostgreSQL | postgresql://user:pass@host:5432/db |
| OPENAI_API_KEY | Chave da API OpenAI | example-provider-key |
| REDIS_URL | URL do Redis para cache | redis://localhost:6379/0 |
| JWT_SECRET | Segredo para tokens JWT | minha-chave-secreta-256bits |

## 5. Inicialização

Após configurar as variáveis, execute:

```bash
docker-compose up -d
```

O sistema estará disponível em http://localhost:8000 após aproximadamente 30 segundos.

## 6. Verificação

Para verificar se o sistema está rodando corretamente:

```bash
curl http://localhost:8000/health
```

A resposta esperada é: `{"status": "ok", "version": "3.2.0"}`
""".strip(),
}

# “Document 4: Contract “—”———————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————————
DOC_CONTRATO = {
    "id": "doc_contrato_004",
    "filename": "contrato_prestacao_servicos_001.pdf",
    "page_number": 1,
    "start_line": 1,
    "end_line": 45,
    "content": """<!-- Page 1 -->
# Contrato de Prestação de Serviços nº 001/2025

**CONTRATANTE:** Empresa ABC Ltda., CNPJ 00.000.000/0000-00, com sede na Rua das Flores, 100, São Paulo/SP.

**CONTRATADA:** TechCorp S.A., CNPJ 00.000.000/0000-00, com sede na Av. Paulista, 1000, São Paulo/SP.

## Cláusula 1ª — Objeto

O presente contrato tem por objeto a prestação de serviços de desenvolvimento de software, conforme especificações técnicas do Anexo I.

## Cláusula 2ª — Prazo

O prazo de vigência do contrato é de 12 (doze) meses, com início em 01/04/2025 e término em 31/03/2026, podendo ser prorrogado por igual período mediante acordo entre as partes.

## Cláusula 3ª — Valor

O valor total do contrato é de R$ 240.000,00 (duzentos e quarenta mil reais), a ser pago em 12 parcelas mensais de R$ 20.000,00 (vinte mil reais), com vencimento todo dia 10 de cada mês.

## Cláusula 4ª — Penalidades

Em caso de atraso no pagamento, incidirá multa de 2% (dois por cento) sobre o valor da parcela, acrescida de juros de 1% (um por cento) ao mês.

Em caso de descumprimento das obrigações pela CONTRATADA, esta estará sujeita a multa de 10% (dez por cento) sobre o valor total do contrato.

## Cláusula 5ª — Rescisão

O contrato poderá ser rescindido por qualquer das partes mediante notificação prévia de 30 (trinta) dias.
""".strip(),
}

# “Document 5: Academic Article “...” – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – –
DOC_ARTIGO = {
    "id": "doc_artigo_005",
    "filename": "artigo_rag_survey_2025.pdf",
    "page_number": 1,
    "start_line": 1,
    "end_line": 50,
    "content": """<!-- Page 1 -->
# RAG Systems: A Comprehensive Survey (2025)

## Abstract

This paper surveys the state of Retrieval-Augmented Generation (RAG) systems as of 2025. We analyze 150 papers published between 2020 and 2025, categorizing them into three generations: Naive RAG (2020-2022), Advanced RAG (2023-2024), and Modular RAG (2024-2025).

## 1. Introduction

Retrieval-Augmented Generation (RAG) was first introduced by Lewis et al. in 2020. The core idea is to augment language models with external knowledge retrieved from a corpus at inference time.

## 2. Naive RAG (2020-2022)

The Naive RAG pipeline consists of three stages:
1. **Indexing:** Documents are chunked and embedded
2. **Retrieval:** Top-k chunks are retrieved by cosine similarity
3. **Generation:** Retrieved chunks are concatenated with the query and fed to the LLM

The main limitation of Naive RAG is the retrieval quality — it often returns irrelevant chunks or misses critical information.

## 3. Advanced RAG (2023-2024)

Advanced RAG introduces pre-retrieval and post-retrieval optimizations:

**Pre-retrieval:**
- Document reranking with cross-encoders
- Query expansion and rewriting
- Hybrid search (BM25 + dense embeddings)

**Post-retrieval:**
- Context compression and filtering
- Re-ranking of retrieved chunks
- Citation verification

According to the RAGBench benchmark (2024), Advanced RAG achieves 72% accuracy on HotpotQA, compared to 58% for Naive RAG.

## 4. Modular RAG (2024-2025)

Modular RAG treats each component as an interchangeable module:
- Retrieval module: Vector DB, Graph DB, or hybrid
- Generation module: Any LLM (OpenAI, Anthropic, open-source)
- Memory module: Short-term and long-term context management

The HyPE model (2025) achieves state-of-the-art results with 85% accuracy on HotpotQA and 91% on 2WikiMultiHopQA.

## 5. Citation Quality

A critical challenge in RAG systems is citation quality. Studies show that:
- 30-40% of citations in Naive RAG are incorrect or unverifiable
- Advanced RAG with citation verification reduces this to 10-15%
- Modular RAG with dedicated citation modules achieves 5-8% error rate
""".strip(),
}

# “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents – “A list of all documents” – “A list” – “A list of all documents – “A list of all documents – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents” – “A list of all documents – – “A list of all documents – “A list of all documents – “A list of all documents – “A list of all documents – “ – “A list of all documents – – – – – – “A list of all documents – “A list of all documents – – – – – – – “A list of all documents – – – – – – – – – “ – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – – –
ALL_DOCS = [
    DOC_FINANCEIRO,
    DOC_ATA_REUNIAO,
    DOC_MANUAL_TECNICO,
    DOC_CONTRATO,
    DOC_ARTIGO,
]
