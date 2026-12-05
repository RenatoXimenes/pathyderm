# Getting started

[Primeiros passos em português](getting-started.pt-BR.md)

## Start with Docker Compose

You need Git, Docker, and the Docker Compose plugin. From a terminal:

~~~bash
git clone https://github.com/RenatoXimenes/pathyderm.git
cd pathyderm
cp .env.example .env
docker compose up
~~~

The first start builds the API and web images. Once PostgreSQL is healthy,
the API entrypoint runs `alembic -c db/alembic.ini upgrade head` and launches
Uvicorn. Compose then starts the web server.

1. Open [the web UI](http://localhost:3000) and register a local account.
2. Open [account settings](http://localhost:3000/settings) and configure a chat
   model, an embedding model, and provider credentials. For example, select
   OpenAI with `gpt-4o-mini` for chat and `text-embedding-3-small` for embeddings.
   The example database and signing credentials are for local development.
3. Upload the [sample documents](../examples/sample_docs/). When processing
   completes, ask “Who does the lead of Project Atlas report to?” The sample
   documents identify Elena Rocha as the lead and Ana Souza as her manager.

Open the [interactive API](http://localhost:8000/docs) to explore routes.
Run `docker compose ps` to check service status and
`docker compose logs app` to inspect migration and startup output.
Open the [API root](http://localhost:8000/) to check availability.

Run `docker compose down` to stop the stack and keep uploaded files and
database contents. If a port is in use, set `UI_PORT`, `API_PORT`, or
`POSTGRES_PORT` in `.env` and adjust the URL you use. If you change the
database port and run host tools, update `DATABASE_URL` to match.

## Run the API and frontend from source

Install Python 3.12+, uv, Make, and Node.js 22 with npm. If the full Compose
stack is running, stop it first to free the web and API ports. From the
repository root, copy the environment file if you have yet to create `.env`.

~~~bash
uv sync --locked
make db-init
make start-api
~~~

`make db-init` starts only PostgreSQL and applies migrations using the host
`DATABASE_URL`. The example points to `localhost:55432`. For an existing
PostgreSQL server with pgvector available, configure `DATABASE_URL` and use
`make db-upgrade`.

In a second terminal, from the repository root:

~~~bash
cd src/pathyderm/ui
npm ci --legacy-peer-deps
npm start
~~~

The development UI opens at [http://localhost:3000](http://localhost:3000).
Set `REACT_APP_API_URL` before `npm start` to use a different backend URL.

## Next steps

- [Configuration](configuration.md)
- [API](api.md)
- [Architecture](architecture.md)
- [Development and tests](development.md)
- [Scripted example](../examples/)
