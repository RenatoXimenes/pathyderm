# -----------------------------------------------------------------------------
# LLM TOOL SCHEMAS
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
            "description": "Lists ALL documents available in the current folder or workspace. Returns the file names and their IDs.\n\nWHEN TO USE (whenToUse):\n- FIRST STEP when the user asks for a summary/synthesis of all documents\n- When you need to know which documents exist before delegating to spawn_worker\n- To find the correct ID of a file whose name you know\n- Before any task that involves ALL documents (not just one)",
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
            "description": "Scans the structure of a document with configurable depth. Zero LLM cost — direct database read.\n\nDEPTH LEVELS (depth):\n1 = File name + # headings (quick overview)\n2 = + ## subheadings (full structure)\n3 = + **bold** terms (semantic index)\n4 = + first 500 chars of each section (content preview)\n\nUse BEFORE read_document to locate the exact section — 'inspect-then-read' paradigm.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "The numeric ID of the document (obtained via list_documents or pathrag_search).",
                    },
                    "depth": {
                        "type": "integer",
                        "description": "Depth level (1-4). Default: 2.",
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
            "description": "Reads the full content of a document starting from the specified offset. Use after list_documents and inspect_document to read a long continuous paragraph, not to answer broad questions.",
            "parameters": {
                "type": "object",
                "properties": {
                    "document_id": {
                        "type": "string",
                        "description": "CRITICAL: The numeric/alphanumeric ID of the file. Must be extracted EXCLUSIVELY from the 'id' property of the XML tag <document id='X'> or from list_documents.",
                    },
                    "offset_chars": {
                        "type": "integer",
                        "description": "Starting read position in characters (useful for paging if the document is long). Omit to read from the beginning.",
                        "default": 0,
                    },
                    "limit_tokens": {
                        "type": "integer",
                        "description": "Optional read limit (default 3000 tokens ~ 12000 chars)",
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
            "description": 'Structured database search via TSVECTOR (Google-style). ONLY USE THIS TOOL FOR PROPER NOUNS (names, organizations, codes, IDs). NEVER use it to search for verbs, actions or questions (e.g.: "executou", "onde foi", "condição"). If the question involves verbs or concepts, USE `rag_search`. For words in any order in the text, separate them with spaces (e.g.: pessoa documento). For EXACT adjacent phrases, use quotes (e.g.: "evento técnico"). For OR use uppercase OR (e.g.: termo1 OR termo2). To exclude, use minus (e.g.: termo -excluido). Extremely fast, use it instead of regex or blind searches.',
            "parameters": {
                "type": "object",
                "properties": {
                    "term": {
                        "type": "string",
                        "description": "The term or websearch-style boolean search expression.",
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
            "description": "[ADVANCED ORCHESTRATOR USE]: Surgical search via PostgreSQL Regular Expressions (PCRE). ONLY USE FOR EXACT STRUCTURAL PATTERNS (e.g.: CEPs, short regexes on IDs). NEVER use regex to try to find disconnected verbs linked to distant nouns (e.g.: 'trabalhava.*?empresa' will fail fatally if the order is not identical). If the search is semantic or conceptual, USE `rag_search`. If the regex fails, do not insist by repeating it. Switch to keyword_search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "regex_pattern": {
                        "type": "string",
                        "description": "POSIX-style regex pattern (accepted by PostgreSQL with ~*).",
                    },
                    "output_mode": {
                        "type": "string",
                        "enum": ["count", "ids_only", "content"],
                        "description": "Output mode. 'ids_only' returns only which docs matched (saves tokens heavily). 'content' returns the exact passages. 'count' only the number of matches.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results.",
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
            "description": "READS EXACT DETAILS OF A DOCUMENT: Reads the actual content from a preview. Returns the raw XML text of that specific passage of the file. Use when you found the evidence ID in `pathrag_search` and need to validate or generate the citation for that line/passage.",
            "parameters": {
                "type": "object",
                "properties": {
                    "doc_id": {
                        "type": "string",
                        "description": "The exact document ID returned by the search (e.g.: '2403', '104').",
                    },
                    "offset_chars": {
                        "type": "integer",
                        "description": "Character offset to read from. If the tool returns truncated output, call it again adding to offset_chars to read more pages/bytes.",
                        "default": 0,
                    },
                    "limit_chars": {
                        "type": "integer",
                        "description": "Maximum number of characters to return. Default: 8000.",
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
            "description": "SUB-AGENT DELEGATION: Triggers sub-agents to complete complex tasks.\n\nWHEN TO USE:\n- Tasks that require deep reading, summarization, or extraction from multiple documents.\n- Valuable to protect your main context window and parallelize analyses.\n\nCROSS-ANALYSIS MODE (NotebookLM):\nIf you need the agent to compare 2 or more documents simultaneously, leave `map_reduce_mode` = false. This sends all IDs to ONE SINGLE agent.\n\nPARALLEL MAP-REDUCE MODE:\nIf you need to analyze/summarize MANY independent documents (e.g.: 30 documents), set `map_reduce_mode` = true. Just send ONE SINGLE `spawn_worker` call containing ALL 30 IDs in the `document_ids` array. The system engine will automatically and massively spawn 30 isolated parallel workers (one for each document) and return a concatenated string to you.",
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
                        "description": "The intellectual role the sub-agent will assume. 'extractor' (collects precise facts), 'summarizer' (creates dense high-level summaries), 'analyst' (looks for anomalies and cross-checks logical metrics), 'legal_reviewer' (actively hunts for exact clauses and contractual data). Choose the one that best fits the Task.",
                    },
                    "tools_allowed": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of tools. Default suggestion: ['read_chunk_detail', 'grep_search_db', 'keyword_search', 'inspect_document', 'read_document'].",
                    },
                    "max_iterations": {
                        "type": "integer",
                        "description": "Maximum number of iterative turns for it to iterate with pagination (default 4).",
                    },
                    "document_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of numeric document IDs to analyze. Send ALL the IDs you want to process in this same call.",
                    },
                    "map_reduce_mode": {
                        "type": "boolean",
                        "description": "Defines how the documents will be processed. If false, ONE SINGLE sub-agent will receive all documents (Use false whenever the task requires the agent to COMPARE the documents with each other, NotebookLM-style). If true, enables massive processing by creating a new ISOLATED agent for EACH document in the array (Use true to summarize or extract from long independent lists). The Default value is false.",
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
            "description": "Call this function ONLY when you are ABSOLUTELY CERTAIN of the final answer, with 85%+ confidence, or when you have completely exhausted the search possibilities. It ends the investigation.",
            "parameters": {
                "type": "object",
                "properties": {
                    "internal_reasoning": {
                        "type": "string",
                        "description": "CRITICAL: MANDATORY, BUT BE EXTREMELY SUCCINCT. Write at most 3 sentences justifying the final answer based on the context. Do not write endless bullet points, or you will cause the payload to be truncated.",
                    },
                    "answer": {
                        "type": "string",
                        "description": "The final answer to the user, using markdown. BE SHORT, CONCISE AND DIRECT. Do NOT elaborate beyond what was asked. It is MANDATORY to include citations in the format [E<DOC_ID>|ln:N] at the end of each factual statement. NEVER mention raw keywords such as 'Documento X' nor create headings exposing raw IDs in your visible answer. Answer in normal text read by humans.\n\nCAUTION WITH TABLES: NEVER use line breaks (\\n) inside table cells. The validator splits paragraphs. Use <br> to separate lines within a cell.",
                    },
                    "citations": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "source": {
                                    "type": "string",
                                    "description": "File/document name. (Do not fill in random keys, pull it from PathRAG)",
                                },
                                "document_id": {
                                    "type": "string",
                                    "description": "Exact document ID from the database (crucial for the click in the UI, e.g.: '12', '109')",
                                },
                            },
                        },
                        "description": "List of consulted sources.",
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
            "description": "[ADVANCED ORCHESTRATOR USE]: Executes an SQL query (SELECT only) on the PostgreSQL database.\nUSE FOR: Absolute counts (COUNT), aggregations (SUM, AVG), metadata cross-referencing.\nAVAILABLE TABLES (real schema — do NOT invent others):\n  - rag_documents (id, namespace, content, meta JSONB) — text chunks of the documents\n  - graph_nodes (namespace, node_id, data JSONB) — knowledge graph entities\n  - graph_edges (namespace, source_id, target_id, weight, data JSONB) — relationships between entities\nMANDATORY FILTER: Add `WHERE namespace = 'your_namespace'` to EVERY query. If the namespace ends with an asterisk, use `LIKE`.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The SQL query to execute. MANDATORY filter example: SELECT COUNT(*) FROM rag_documents WHERE namespace = 'your_namespace'",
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
            "description": "Hybrid Semantic Vector Search (Vector + BM25). MANDATORY FOR SEMANTIC SEARCHES, CONCEPTS, VERBS AND ACTIONS! If the user asks 'onde ela trabalhava?', 'qual foi o motivo?' or asks conceptual questions, you MUST use `rag_search`, because vector math maps verbs ('trabalhar') to physical nouns ('Hospital', 'Loja') without needing the exact term. \nIDEAL FOR: Direct factual questions where semantics matter more than the exact lexical term.\nWHEN TO USE: FIRST tool to search for events, facts, diseases, and places.",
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
            "description": "Actively records discovered facts in your exclusive session scratchpad. Use only to save information DIRECTLY RELEVANT to the user's question. Each fact MUST include the citation [E<DOC_ID_IN_CONTEXT>], etc.\nWHEN TO USE:\n- After identifying key data (names, dates, amounts) that answer the primary question\n- To consolidate sources BEFORE formulating the final answer\nIMPORTANT: Recorded facts are only for your private reflection (scratchpad). Do not list them in the final answer unless they strictly match what was asked. Trying to search for or deduce unrequested information (e.g.: frequency of a name) is strictly forbidden.",
            "parameters": {
                "type": "object",
                "properties": {
                    "facts": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of facts specific to the current question. Each fact MUST include a citation: 'Person name: Maria Silva [E42]', 'Amount: R$ 3.500,00 [E73]'.",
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
            "description": "Executes Python code in a secure sandbox for advanced document analysis. The code runs in an isolated environment (no disk, network or system access) but with MAP-REDUCE SUPERPOWERS.\n\nEXCLUSIVE REPL MODULES AND FUNCTIONS (already injected):\n- `sub_query(prompt: str, context: str) -> str`: Directly calls a fast LLM FROM INSIDE PYTHON. Ideal for solving the 'Needle in a Haystack' pattern without spending your main context window. E.g.: `for k, text in docs.items(): results.append(sub_query('Summarize the earnings', text))`.\n- `re, json, math, statistics, collections, datetime, csv, itertools` etc.\n\nPRE-INJECTED VARIABLES:\n- `docs`: dict {doc_id: content_str} with preloaded documents\n- `doc_ids`: list of IDs of the loaded documents\n\nWHEN TO USE:\n- Finding a 'Needle in a Haystack': Sweep large dictionaries via regex or slicing and pass only specific passages to `sub_query` for LLM extraction, returning only the final answer.\n- Complex regexes, cross-referencing and statistics via pure Python.\n\nANTI-PATTERNS (DO NOT USE THIS TOOL FOR):\n- Global search for word occurrences or direct counts. Use `grep_search_db` for literal text searches!\n- EXTREME CAUTION: The `docs` variable will be EMPTY `{}` unless you pass explicit IDs in `document_ids` or already have documents in the history. Omitting them will cause silent loops spinning in a vacuum if the script iterates over `docs.items()`.\n\nRule: USE print() for debugging and always assign to 'result' the final value to be returned to you.",
            "parameters": {
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Python code to execute. Maximum 10,000 characters. Use print() for output.",
                    },
                    "document_ids": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of document IDs to preload into the `docs` namespace. Get the IDs via pathrag_search, keyword_search, or list_documents. If omitted, docs will be empty.",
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
            "description": "Triggers the model's latent reasoning (HyDE). The LLM tries to answer the abstract question using only its internal knowledge (without RAG), simulating an ideal answer. It is extremely useful for generating jargon, synonyms, hypothetical document names and theoretical concepts (Bridging the Semantic Gap). Use the returned result as a base (bag of words) to run a much more precise keyword_search or pathrag_search.",
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "The abstract topic or user question to explore and expand.",
                    }
                },
                "required": ["topic"],
            },
        },
    },
]

# Separate manage_todos schema for conditional inclusion (Submit-Only tier)
MANAGE_TODOS_SCHEMA = {
    "type": "function",
    "function": {
        "name": "manage_todos",
        "description": "Create and manage a task list to track the progress of your investigation. Use PROACTIVELY when the question requires 3+ distinct search steps. Mark as in_progress BEFORE starting each step, and completed IMMEDIATELY after finishing. Keep ONE task in_progress at a time. Remove irrelevant tasks. Do NOT use for trivial 1-2 step questions.",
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
                                "description": "Imperative description of the task (e.g.: 'Search for the termination clause in the contract')",
                            },
                            "status": {
                                "type": "string",
                                "enum": ["pending", "in_progress", "completed"],
                                "description": "Current state of the task",
                            },
                        },
                        "required": ["content", "status"],
                    },
                    "description": "The COMPLETE, updated task list (atomic replacement — send all of them, not just the changed ones)",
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
            "Fetches content from a public internet URL and returns it as markdown text. "
            "Use ONLY when the internal documents do not have the necessary information. "
            "Results are marked as FONTE EXTERNA and do NOT generate [E0] citations."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "url": {
                    "type": "string",
                    "description": "Full URL to fetch (e.g.: https://example.com/page)",
                },
                "extraction_focus": {
                    "type": "string",
                    "description": "Optional: specific topic to focus on when extracting the content.",
                },
            },
            "required": ["url"],
        },
    },
}
