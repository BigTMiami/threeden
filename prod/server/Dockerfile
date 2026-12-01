# The API's image, in two stages:
#   dev   local work and CI (compose.yaml): pytest and Ruff included, and
#         compose mounts the source folder over /srv/server and adds --reload
#   prod  the servers (compose.prod.yaml): no dev packages, the code and the
#         shared files baked in, several workers

FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.10.9 /uv /usr/local/bin/uv
WORKDIR /srv/server
# The virtualenv lives outside /srv/server, because compose mounts the
# source folder over /srv/server in development and would hide a .venv inside it.
# No .pyc files written while running: in development the source folder is the Mac's.
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
RUN useradd --create-home app


FROM base AS dev
RUN uv sync --frozen --no-install-project
COPY . .
USER app
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]


FROM base AS prod
# Compiled once here, since the app user can't write .pyc files at run time.
RUN UV_COMPILE_BYTECODE=1 uv sync --frozen --no-install-project --no-dev
COPY . .
# version.json and permissions.json, from compose.prod.yaml's `shared` build
# context (prod/shared/). The code finds them at /srv/shared.
COPY --from=shared version.json permissions.json /srv/shared/
# No tests, and no demo data (seed/ only runs with APP_ENV=development anyway).
RUN rm -rf tests seed && python -m compileall -q app migrations
USER app
# Uvicorn reads WEB_CONCURRENCY as its number of workers. Each worker keeps
# its own rate-limit counts (app/core/ratelimit.py), so with 2 a visitor
# may get up to twice the limits.
ENV WEB_CONCURRENCY=2
# Proxy headers: trust Caddy's X-Forwarded-For (FORWARDED_ALLOW_IPS, set in
# compose.prod.yaml), so rate limits see each visitor's address.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
