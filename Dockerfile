FROM node:22-bookworm-slim AS demo
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/
RUN npm ci --prefix frontend
COPY frontend frontend
RUN npm run build --prefix frontend

FROM ghcr.io/astral-sh/uv:python3.12-trixie-slim

RUN apt-get update \
 && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY prompts prompts
COPY --from=demo /src/frontend/dist frontend/dist
ENV PYTHONPATH=/app/src
ENV PATH="/app/.venv/bin:$PATH"
ENV HOME=/tmp
EXPOSE 8000
USER nobody
CMD ["uvicorn", "fin_docs_rag.http.serve:app", "--host", "0.0.0.0", "--port", "8000"]
