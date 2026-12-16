# The model is part of the image: the server needs no network to embed.
FROM python:3.12-slim AS model
COPY scripts/download_model.py /
RUN python /download_model.py /model

FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.12.5 /uv /usr/local/bin/uv

WORKDIR /app
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN useradd --create-home --uid 10001 app && mkdir -p /app/logs && chown app:app /app/logs

# Dependencies first, so a source change does not reinstall them.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY --from=model /model ./models/bge-small-en-v1.5

COPY seeds ./seeds
COPY src ./src
RUN uv sync --frozen --no-dev --no-editable

USER app
CMD ["sleep", "infinity"]
