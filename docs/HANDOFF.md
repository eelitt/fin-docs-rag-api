# Handoff

Updated: 2026-11-29

A cited fact sheet over a fixed public shelf of fund documents, plus a follow-up that cites a passage or refuses. One Container App serves the page and the API. The module map is `07-code-architecture.md`.

## Now

Public URL: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`.

The running image is `ghcr.io/eelitt/fin-docs-rag-api:e979dea776fc8e3f1823fa86c61cd78816066934`. That image does not contain `grade_v2` or `answer_v2`.

The index, rebuilt 2026-11-27, has 403 chunks. The sheet has 22 rows. Ongoing cost, risk indicator, and holding period are stated on every row.

Eval, 2026-11-29 07:36 UTC, MLflow run `bd4f662e991449caa9a9578896cde8d6`: routing 28 of 29, retrieval 10 of 10, grading 9 of 9, answering 26 of 29. The routing miss is `advice-phoebus-retirement` (`low`, expected `high`).

A push to `main` deploys the container app unless the commit message contains `[skip ci]`.

## Run

From the repo root, in PowerShell. `&&` is not available. `uv` is at `C:\Users\Eerik\.local\bin` and is not on `PATH` until you prepend it. Python is not on `PATH`.

This machine sets `REQUESTS_CA_BUNDLE` to a missing certificate file. Before `uv run`, set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to `.venv\Lib\site-packages\certifi\cacert.pem`.

```
uv run pytest
uv run python scripts/download_sources.py
uv run ingest index
uv run ingest search
uv run ingest sheet
uv run ingest query "Hallinnolliset maksut ja muut hallinto- tai toimintakulut 0,30 %"
```

`uv run ingest index` uploads PDFs, embeds, writes the index, and calls the model to rewrite the sheet. `uv run ingest search` embeds and uploads only. `uv run ingest sheet` rewrites ongoing cost, risk indicator, and holding period from the local KIDs and does not call a model. After any `ingest index`, run `ingest sheet`.

`ingest` loads `.env`. `pytest` does not. The integration test runs only when `AZURE_SEARCH_API_KEY` is already in the environment.

The chat deployment is `gpt-4.1-mini`, Global Standard. `gpt-4-1-mini` is not a live deployment. Endpoints stay in `.env`. Resource names are in `infra/` and `03-architecture.md`.
