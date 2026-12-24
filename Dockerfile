FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

WORKDIR /app

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PYTHONUNBUFFERED=1 \
    RELOAD=false

# Install third-party dependencies first for optimal Docker layer caching
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

# Copy application package, static chrome, and content bundles
COPY . .
RUN uv sync --frozen --no-dev

EXPOSE 8080

CMD [".venv/bin/python", "main.py"]
