# Handoff

Updated: 2026-12-21

`docs/02-product.md`, `docs/03-architecture.md`, `docs/06-ai-architecture.md`, and `docs/07-code-architecture.md` describe this branch, including report chat. `main` and the live image do not have that chat yet. A push to `main` deploys the website unless the commit message contains `[skip ci]`. That workflow updates `ca-fin-docs-rag-worker`, then `ca-fin-docs-rag`. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes.

From the repo root in PowerShell, `uv` is at `C:\Users\Eerik\.local\bin` and is not on `PATH` until prepended. Python is not on `PATH`. Before `uv run`, set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to the absolute path `E:\projektit\fin-docs-rag\.venv\Lib\site-packages\certifi\cacert.pem`. A relative `.venv\...` path made Azure CLI miss the CA bundle. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell to make a test run.

## Current job

The processing board, document panel and full report redesigns are in the working tree, uncommitted. The Evaluation redesign and blank page fix are committed in `99641a6`. Do not start live eval, commit, push, or deploy unless asked. Do not create `docs/open-questions.md`. Do not update Now.

- Document details now show a completed report preview or expanded processing history. The full report uses `#report/{id}`, with Overview, Costs, Performance and Details. `ReportFields.jsx` renders figures and source references. `ReportPage.jsx` owns the temporary conversation, which survives hiding chat. Network and service failures restore the question unless a newer draft exists. HTTP 401 and 404 return to the board and show the issue in document details if the document is still listed. Earlier modal notes below describe the previous commits.
- The report page redesign is frontend-only. The production build and all six tests in `node --test frontend/board.test.js frontend/report.test.js` passed. Headless Edge with simulated data at 1536, 1200 and 390 pixels covered the overview, costs, scenarios, source references, contextual questions, chat history and retries, 401/404/409 responses, delete confirmation, previous reports and return to the board. No live model calls or document changes.
- The processing board now offers stage-specific recovery, refresh warnings, direct report access, a history-based timeline, status filters, Board/List views and single-PDF drag and drop. Failed board responses add `failure.reason` and `failure.action`. Older responses use stage-based guidance. No migration or worker change. The original PDF was left untouched.
- Verification on 21 December included 322 Python tests passed, 3 skipped, 3 Node tests passed (`node --test frontend/board.test.js`), and a frontend build. Headless Edge checked simulated board data at 1536, 1200 and 390 pixels, including retry, report chat, failure recovery, previous reports, search, filters, upload and delete. The local API was restarted and served the rebuilt page. An unauthenticated board read returned 401.
- Admins can open **View failure** from a failed processing card. Evaluation separates job status from individual failures, including failures followed by recovery. Jobs, failures and golden-set runs have paginated lists. Ask and daily usage have separate tabs.
- The configured PostgreSQL database has the additive `job_events` migration and indexes. New worker executions record stage and model attempts. The hosted worker has not been updated. Older jobs can have incomplete history, and the original PDF failure was not diagnosed. Removing Postgres will also remove this history.
- On 21 December, the rebuilt frontend read `metrics.causes` from an old local API response without `metrics`. Uvicorn was restarted on `127.0.0.1:8000` and the page rebuilt. The UI can now show recent records from an older API. Check `/openapi.json` for `/eval/failures` if this happens again.
- Verification included 321 tests passed, 3 integration tests skipped, a frontend build, and migration and query checks in embedded PostgreSQL. After the compatibility fix, headless Edge exercised both API versions with simulated data. Read-only queries against the configured database verified overview, lists and available job details. No live eval or deployment ran.

## Report chat

