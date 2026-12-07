# Pathyderm

[![CI](https://github.com/RenatoXimenes/pathyderm/actions/workflows/ci.yml/badge.svg)](https://github.com/RenatoXimenes/pathyderm/actions/workflows/ci.yml)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)
[![Docker Compose](https://img.shields.io/badge/docker%20compose-up-2496ED)](docker-compose.yml)

[![Pathyderm demo — PathRAG follows a graph path across documents to answer with citations](assets/demo/pathyderm-demo-preview.gif)](assets/demo/pathyderm-demo-v7.mp4)

[README em português](README.pt-BR.md) · [Primeiros passos em português](docs/getting-started.pt-BR.md)

Pathyderm is an open-source retrieval-augmented generation (RAG) application
for asking questions about document collections. Its PathRAG retrieval mode
uses paths through a knowledge graph to connect evidence that may be split
across documents. A question such as “Who manages the lead of Project Atlas?”
can require one source to identify the project lead and another to establish
who manages that person.

Pathyderm parses and chunks documents, stores embeddings and graph data in
PostgreSQL, and retrieves evidence for an LLM to synthesize. Depending on the
pipeline, retrieval can combine graph paths, vector similarity, and lexical
search. Answers can include citations that open the source excerpts in the UI.
The public benchmark harness lets you evaluate retrieval and answer quality
with a recorded configuration. The project is in early access. [Research
references](docs/references.md) · [Benchmark guide](benchmark/README.md)

## Demo

A 3-minute silent walkthrough of Pathyderm: upload the sample documents, ask a
question that spans multiple sources, and review the cited answer.

[▶ Watch the demo video (MP4, 29 MB)](assets/demo/pathyderm-demo-v7.mp4)

## Quickstart

Install Docker with the Compose plugin. From a terminal:

~~~bash
git clone https://github.com/RenatoXimenes/pathyderm.git
cd pathyderm
cp .env.example .env
docker compose up
~~~

| Open | Purpose |
|---|---|
| [http://localhost:3000](http://localhost:3000) | Web UI and local account registration |
| [http://localhost:8000/docs](http://localhost:8000/docs) | Interactive API reference |
| [http://localhost:8000/](http://localhost:8000/) | API availability check |

Compose starts PostgreSQL with pgvector, waits for it to accept connections,
applies Alembic migrations in the API container, and serves the built React UI.
It publishes the services on loopback and stores database data and uploads in
named volumes. The example credentials are local development placeholders.

You can register and sign in without any provider credentials. To process
documents and ask questions, open [account settings](http://localhost:3000/settings)
and configure a chat model and an embedding model with their provider
credentials. For example, use OpenAI with `gpt-4o-mini` and `text-embedding-3-small`.
For a first question, upload the files in
[examples/sample_docs](examples/sample_docs), wait for them to finish
processing, and ask “Who does the lead of Project Atlas report to?”

To stop the stack and retain its volumes, run `docker compose down`.

## Features

- **Path-based retrieval (PathRAG)** over a knowledge graph, combined with
  vector and lexical search — evidence can span multiple documents.
- **Cited answers**: citations carry document, page, and line references
  and open the source excerpt in the UI.
- **Prompt templates with variables** that generate structured reports
  from your documents.
- **Multi-provider LLM dispatcher** (OpenAI, Gemini, DeepSeek, OpenRouter)
  with per-call audit metadata.
- **Docker-first**: one Compose file brings up UI, API, and
  PostgreSQL/pgvector with migrations applied on startup.

## Architecture

~~~mermaid
flowchart LR
    Browser[Browser] --> Web[React UI and Nginx]
    Web -->|API proxy| API[FastAPI]
    API --> Ingest[Document parsing and ingestion]
    Ingest --> DB[(PostgreSQL and pgvector)]
    API --> Retrieve[Graph, vector, and lexical retrieval]
    DB --> Retrieve
    Retrieve --> Generate[Answer synthesis and citations]
    Generate --> API
    Ingest --> LLM[LLM and embedding providers]
    Generate --> LLM
~~~

The API, ingestion, retrieval, generation, and database packages live under
`src/pathyderm/`. Alembic owns schema changes and the LLM dispatcher records
call-level audit metadata. [Architecture guide](docs/architecture.md)

## Documentation

- [Getting started](docs/getting-started.md) — Docker and source setup
- [Configuration](docs/configuration.md) — environment, auth, providers
- [API](docs/api.md) — route groups, tokens, streaming
- [Architecture](docs/architecture.md) — packages, flows, decisions
- [Development](docs/development.md) — tests and conventions
- [Operations](docs/operations.md) — migrations, backup, deployment
- [Benchmarks](benchmark/README.md) · [References](docs/references.md)
- Scripted example: [examples/](examples/)

## Contributing

Start with the [contribution guide](CONTRIBUTING.md). Run `make test` for
the unit suite.

## Credits

Pathyderm builds on **PathRAG** by Chen et al. (2025), from Beijing
University of Posts and Telecommunications. Pathyderm implements
PathRAG's path-based retrieval over a knowledge graph — following
relational paths between entities with flow-based pruning — and adds
the application layer around it: document ingestion, evidence-linked
graph storage in PostgreSQL/pgvector, answers with document/page/line
citations, and prompt-template reports with variables.

- Paper: [PathRAG: Pruning Graph-based Retrieval Augmented Generation
  with Relational Paths](https://arxiv.org/abs/2502.14902) — Boyu Chen,
  Zirui Guo, Zidan Yang, Yuluo Chen, Junze Chen, Zhenghao Liu,
  Chuan Shi, Cheng Yang (2025)
- Upstream code: [BUPT-GAMMA/PathRAG](https://github.com/BUPT-GAMMA/PathRAG)

If you use Pathyderm, please cite the original PathRAG paper:

```bibtex
@article{chen2025pathrag,
  title   = {PathRAG: Pruning Graph-based Retrieval Augmented Generation with Relational Paths},
  author  = {Chen, Boyu and Guo, Zirui and Yang, Zidan and Chen, Yuluo and Chen, Junze and Liu, Zhenghao and Shi, Chuan and Yang, Cheng},
  journal = {arXiv preprint arXiv:2502.14902},
  year    = {2025},
  url     = {https://arxiv.org/abs/2502.14902}
}
```

Pathyderm is an independent project, not affiliated with
the paper's authors. See [docs/references.md](docs/references.md) for
the full list of references this project draws on.

## License

Apache License 2.0. [License text](LICENSE)
