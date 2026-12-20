# Handoff

Updated: 2026-12-20

`docs/02-product.md`, `docs/03-architecture.md`, `docs/06-ai-architecture.md`, and `docs/07-code-architecture.md` describe this branch, including uncommitted report chat. `main` and the live image do not have that chat yet. A push to `main` deploys the website unless the commit message contains `[skip ci]`. That workflow updates `ca-fin-docs-rag-worker`, then `ca-fin-docs-rag`. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes.

From the repo root in PowerShell, `uv` is at `C:\Users\Eerik\.local\bin` and is not on `PATH` until prepended. Python is not on `PATH`. Before `uv run`, set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to the absolute path `E:\projektit\fin-docs-rag\.venv\Lib\site-packages\certifi\cacert.pem`. A relative `.venv\...` path made Azure CLI miss the CA bundle. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell to make a test run.

## Current job

Report chat is on this branch, uncommitted. A signed-in person opens a finished report and can ask multi-turn questions about that report. Answers come from the stored report when the cell is stated, otherwise from that document’s PDF. Follow-ups are rewritten into standalone questions. Field mapping uses the latest question when that question names exactly one field. The thread stays in the browser and clears when the modal closes. Scaling stays out of this change.

The plan is `docs/report-questions.md`. The leftover questions from the first plan draft are decided there. The Fixes in that file are in the uncommitted code. Do not create `docs/open-questions.md`.

The signed-in browser pass on a finished report is done. Send stayed usable after a report refresh, and HTTP 401 closed the report modal and showed “Sign in again to ask about this report.” Live eval, commit, push, and deploy are still open.

## Progress

Branch `feature/report-questions` is still at `f6fb610`, the same commit as `main`. Nothing from this job is committed. The live image is unchanged.

Done on this branch, uncommitted:

- `POST /documents/{id}/chat` for the signed-in owner. Another user, a shelf id, a deleted document, or no readable stored report is 404. A missing sibling report is skipped. A blob-store outage is 503. Chat has its own in-process cap of 20 per 10 minutes, counted only after those reads. Public `/ask` keeps its own cap.
- Rewrite, Python advice, `out_of_context`, stated-report answer, then the existing document ask path. Field mapping uses the latest question when that question names exactly one field. If the report ISIN cell is empty, an ISIN in the document name is this document.
- Report modal chat in `frontend/src/DocumentPanel.jsx`. Chat shows only when `document.report` exists. A newer report clears the thread and leaves Send usable. HTTP 401 closes the report modal, keeps document details open, and shows “Sign in again to ask about this report.”
- Preview cards are gone. An empty signed-in board stays empty. `frontend/src/previewDocuments.js` is deleted.
- Fake tests and `eval/report_chat/golden.json`. Last full run: `uv run pytest` → 289 passed, 3 skipped.
- Numbered docs, README TypeScript badge, and README scaling notes. `docs/rationale.md` and `docs/rationale-fi.md` were edited on disk; both files are gitignored.
- `prompts/rewrite_v1.md` tells the model to keep the field named in the latest question and not to copy a number, quote, or other field from an earlier answer.
- `frontend/` was rebuilt after the UI Fixes.

Earlier signed-in browser checks, 2026-12-20, local `http://localhost:8000`, account `flrepds@gmail.com`, used `FI0008810866.pdf` and `FI0008804687.pdf`. Those checks covered a stated report answer, a field click, a nested scenario cell, an out-of-context ISIN, a `not_stated` field, advice, close during a wait, Escape, Back to overview, chat hidden before a report exists, and a follow-up after the rewrite prompt change. They ran before the Fixes.

The later signed-in browser pass, 2026-12-20, local `http://localhost:8000`, account `flrepds@gmail.com`, used the finished `FI0008810866.pdf` already on the board. uvicorn had been restarted on `127.0.0.1:8000` with the Python after the Fixes. A stated ongoing-cost question answered from the report. Re-analysis of that document produced a newer stored report while the modal stayed open: the thread cleared, the page said “The report was updated.”, Send became usable again, and a later ongoing-cost question answered from the report. A chat call without a bearer token returned HTTP 401, closed the report modal, kept document details open, and showed “Sign in again to ask about this report.” The board still has `FI0008810866.pdf` and `FI0008804687.pdf`.

Not done:

- Live eval for the new golden file. Fake eval is in pytest. There is no live report-chat runner, so `.github/workflows/eval.yml` was not extended.
- Commit, push, or deploy. Do not update Now until the live image or live behavior changes.

Local server: uvicorn is running on `127.0.0.1:8000` without reload, started with absolute `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` paths. A relative `.venv\...` path made Azure CLI miss the CA bundle and left a new upload at “Processing did not start.” Rebuild the page with `npm run build` in `frontend/` after a UI change. `frontend/dist` is what FastAPI serves.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Website image: `ghcr.io/eelitt/fin-docs-rag-api:83d336012f2b7db1227587c08d507b07392d47ff`

The live app uses Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker is `ca-fin-docs-rag-worker`, minimum replicas 0, still on `ghcr.io/eelitt/fin-docs-rag-api:bb186267112b12c092b780ec06a35d7b0400695b` until the next push. The Free search service `srch-fin-docs-rag` stays for the return. `infra/upload.bicep` is not wired into `main.bicep`.

Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point `ca-fin-docs-rag` back at the Free search service, and re-ingest the shelf. Private uploads end with that removal. Retail USD, Sweden Central: Basic search is about $74 a month. Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4). Service Bus Basic is $0.05 per million operations and has no monthly base fee. The same list is the comment at the top of `infra/upload.bicep`.

The shelf on Basic is 403 chunks. The workflow `AZURE_SEARCH_ENDPOINT` and `AZURE_SEARCH_API_KEY` secrets point at `srch-fin-docs-rag-basic`. External ID tenant `findocsrag` is in `rg-fin-docs-rag`. Sign-up is email and password. SMS is off. `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are set on `ca-fin-docs-rag` and are not set on the worker. The admin evaluation page is on the website image.
