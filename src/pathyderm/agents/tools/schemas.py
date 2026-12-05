# -----------------------------------------------------------------------------
# LLM RAILS CHEMICALS
# -----------------------------------------------------------------------------
AGENT_TOOLS_SCHEMA = [
    {
        "type": "function",
        "function": {
            "name": "pathrag_search",
            "description": "Graph-based semantic search across the knowledge graph. Retrieves entities, relationships, and text chunks using keyword matching against the indexing graph.\nIDEAL FOR: Factual questions about specific entities, relationships, or concepts in the documents.\nQUERY STRATEGY: Use short, focused KEYWORDS (entity names, concepts). This tool matches against entity names and relationship labels in the graph — concise terms work best.\nLIMITATION: Returns a limited subset — never use for counting or exhaustive listing. For those, use sql_query or grep_search_db(mode='count').\nNOTE: The system automatically also runs the original user question as a parallel search for safety.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keywords for graph search. Include BOTH the subject AND the intent of the user's question. Example: if user asks 'where did X work?' → query='X workplace location' (not just 'X'). Short focused terms work best for graph matching.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of previews to return (default 15). Higher = broader coverage.",
                        "default": 15,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_documents",
            "description": "Lista TODOS os documentos disponíveis na pasta ou no workspace atual. Retorna os nomes dos arquivos e seus IDs.\n\nQUANDO USAR (whenToUse):\n- PRIMEIRO PASSO quando o usuário pede resumo/síntese de todos os documentos\n- Quando precisa saber quais documentos existem antes de delegar a spawn_worker\n- Para descobrir o ID correto de um arquivo que você sabe o nome\n- Antes de qualquer tarefa que envolva TODOS os documentos (não apenas um)",
            "parameters": {
                "type": "object",
                "properties": {},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "inspect_document",
            "description": "Escaneia a estrutura de um documento com profundidade configurável. Zero custo de LLM — leitura direta do banco.\n\nNÍVEIS DE PROFUNDIDADE (depth):\n1 = Nome do arquivo + headings # (visão geral rápida)\n2 = + subheadings ## (estrutura completa)\n3 = + termos em **negrito** (índice semântico)\n4 = + primeiros 500 chars de cada seção (preview de conteúdo)\n\nUse ANTES de read_document para localizar a seção exata — paradigma 'inspect-then-read'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "O ID numérico do documento (obtido via list_documents ou pathrag_search).",
                    },
                    "depth": {
                        "type": "integer",
                        "description": "Nível de profundidade (1-4). Padrão: 2.",
                        "enum": ["1", "2", "3", "4"],
                    },
                },
                "required": ["document_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_document",
            "description": "Lê o conteúdo completo de um documento a partir do offset especificado. Use após list_documents e inspect_document para ler um longo parágrafo contínuo, não para responder perguntas amplas.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "CRÍTICO: O ID numérico/alfanumérico do arquivo. Deve ser extraído EXCLUSIVAMENTE da propriedade 'id' da tag XML <document id='X'> ou do list_documents.",
                    },
                    "offset_chars": {
                        "type": "integer",
                        "description": "Posição inicial da leitura em caracteres (útil para paginar se o documento for longo). Omita para ler do início.",
                        "default": 0,
                    },
                    "limit_tokens": {
                        "type": "integer",
                        "description": "Limite opcional para leitura (padrão 3000 tokens ~ 12000 chars)",
                        "default": 3000,
                    },
                },
                "required": ["document_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "keyword_search",
            "description": 'Busca Estruturada no banco via TSVECTOR (estilo Google). SÓ USE ESTA FERRAMENTA PARA SUBSTANTIVOS PRÓPRIOS (nomes, organizações, códigos, IDs). NUNCA use para buscar verbos, ações ou perguntas (ex: "executou", "onde foi", "condição"). Se a dúvida envolver verbos ou conceitos, USE O `rag_search`. Para palavras em qualquer ordem no texto, separe por espaço (ex: pessoa documento). Para frases EXATAS coladas, use aspas (ex: "evento técnico"). Para OR use OR maiúsculo (ex: termo1 OR termo2). Para excluir use menos (ex: termo -excluido). Extremamente rápida, use no lugar de regex ou buscas cegas.',
            "parameters": {
                "type": "object",
                "properties": {
                    "term": {
                        "type": "string",
                        "description": "O termo ou expressão de busca booleana estilo websearch.",
                    }
                },
                "required": ["term"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "grep_search_db",
            "description": "[USO AVANÇADO DO ORQUESTRADOR]: Busca cirúrgica via PostgreSQL Regular Expressions (PCRE). SÓ USE PARA PADRÕES ESTRUTURAIS EXATOS (ex: CEPs, regexes curtas em IDs). NUNCA use regex para tentar encontrar verbos desconexos ligados a substantivos distantes (ex: 'trabalhava.*?empresa' falhará letalmente se a ordem não for idêntica). Se a busca for semântica ou conceitual, USE O `rag_search`. Se a regex falhar, não insista repetindo-a. Alterne para o keyword_search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "regex_pattern": {
                        "type": "string",
                        "description": "Padrão Regex estilo POSIX (aceito pelo PostgreSQL com ~*).",
                    },
                    "output_mode": {
                        "type": "string",
                        "enum": ["count", "ids_only", "content"],
                        "description": "Modo de saída. 'ids_only' retorna apenas quais docs deram match (economiza tokens intensamente). 'content' traz os trechos exatos. 'count' apenas o número de matches.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Número máximo de respostas.",
                        "default": 20,
                    },
                },
                "required": ["regex_pattern", "output_mode"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_chunk_detail",
            "description": "LÊ DETALHES EXATOS DE UM DOCUMENTO: Lê o conteúdo real a partir de um preview. Retorna o texto XML cru daquele trecho específico do arquivo. Use quando encontrou o ID da evidência no `pathrag_search` e precisa validar ou gerar a citação daquela linha/trecho.",
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_id": {
                        "type": "string",
                        "description": "O ID exato do documento retornado na busca (ex: '2403', '104').",
                    },
                    "offset_chars": {
                        "type": "integer",
                        "description": "Offset em caracteres para ler. Se a ferramenta retornar truncado, chame de novo somando o offset_chars para ler mais páginas/bytes.",
                        "default": 0,
                    },
                    "limit_chars": {
                        "type": "integer",
                        "description": "Máximo de caracteres a retornar. Padrão: 8000.",
                        "default": 8000,
                    },
                },
                "required": ["doc_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "spawn_worker",
            "description": "DELEGAÇÃO A SUB-AGENTE: Aciona sub-agentes para completar tarefas complexas.\n\nQUANDO USAR:\n- Tarefas que exigem leitura profunda, sumarização, ou extração de múltiplos documentos.\n- Valioso para proteger sua janela de contexto principal e paralelizar análises.\n\nMODO DE ANÁLISE CRUZADA (NotebookLM):\nSe você precisa que o agente compare 2 ou mais documentos simultaneamente, deixe `map_reduce_mode` = false. Isso envia todos os IDs para UM SÓ agente.\n\nMODO MAP-REDUCE PARALELO:\nSe você precisa analisar/resumir VÁRIOS documentos independentes (ex: 30 documentos), defina `map_reduce_mode` = true. Basta enviar UMA ÚNICA chamada de `spawn_worker` contendo TODOS os 30 IDs no array `document_ids`. O motor do sistema spawnará automaticamente e massivamente 30 workers paralelos isolados (um para cada documento) e te retornará uma string concatenada.",
            "parameters": {
                "type": "object",
                "properties": {
                    "prompt": {
                        "type": "string",
                        "description": "The full task description and explicit context for the sub-agent. Because the sub-agent has NO memory of your conversation, you must pass all necessary prerequisite knowledge, precise IDs, file paths, and detailed instructions here.",
                    },
                    "role": {
                        "type": "string",
                        "enum": [
                            "extractor",
                            "summarizer",
                            "analyst",
                            "legal_reviewer",
                        ],
                        "description": "O papel intelectual que o sub-agente vai assumir. 'extractor' (coleta fatos precisos), 'summarizer' (cria sumários densos de alto nível), 'analyst' (procura anomalias e cruza métricas lógicas), 'legal_reviewer' (caça ativamente cláusulas e dados contratuais exatos). Escolha o que melhor se adapta à Tarefa.",
                    },
                    "tools_allowed": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de tools. Sugestão padrão: ['read_chunk_detail', 'grep_search_db', 'keyword_search', 'inspect_document', 'read_document'].",
                    },
                    "max_iterations": {
                        "type": "integer",
                        "description": "Máximo de turnos iterativos para ele iterar com paginação (padrão 4).",
                    },
                    "document_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de document IDs numéricos para analisar. Envie TODOS os IDs que deseja processar nesta mesma chamada.",
                    },
                    "map_reduce_mode": {
                        "type": "boolean",
                        "description": "Define como os documentos serão processados. Se false, UM ÚNICO sub-agente receberá todos os documentos (Use false sempre que a tarefa exigir que o agente COMPARE os documentos entre si, estilo NotebookLM). Se true, ativa o processamento massivo criando um novo agente ISOLADO para CADA documento no array (Use verdadeiro para sumarizar ou extrair de listas longas independentes). O valor Padrão é false.",
                        "default": False,
                    },
                },
                "required": ["prompt"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_answer",
            "description": "Chame esta função APENAS quando você TIVER CERTEZA ABSOLUTA da resposta final, com 85%+ de confiança, ou quando esgotou completamente as possibilidades de busca. Ela encerra a investigação.",
            "parameters": {
                "type": "object",
                "properties": {
                    "internal_reasoning": {
                        "type": "string",
                        "description": "CRÍTICO: OBRIGATÓRIO, MAS SEJA EXTREMAMENTE SUCINTO. Escreva no máximo 3 sentenças justificando a resposta final baseada no contexto. Não faça bullet points infinitos, ou você causará truncate no payload.",
                    },
                    "answer": {
                        "type": "string",
                        "description": "A resposta final ao usuário, usando markdown. SEJA CURTO, CONCISO E DIRETO. NÃO disserte além do perguntado. É OBRIGATÓRIO incluir citações no formato [E<ID_DO_DOC>|ln:N] ao final de cada afirmação factual. NUNCA mencione palavras-chave brutas como 'Documento X' nem crie cabeçalhos expondo IDs brutos na sua resposta visual. Responda num texto normal lido por humanos.\n\nATENÇÃO COM TABELAS: NUNCA use quebras de linha (\\n) dentro das células da tabela. O validador quebra parágrafos. Use <br> para separar linhas na célula.",
                    },
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "source": {
                                    "type": "string",
                                    "description": "Nome do arquivo/documento. (Não preencha chaves aleatórias, puxe do PathRAG)",
                                },
                                "document_id": {
                                    "type": "string",
                                    "description": "ID exato do documento do banco de dados (crucial para o clique na UI, ex: '12', '109')",
                                },
                            },
                        },
                        "description": "Lista de fontes consultadas.",
                    },
                },
                "required": ["internal_reasoning", "answer"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "sql_query",
            "description": "[USO AVANÇADO DO ORQUESTRADOR]: Executa uma query SQL (Apenas SELECT) no banco de dados PostgreSQL.\nUSE PARA: Contagens absolutas (COUNT), agregações (SUM, AVG), cruzamento de metadados.\nTABELAS DISPONÍVEIS (schema real — NÃO invente outras):\n  - rag_documents (id, namespace, content, meta JSONB) — chunks de texto dos documentos\n  - graph_nodes (namespace, node_id, data JSONB) — entidades do grafo de conhecimento\n  - graph_edges (namespace, source_id, target_id, weight, data JSONB) — relações entre entidades\nFILTRO OBRIGATÓRIO: Adicione `WHERE namespace = 'seu_namespace'` a TODA query. Se o namespace terminar em asterisco, use `LIKE`.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "A query SQL a ser executada. Exemplo OBRIGATÓRIO de filtro: SELECT COUNT(*) FROM rag_documents WHERE namespace = 'seu_namespace'",
                    }
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": "Busca Vetorial Semântica Híbrida (Vector + BM25). MANDATÓRIO PARA BUSCAS SEMÂNTICAS, CONCEITOS, VERBOS E AÇÕES! Se o usuário perguntar 'onde ela trabalhava?', 'qual foi o motivo?' ou fazer perguntas conceituais, DEVE usar o `rag_search`, pois a matemática vetorial mapeia verbos ('trabalhar') para substantivos físicos ('Hospital', 'Loja') sem precisar do termo exato. \nIDEAL FOR: Direct factual questions onde a semântica importa mais que o termo léxico exato.\nWHEN TO USE: FIRST tool para buscar eventos, fatos, doenças, e locais.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query — use the full natural language question or a semantically rich phrase. Full sentences work BETTER here than keywords.",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Number of results to return (default 15).",
                        "default": 15,
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "record_findings",
            "description": "Registra ativamente fatos descobertos no seu rascunho de sessão exclusivo. Use apenas para salvar informações RELEVANTES DIRETAMENTE à pergunta do usuário. Cada fato DEVE incluir a citação [E<ID_DO_DOC_NO_CONTEXTO>], etc.\nQUANDO USAR:\n- Após identificar dados-chave (nomes, datas, valores) que respondem à dúvida primária\n- Para consolidar fontes ANTES de formular a resposta final\nIMPORTANTE: Fatos registrados são apenas para sua reflexão privativa (scratchpad). Não os liste na resposta final a menos que correspondam estritamente ao que foi pedido. Tentar buscar ou deduzir informações não solicitadas (ex: frequência de um nome) é estritamente proibido.",
            "parameters": {
                "type": "object",
                "properties": {
                    "facts": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de fatos específicos para a pergunta atual. Cada fato DEVE incluir citação: 'Nome da pessoa: Maria Silva [E42]', 'Valor: R$ 3.500,00 [E73]'.",
                    }
                },
                "required": ["facts"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_python",
            "description": "Executa código Python em sandbox seguro para análise documental avançada. O código roda num ambiente isolado (sem acesso a disco, rede ou sistema) mas com SUPER-PODERES DE MAP-REDUCE.\n\nMÓDULOS E FUNÇÕES REPL EXCLUSIVAS (já injetados):\n- `sub_query(prompt: str, context: str) -> str`: Chama diretamente um LLM rápido DE DENTRO DO PYTHON. Ideal para resolver o padrão 'Agulha no Palheiro' sem gastar sua janela de contexto principal. Ex: `for k, text in docs.items(): results.append(sub_query('Resuma os ganhos', text))`.\n- `re, json, math, statistics, collections, datetime, csv, itertools` etc.\n\nVARIÁVEIS PRÉ-INJETADAS:\n- `docs`: dict {doc_id: conteúdo_str} com documentos pré-carregados\n- `doc_ids`: lista de IDs dos documentos carregados\n\nQUANDO USAR:\n- Encontrar 'Agulha no Palheiro' (Needle in a Haystack): Varra grandes dicionários via regex ou slice e passe apenas trechos específicos para `sub_query` para extração LLM, devolvendo apenas a resposta final.\n- Regex complexas, cruzamentos e estatísticas via Python puro.\n\nANTI-PATTERNS (NÃO USE ESTA FERRAMENTA PARA):\n- Busca global de ocorrências de palavras ou contagens diretas. Use `grep_search_db` para buscas textuais literais!\n- ATENÇÃO EXTREMA: A variável `docs` estará VAZIA `{}` a menos que você passe IDs explícitos em `document_ids` ou já possua documentos no histórico. Omissão causará loops silenciosos rotacionando no vácuo se o script iterar em `docs.items()`.\n\nRegra: USE print() para debug e sempre atribua a 'result' o valor final a ser retornado para você.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Código Python a executar. Máximo 10.000 caracteres. Use print() para output.",
                    },
                    "document_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Lista de IDs de documentos para pré-carregar no namespace `docs`. Obtenha os IDs via pathrag_search, keyword_search, ou list_documents. Se omitido, docs ficará vazio.",
                    },
                },
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "intuition_exploration",
            "description": "Aciona o raciocínio latente do modelo (HyDE). O LLM tenta responder à pergunta abstrata usando apenas seu conhecimento interno (sem RAG), simulando uma resposta ideal. É extremamente útil para gerar jargões, sinônimos, nomes hipotéticos de documentos e conceitos teóricos (Quebrando o Gap Semântico). Use o resultado retornado como base (bag of words) para fazer uma keyword_search ou pathrag_search muito mais assertiva.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "O tópico abstrato ou pergunta do usuário para explorar e expandir.",
                    }
                },
                "required": ["topic"],
            },
        },
    },
]

