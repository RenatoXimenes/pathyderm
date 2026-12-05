# Primeiros passos

[English getting-started guide](getting-started.md) ·
[README em português](../README.pt-BR.md) ·
[Página inicial da documentação](README.md)

## Iniciar com Docker Compose

Você precisa de Git, Docker e o plugin Docker Compose. Em um terminal:

~~~bash
git clone https://github.com/RenatoXimenes/pathyderm.git
cd pathyderm
cp .env.example .env
docker compose up
~~~

Na primeira execução, o Compose compila as imagens da API e da interface.
Quando o PostgreSQL estiver pronto, o contêiner da API executa
`alembic -c db/alembic.ini upgrade head` e inicia o Uvicorn. Em seguida, o
Compose inicia o servidor web.

1. Abra a [interface web](http://localhost:3000) e crie uma conta local.
2. Abra as [configurações da conta](http://localhost:3000/settings) e configure
   um modelo de conversa, um modelo de vetorização e as credenciais dos
   provedores. Por exemplo, selecione OpenAI com `gpt-4o-mini` para conversa
   e `text-embedding-3-small` para vetorização. As credenciais de banco e
   assinatura do arquivo de exemplo servem para desenvolvimento local.
3. Envie os [documentos de exemplo](../examples/sample_docs/). Após o
   processamento, pergunte “A quem se reporta a pessoa que lidera o Projeto
   Atlas?” Os documentos identificam Elena Rocha como líder da equipe e
   Ana Souza como sua gerente.

Abra a [referência interativa da API](http://localhost:8000/docs) para
explorar as rotas. Use `docker compose ps` para consultar o estado dos
serviços e `docker compose logs app` para ver a saída das migrações e da
inicialização. Abra a [raiz da API](http://localhost:8000/) para verificar sua disponibilidade.

Execute `docker compose down` para parar os serviços e conservar os arquivos
enviados e o conteúdo do banco. Se uma porta estiver ocupada, ajuste
`UI_PORT`, `API_PORT` ou `POSTGRES_PORT` em `.env` e use o novo endereço.
Se mudar a porta do banco e executar ferramentas na máquina local,
atualize também `DATABASE_URL`.

## Executar a API e a interface a partir do código-fonte

Instale Python 3.12 ou superior, uv, Make e Node.js 22 com npm. Se a pilha
completa do Compose estiver ativa, pare os serviços para liberar as portas
da interface e da API. Na raiz do repositório, copie `.env.example` para
`.env` se esse arquivo ainda não existir.

~~~bash
uv sync --locked
make db-init
make start-api
~~~

`make db-init` inicia somente o PostgreSQL e aplica as migrações com o
`DATABASE_URL` da máquina local. O arquivo de exemplo aponta para
`localhost:55432`. Para usar um servidor PostgreSQL existente com pgvector,
configure `DATABASE_URL` e execute `make db-upgrade`.

Em um segundo terminal, a partir da raiz do repositório:

~~~bash
cd src/pathyderm/ui
npm ci --legacy-peer-deps
npm start
~~~

A interface de desenvolvimento abre em [http://localhost:3000](http://localhost:3000).
Defina `REACT_APP_API_URL` antes de executar `npm start` para usar outro
endereço da API.

## Próximos passos

- [Configuração](configuration.md)
- [API](api.md)
- [Arquitetura](architecture.md)
- [Desenvolvimento e testes](development.md)
- [Exemplo em Python](../examples/)
