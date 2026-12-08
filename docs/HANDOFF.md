# Handoff

Updated: 2026-12-08

`docs/02-product.md`, `docs/03-architecture.md`, `docs/06-ai-architecture.md`, and `docs/07-code-architecture.md` describe this branch. `docs/before-main.md` is the deploy gate. Do not push this branch to `main` until that file is done and the human asks. A push to `main` deploys unless the commit message contains `[skip ci]`. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes. Mockups in `docs/prep-board/` are not in git.

Branch `feature/agentic-document-process`. From the repo root in PowerShell, `uv` is at `C:\Users\Eerik\.local\bin` and is not on `PATH` until prepended. Python is not on `PATH`. Before `uv run`, set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to `.venv\Lib\site-packages\certifi\cacert.pem`. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell to make a test run.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Image: `ghcr.io/eelitt/fin-docs-rag-api:778927cc5eba48c3643f8f72c13f6da67a864736`

The live app uses Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker is `ca-fin-docs-rag-worker`, minimum replicas 0, image `ghcr.io/eelitt/fin-docs-rag-api:e3efde8f3220d0f5ea7cc9dbaf020669d00be696`. The Free search service `srch-fin-docs-rag` is still there for the return. `infra/upload.bicep` is not wired into `main.bicep`.

Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point `ca-fin-docs-rag` back at the Free search service, and re-ingest the shelf. Private uploads end with that removal. Retail USD, Sweden Central: Basic search is about $74 a month. Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4). Service Bus Basic is $0.05 per million operations and has no monthly base fee. The same list is the comment at the top of `infra/upload.bicep`.

The shelf on Basic is 403 chunks. The workflow `AZURE_SEARCH_ENDPOINT` and `AZURE_SEARCH_API_KEY` secrets point at `srch-fin-docs-rag-basic`. External ID tenant `findocsrag` is in `rg-fin-docs-rag`. Sign-up is email and password. SMS is off. The admin evaluation page is in this tree and is not on the live image.
