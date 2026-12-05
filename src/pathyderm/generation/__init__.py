"""
Pathyderm — generation
=======================

Response generation layer. Flat structure until there is volume.

Components (each in your .py):
- answer:             rag_response (caminho simples)
- synthesis: extractive synthesizer (ex-focused_qa_engine, decomposed into PR A)
- streaming:          stream_rag_response (entrypoint principal)
- citations_validator: valida [E0]/[E1] vs evidence pack (ex-citefix_pipeline)
- prompts:            SYS_* templates
- agent_runner: agent loop (fused with generation; old orchestrator/)
- agent_planner: decision LLM within the agent loop

`pathrag.core.engine.{query,orchestrator}` migration happens in PR 8.
"""
