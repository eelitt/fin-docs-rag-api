# Handoff

Updated: 2026-12-01

A cited fact sheet over a fixed public shelf of fund documents, plus a follow-up that cites a passage or refuses. One Container App serves the page and the API. The module map is `07-code-architecture.md`.

These files describe the running system. The next system is `docs/prep-board/proposal.md`, and the stage procedure is `docs/prep-board/implementation.md`. Do not edit these files to match that plan. Do not start a stage until the human names it. Update a numbered doc only in the change that makes its statement false. The mockups in that folder are local and are not in git.

## Now

Public URL: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`.

The running image is `ghcr.io/eelitt/fin-docs-rag-api:ada3bcbab30cd1593e72f1b0f8827b5ca2a5b569`. It includes `grade_v2` and `answer_v2`.

The index, rebuilt 2026-11-27, has 403 chunks. The sheet has 22 rows. Ongoing cost, risk indicator, and holding period are stated on every row.

Eval, 2026-11-29 07:36 UTC, MLflow run `bd4f662e991449caa9a9578896cde8d6`: routing 28 of 29, retrieval 10 of 10, grading 9 of 9, answering 26 of 29. The routing miss is `advice-phoebus-retirement` (`low`, expected `high`).

A push to `main` deploys the container app unless the commit message contains `[skip ci]`.

## Stage

Branch `feature/agentic-document-process`. S0, S1, and S2 are in the working tree. They are not committed. Do not push this branch to `main`.

S1 is `src/fin_docs_rag/domain/records.py`, `DocumentStore` in `ports.py`, and `tests/domain/test_records.py`. The model-call record is `RoleCall`. It stores no prompt and no completion. No chunk row. No database connection. Do not repeat S1.

S2 is `infra/upload.bicep`. It is not wired into `main.bicep`. Do not deploy the rest of that file. Do not repeat S2.

Postgres is already created. Verified 2026-12-01 through Azure CLI: flexible server `psql-fin-docs-rag` in `rg-fin-docs-rag`, Sweden Central, state Ready, PostgreSQL 16, Burstable `Standard_B1ms`, 32 GB, auto-grow off, backup retention 7 days, geo-redundant backup off, high availability Disabled. Host `psql-fin-docs-rag.postgres.database.azure.com`. Admin login `finadmin`. The password is not in the repo. Database `fin_docs_rag` exists. Public access is on. The only firewall rule allows Azure services (`0.0.0.0`–`0.0.0.0`). Do not create a second server. Basic search, Service Bus, and the worker app are not created. The running Container App is unchanged and does not connect to this database.

S3 is sign-in. `resolve_user` in `domain/records.py` and `UserStore` in `ports.py` store the subject and email. `POST /upload`, `DELETE /documents/{document_id}`, `GET /board`, and a document that is not on the shelf require a signed-in subject. `GET /sheet`, `GET /compare`, and `POST /ask` do not. Tests pass a fake subject. There is no password form, no Entra tenant, and no Postgres connection. Do not repeat S3.

S4 is upload and delete. `upload_error` in `ingest/upload_pdf.py` accepts a PDF of at most 15 MB. It rejects a larger file, a non-PDF, a password-protected file, and a corrupt file before a document row is written. `POST /upload` stores the PDF and writes a document row with status `uploaded`. No job is enqueued and no model is called. Delete marks the owner's document deleted, then removes that PDF, its chunks, and its report. A shelf delete is refused. The page says to upload a public or synthetic PDF. The uploads container is not wired into the running app. Do not repeat S4.

S5 is search scope. `domain/scope.py` is the shelf, one document the caller owns, every document that caller owns, or those documents plus the shelf. Each chunk carries `owner_id` of `public` or the user id. The search key is `{doc_id}_{index}`. Reindex deletes that document's chunks and writes them again. A second upload of the same bytes is a new document id. A shelf query with no account keeps today's hybrid search and does not return a user chunk. A chunk with no `owner_id` still matches the shelf, so the current index answers before the next ingest. Do not repeat S5.

The next stage is S6 in `docs/prep-board/implementation.md`, and only after the human names it. Finish that stage and stop. Still open in `open-questions.md`: copy and spacing before the screens stage, the report field list before the roles stage, the golden figures before the eval stage. Do not invent them.

Pytest on 2026-12-01: 118 passed, 1 skipped. The skip is the search integration test.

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