# Separate manage_todos schedule for conditional inclusion in the Submit-Only area
MANAGE_TODOS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "manage_todos",
        "description": "Crie e gerencie uma lista de tarefas para rastrear o progresso da sua investigação. Use PROATIVAMENTE quando a pergunta exigir 3+ passos distintos de busca. Marque como in_progress ANTES de começar cada passo, e completed IMEDIATAMENTE após concluir. Mantenha UMA tarefa in_progress por vez. Remova tarefas irrelevantes. NÃO use para perguntas triviais de 1-2 passos.",
        "parameters": {
            "type": "object",
            "properties": {
                "todos": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "content": {
                                "type": "string",
                                "description": "Descrição imperativa da tarefa (ex: 'Buscar cláusula de rescisão no contrato')",
                            },
                            "status": {
                                "type": "string",
                                "enum": ["pending", "in_progress", "completed"],
                                "description": "Estado atual da tarefa",
                            },
                        },
                        "required": ["content", "status"],
                    },
                    "description": "A lista COMPLETA e atualizada de tarefas (substituição atômica — envie todas, não apenas as alteradas)",
                }
            },
            "required": ["todos"],
        },
    },
}

# Tool Schema web_fetch (injected conditionally via global_config["enable_web_fetch"])
WEB_FETCH_SCHEMA = {
    "type": "function",
    "function": {
        "name": "web_fetch",
        "description": (
            "Busca conteúdo de uma URL pública da internet e retorna como texto markdown. "
            "Use APENAS quando os documentos internos não tiverem a informação necessária. "
            "Resultados são marcados como FONTE EXTERNA e NÃO geram citações [E0]."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "URL completa para buscar (ex: https://example.com/page)",
                },
                "extraction_focus": {
                    "type": "string",
                    "description": "Opcional: tópico específico para focar na extração do conteúdo.",
                },
            },
            "required": ["url"],
        },
    },
}