See [the product guide](02-product.md#processing-board) for the signed-in workflow and [report chat](report-questions.md) for request handling, UI behaviour and test scenarios. The earlier chat commits and their browser checks are recorded below for context.

A signed-in person opens a finished report and can ask multi-turn questions about that report. A clear single-field lookup uses the stated report cell. Other questions use the document’s PDF when they need an answer. The thread stays in the browser and clears when the user leaves the report page or the report version changes.

The follow-up review fixes are in `1944818`. Chat checks advice and document references in both the latest message and its rewrite, restricts stored-cell answers to direct lookups, and checks the report version before applying quota. The browser bounds outgoing history and keeps request errors outside the thread. Unreadable target reports return 404, and dependency outages during authentication or ownership checks return 503.

Verification for the follow-up fixes was 310 tests passed, 3 integration tests skipped, and a frontend build. A local headless browser with fake chat responses verified an identical-content report update, a late answer after an update, a long Unicode answer followed by another question, and a retry after HTTP 503.

### Decisions for the earlier chat fixes

- This pass covered verified runtime defects only, plus the two product choices below.
- `"suitable for me"` follows public `/ask`: search this document, then `advice_refused`. It is no longer a report-chat sure-advice phrase.
- Public-shelf short names stay a follow-up. Tests and eval stop using the stand-in `"Shelf Fund"` and use a product-sentence quote, which is what `_known` actually stores.
- A `sheet.json` read failure is HTTP 503 and does not count toward the chat cap.
- Live eval, commit, push, deploy, scaling, stored threads, hostile PDF, two-dates golden items, and a `DocumentPanel.jsx` split stay out.

## Branch and earlier verification

Branch `feature/report-questions` is at `99641a6` (`fix eval page`), tracking `origin/feature/report-questions`. `main` is still `f6fb610`. The live image is unchanged.

Done on this branch, committed in `01a610c`:

- `POST /documents/{id}/chat` for the signed-in owner. Another user, a shelf id, a deleted document, or no readable stored report is 404. A missing sibling report is skipped. A blob-store outage is 503. Chat has its own in-process cap of 20 per 10 minutes, counted only after those reads. Public `/ask` keeps its own cap.
- Rewrite, Python advice, `out_of_context`, stated-report answer, then the existing document ask path. Field mapping uses the latest question when that question names exactly one field. If the report ISIN cell is empty, an ISIN in the document name is this document.
- Report modal chat in `frontend/src/DocumentPanel.jsx`. Chat shows only when `document.report` exists. A newer report clears the thread and leaves Send usable. HTTP 401 closes the report modal, keeps document details open, and shows “Sign in again to ask about this report.” At that commit, HTTP 404 also called `onClose()`, which closes document details.
- Preview cards are gone. An empty signed-in board stays empty. `frontend/src/previewDocuments.js` is deleted.
- Fake tests and `eval/report_chat/golden.json`. Last full run before the commit: `uv run pytest` → 289 passed, 3 skipped.
- Numbered docs, README TypeScript badge, and README scaling notes. `docs/rationale.md` and `docs/rationale-fi.md` were edited on disk; both files are gitignored.
- `prompts/rewrite_v1.md` tells the model to keep the field named in the latest question and not to copy a number, quote, or other field from an earlier answer.
- `frontend/` was rebuilt after the UI Fixes.

Earlier signed-in browser checks, 2026-12-20, local `http://localhost:8000`, account `flrepds@gmail.com`, used `FI0008810866.pdf` and `FI0008804687.pdf`. Those checks covered a stated report answer, a field click, a nested scenario cell, an out-of-context ISIN, a `not_stated` field, advice, close during a wait, Escape, Back to overview, chat hidden before a report exists, and a follow-up after the rewrite prompt change. They ran before the earlier Fixes.

The later signed-in browser pass, 2026-12-20, local `http://localhost:8000`, account `flrepds@gmail.com`, used the finished `FI0008810866.pdf` already on the board. uvicorn had been restarted on `127.0.0.1:8000` with the Python after the earlier Fixes. A stated ongoing-cost question answered from the report. Re-analysis of that document produced a newer stored report while the modal stayed open: the thread cleared, the page said “The report was updated.”, Send became usable again, and a later ongoing-cost question answered from the report. A chat call without a bearer token returned HTTP 401, closed the report modal, kept document details open, and showed “Sign in again to ask about this report.” The board still has `FI0008810866.pdf` and `FI0008804687.pdf`.

A later architecture review found the runtime defects. The owner chose the fix scope and the product rules above.

Report-chat fixes committed in `1944818`:

- Chat no longer loads `sheet.json` into `AskDeps`. The shelf read stays in `http/chat.py` `_known`. A sheet read failure is HTTP 503 and does not count toward the chat cap.
- Rewrite failures keep the rewrite child on `error.trace` when the rewrite call was recorded. A later PDF-path failure after a rewrite prepends that child and adds its tokens and cost.
- `"suitable for me"` searches this PDF and then returns `advice_refused`. A rewritten question with that phrase skips a stated cell. If it also names another known fund or owned document, the result stays `out_of_context`.
- A network error clears the question box. HTTP 404 closes the report modal and leaves document details open.
- Sibling rows in `_known` no longer carry an unused ISIN. Tests and eval use `"Rahasto sijoittaa korkoihin."` instead of `"Shelf Fund"`.
- `docs/report-questions.md` Fixes, and the numbered docs whose sentences became false.
- `uv run pytest` → 295 passed, 3 skipped. `frontend/` was rebuilt.

The later signed-in browser pass, 2026-12-20, local `http://localhost:8000`, account `flrepds@gmail.com`, used the finished `FI0008810866.pdf` already on the board after uvicorn was restarted with the Python from this pass. A failed chat fetch cleared the question box and showed “The question could not be answered just now.” A chat HTTP 404 closed the report modal and left document details open. “Is this fund suitable for me?” returned “This question asks for investment advice.” The board still has `FI0008810866.pdf` and `FI0008804687.pdf`.

Not done:

- Live eval for the new golden file. Fake eval is in pytest. There is no live report-chat runner, so `.github/workflows/eval.yml` was not extended.
- Merge to `main`, or deploy. Do not update Now until the live image or live behavior changes.
- Commit and push, unless asked.

Local server: uvicorn is running on `127.0.0.1:8000` without reload, started with absolute `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` paths. A relative `.venv\...` path made Azure CLI miss the CA bundle and left a new upload at “Processing did not start.” Rebuild the page with `npm run build` in `frontend/` after a UI change. `frontend/dist` is what FastAPI serves. Restart uvicorn after a Python change; it is running without reload.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Website image: `ghcr.io/eelitt/fin-docs-rag-api:83d336012f2b7db1227587c08d507b07392d47ff`

The live app uses Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker is `ca-fin-docs-rag-worker`, minimum replicas 0, still on `ghcr.io/eelitt/fin-docs-rag-api:bb186267112b12c092b780ec06a35d7b0400695b` until the next push. The Free search service `srch-fin-docs-rag` stays for the return. `infra/upload.bicep` is not wired into `main.bicep`.

Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point `ca-fin-docs-rag` back at the Free search service, and re-ingest the shelf. Private uploads end with that removal. Retail USD, Sweden Central: Basic search is about $74 a month. Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4). Service Bus Basic is $0.05 per million operations and has no monthly base fee. The same list is the comment at the top of `infra/upload.bicep`.

The shelf on Basic is 403 chunks. The workflow `AZURE_SEARCH_ENDPOINT` and `AZURE_SEARCH_API_KEY` secrets point at `srch-fin-docs-rag-basic`. External ID tenant `findocsrag` is in `rg-fin-docs-rag`. Sign-up is email and password. SMS is off. `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are set on `ca-fin-docs-rag` and are not set on the worker. The admin evaluation page is on the website image.
