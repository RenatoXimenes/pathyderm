# Pathyderm

[![CI](https://github.com/RenatoXimenes/pathyderm/actions/workflows/ci.yml/badge.svg)](https://github.com/RenatoXimenes/pathyderm/actions/workflows/ci.yml)
[![Licença Apache 2.0](https://img.shields.io/badge/licen%C3%A7a-Apache%202.0-blue)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](pyproject.toml)

[English README](README.md) · [Primeiros passos em português](docs/getting-started.pt-BR.md)

Pathyderm é uma aplicação de código aberto que usa geração aumentada por
recuperação (RAG) para responder a perguntas sobre coleções de documentos.
Seu modo PathRAG usa caminhos em um grafo de conhecimento para conectar
evidências que podem estar em documentos diferentes. Uma pergunta como
“Quem gerencia a pessoa que lidera o Projeto Atlas?” pode exigir uma fonte
para identificar quem lidera o projeto e outra para identificar sua chefia.

O Pathyderm lê e divide documentos em trechos, armazena vetores e dados do
grafo no PostgreSQL e reúne evidências para que um modelo de linguagem
formule uma resposta. Dependendo do fluxo, a recuperação pode combinar
caminhos no grafo, similaridade de vetores e busca lexical. As respostas
podem incluir citações que abrem os trechos originais na interface.
As ferramentas públicas de avaliação permitem medir a qualidade da
recuperação e das respostas com uma configuração registrada. O projeto
está em acesso antecipado. [Referências de pesquisa](docs/references.md) ·
[Guia de avaliação](benchmark/README.md)

## Início rápido

Instale o Docker com o plugin Compose. Em um terminal:

~~~bash
git clone https://github.com/RenatoXimenes/pathyderm.git
cd pathyderm
cp .env.example .env
docker compose up
~~~

| Endereço | Finalidade |
|---|---|
| [http://localhost:3000](http://localhost:3000) | Interface web e cadastro de conta local |
| [http://localhost:8000/docs](http://localhost:8000/docs) | Referência interativa da API |
| [http://localhost:8000/](http://localhost:8000/) | Verificação de disponibilidade da API |

O Compose inicia o PostgreSQL com pgvector e aguarda o banco aceitar
conexões. O contêiner da API aplica as migrações do Alembic, e o servidor
web entrega a interface React compilada. Os serviços ficam disponíveis
na interface de loopback, e volumes nomeados guardam os dados do banco e
os arquivos enviados. As credenciais de exemplo são para desenvolvimento local.

É possível criar uma conta e entrar sem credenciais de provedores.
Para processar documentos e fazer perguntas, abra as
[configurações da conta](http://localhost:3000/settings) e escolha
um modelo de conversa e um modelo de vetorização com as credenciais dos
provedores. Por exemplo, use OpenAI com `gpt-4o-mini` e
`text-embedding-3-small`. Para testar, envie os arquivos de
[examples/sample_docs](examples/sample_docs), aguarde o processamento e
pergunte “A quem se reporta a pessoa que lidera o Projeto Atlas?”

Execute `docker compose down` para parar os serviços e conservar os volumes.

## Recursos

- **Recuperação baseada em caminhos (PathRAG)** sobre um grafo de
  conhecimento, combinada com busca vetorial e lexical — a evidência pode
  vir de vários documentos.
- **Respostas com citações**: documento, página e linha, abrindo o trecho
  da fonte na interface.
- **Templates de prompt com variáveis** que geram relatórios estruturados
  a partir dos seus documentos.
- **Dispatcher multi-provedor de LLM** (OpenAI, Gemini, DeepSeek,
  OpenRouter) com auditoria por chamada.
- **Docker primeiro**: um único Compose sobe UI, API e
  PostgreSQL/pgvector com migrações aplicadas na inicialização.

## Arquitetura

~~~mermaid
flowchart LR
    Browser[Navegador] --> Web[Interface React e Nginx]
    Web -->|Proxy da API| API[FastAPI]
    API --> Ingest[Leitura e ingestão de documentos]
    Ingest --> DB[(PostgreSQL e pgvector)]
    API --> Retrieve[Busca em grafo, vetorial e lexical]
    DB --> Retrieve
    Retrieve --> Generate[Síntese de respostas e citações]
    Generate --> API
    Ingest --> LLM[Provedores de modelos de linguagem e vetorização]
    Generate --> LLM
~~~

Os pacotes de API, ingestão, recuperação, geração e banco ficam em
`src/pathyderm/`. O Alembic gerencia as alterações de esquema e o
componente de despacho registra metadados de auditoria de cada chamada
ao modelo. [Guia de arquitetura](docs/architecture.md)

## Documentação

- [Primeiros passos](docs/getting-started.pt-BR.md) — Docker e código-fonte
- [Configuração](docs/configuration.md) — ambiente, autenticação, provedores
- [API](docs/api.md) — rotas, tokens, streaming
- [Arquitetura](docs/architecture.md) — pacotes, fluxos, decisões
- [Desenvolvimento](docs/development.md) — testes e convenções
- [Operações](docs/operations.md) — migrações, backup, implantação
- [Benchmarks](benchmark/README.md) · [Referências](docs/references.md)
- Exemplo programático: [examples/](examples/)

## Contribuição

Comece pelo [guia de contribuição](CONTRIBUTING.md). Rode `make test` para
a suíte unitária.

## Créditos

O Pathyderm se baseia no **PathRAG**, de Chen et al. (2025), da
Beijing University of Posts and Telecommunications. O Pathyderm
implementa a recuperação baseada em caminhos do PathRAG sobre um
grafo de conhecimento — seguindo caminhos relacionais entre entidades
com poda baseada em fluxo — e adiciona a camada de aplicação ao
redor: ingestão de documentos, armazenamento do grafo com evidências
no PostgreSQL/pgvector, respostas com citações de
documento/página/linha e relatórios a partir de templates de prompt
com variáveis.

- Artigo: [PathRAG: Pruning Graph-based Retrieval Augmented Generation
  with Relational Paths](https://arxiv.org/abs/2502.14902) — Boyu Chen,
  Zirui Guo, Zidan Yang, Yuluo Chen, Junze Chen, Zhenghao Liu,
  Chuan Shi, Cheng Yang (2025)
- Código upstream: [BUPT-GAMMA/PathRAG](https://github.com/BUPT-GAMMA/PathRAG)

Se você usar o Pathyderm, cite o artigo original do PathRAG:

```bibtex
@article{chen2025pathrag,
  title   = {PathRAG: Pruning Graph-based Retrieval Augmented Generation with Relational Paths},
  author  = {Chen, Boyu and Guo, Zirui and Yang, Zidan and Chen, Yuluo and Chen, Junze and Liu, Zhenghao and Shi, Chuan and Yang, Cheng},
  journal = {arXiv preprint arXiv:2502.14902},
  year    = {2025},
  url     = {https://arxiv.org/abs/2502.14902}
}
```

O Pathyderm é uma implementação independente e não é afiliado aos
autores do artigo. Veja [docs/references.md](docs/references.md) para
a lista completa de referências nas quais este projeto se baseia.

## Licença

Apache License 2.0. [Texto da licença](LICENSE)
