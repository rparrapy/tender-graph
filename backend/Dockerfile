FROM ghcr.io/astral-sh/uv:0.12.9-python3.13-bookworm-slim

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy DO_NOT_TRACK=1 PYDANTIC_AI_NO_BANNER=1
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src ./src
RUN uv sync --frozen --no-dev

# The database and sessions live in the mounted data directory, not in the image.
ENV DATA_DIR=/app/data RELATE_DB_PATH=/app/data/demo/tendergraph.rl
EXPOSE 8000
CMD ["uv", "run", "--no-sync", "uvicorn", "tendergraph.main:app", "--host", "0.0.0.0", "--port", "8000"]
