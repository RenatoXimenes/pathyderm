---
description: Summarizes the most relevant workspace documents for an executive audience
allowed_tools: pathrag_search, read_document, read_chunk_detail, list_documents, distill_context, submit_answer
---

# Executive Summary

Produce a concise, actionable summary of relevant workspace documents.

## Investigation

1. Use `list_documents` to identify the available documents.
2. Search with `pathrag_search` using the user's question.
3. Read the three to five most relevant documents with `read_document`.
4. Use `distill_context` to summarize long passages.

## Response

Keep the main summary under 500 words. Use these sections as appropriate:

- **Context** — what the documents cover
- **Key findings** — three to five main findings
- **Recommendations** — suggested actions when applicable
- **Sources** — documents consulted, with IDs

Use plain language and cite each factual statement using `[id_doc:X]`.
