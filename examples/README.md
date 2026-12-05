# Examples

A minimal, self-contained example using fictional sample documents about
"Acme Corporation" — no real people or documents.

- `sample_docs/` — three short Markdown files describing Acme's departments,
  people, and projects, with enough cross-references for multi-hop questions.
- `quickstart.py` — registers a demo user, uploads the sample docs, and asks
  "Who does the lead of Project Atlas report to?" (answer: Ana Souza, via
  Elena Rocha). The response includes citations and the graph path used.

Start the app using the [getting-started guide](../docs/getting-started.md).
Register and configure the account's chat and embedding providers in the UI
before running the script. Set `PATHYDERM_DEMO_USER` and `PATHYDERM_DEMO_PASSWORD`
in your shell to use that account. The script defaults to the `demo` account
with the local example password `demo-password`.

From the repository root, run:

```bash
uv run --locked --extra dev python examples/quickstart.py
```
