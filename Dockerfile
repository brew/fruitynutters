FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

WORKDIR /app

# Install deps first, in their own layer, from the lockfile. psycopg2-binary
# ships wheels so no libpq-dev / build toolchain is needed.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY webapps /app
COPY www /www

RUN mkdir -p /app/logs
COPY docker-entrypoint.sh /app/

EXPOSE 8000

ENTRYPOINT ["./docker-entrypoint.sh"]
