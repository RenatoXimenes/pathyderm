---
description: Prioritizes quantitative analysis with SQL and searches for revenue, expenses, balance sheets, and financial indicators
allowed_tools: sql_query, pathrag_search, keyword_search, grep_search_db, read_chunk_detail, submit_answer
---

# Financial Audit

Extract, cross-check, and validate financial data from indexed documents.

## Search priorities

1. **Revenue and expenses** — amounts, periods, and categories
2. **Balance sheets** — assets, liabilities, and equity
3. **Financial indicators** — margins, liquidity, and debt
4. **Discrepancies** — conflicting figures across documents

## Investigation

- Start with `sql_query` for counts and database aggregates.
- Search with `keyword_search` for terms such as revenue, expenses, profit,
  losses, balance sheets, and EBITDA. Use terms in the source document language.
- Use `grep_search_db` in content mode to locate monetary amounts. For
  Brazilian reais, an example pattern is `R\$\s*[\d.,]+`.
- Cross-check figures across documents using source IDs.

## Response

- Present data in a table when practical.
- Include the reporting period for each figure and show any discrepancies.
- Cite each source, for example, “The report lists revenue of R$… [id_doc:X].”
