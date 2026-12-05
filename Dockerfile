FROM ghcr.io/astral-sh/uv:0.9.21 AS uv

FROM python:3.12-slim-bookworm AS api-build
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY README.md ./
COPY src/pathyderm ./src/pathyderm
RUN uv sync --locked --no-dev

FROM node:22-bookworm-slim AS web-build
WORKDIR /web
COPY src/pathyderm/ui/package.json src/pathyderm/ui/package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY src/pathyderm/ui ./
ENV REACT_APP_API_URL=/backend
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine AS web
COPY deploy/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=web-build /web/build /usr/share/nginx/html
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
    CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]

FROM python:3.12-slim-bookworm AS api
RUN apt-get update \
    && apt-get install -y --no-install-recommends git libgl1 libglib2.0-0 poppler-utils \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 pathyderm \
    && useradd --uid 10001 --gid pathyderm --create-home pathyderm \
    && install -d -o pathyderm -g pathyderm /app/data /app/uploads /app/logs
WORKDIR /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY --from=api-build /app/.venv /app/.venv
COPY --from=api-build /app/src /app/src
COPY db ./db
COPY --chmod=755 deploy/api-entrypoint.sh /usr/local/bin/api-entrypoint
USER pathyderm
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=60s --retries=6 \
    CMD ["python", "-c", "from urllib.request import urlopen; urlopen('http://127.0.0.1:8000/', timeout=4).close()"]
ENTRYPOINT ["api-entrypoint"]
CMD ["uvicorn", "pathyderm.main:app", "--host", "0.0.0.0", "--port", "8000"]
