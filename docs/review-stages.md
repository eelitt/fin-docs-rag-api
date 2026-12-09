# Review stages

Updated: 2026-12-09

One pass over this branch: analyze, simplify, optimize, secure. The stages follow the dependency direction in `07-code-architecture.md`. A file sits in the earliest stage that owns its reason to change. Do the stages in order. Finish the check for one stage before editing the next.

This file is a work plan. It does not change product behavior. Do not push this branch to `main`. Record the stage result in `docs/HANDOFF.md`. Do not change the Now section unless the running image or the live behavior changes. Edit a numbered doc only when a change makes one of its sentences false.

## Rules for every stage

- Specified behavior is not waste. A shorter function that drops a rule in `02-product.md` or `06-ai-architecture.md` is a product change, not a simplification.
- Split a module only when it has a second reason to change. Do not add a layer, a framework, or a config switch that was not asked for.
- Do not add LangChain, LangGraph, LlamaIndex, Semantic Kernel, a second chat model, a semantic ranker, OCR, Document Intelligence, a shared rate-limit store, or a workflow engine. Those are rejected in `06-ai-architecture.md`.
- The quote check stays a substring check. `docs/dropped_fields_issue.md` says what not to loosen.
- Tests for that stage are the check. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell.
- A prompt change is not done until one shelf run and one upload run are stored. `docs/before-main.md` says the live-eval secret is missing and a red run must stay red. Prefer not to change prompt wording in this pass. If a stage cannot proceed without a prompt change, stop and say so.
- An open choice stays open. Do not implement a default.

## Stage 1 — Grounding

Done. `domain/verify.py` stays one module. The ask path and the upload report share `quote_in_text` and `_cell`, so splitting the file would split the rule. `calculate.py`, `kid_cost.py`, `isin.py`, `chunking.py`, the cell types, and `parse_pdf.py` each have one job and were left. `quote_in_text` rejects a quote that starts or ends inside a printed figure. `20` is not a quote of `1,20`, and `348` is not a quote of `4 348`. A later whole figure still matches. The 400-character cap, the stress block, and the label repeat are unchanged. The upload fake cites the first chunk where `quote_in_text` passes, because `0 EUR` is also the tail of `9 620 EUR`. The ongoing-cost label regex in `kid_cost.py` is not `_ONGOING_LABEL`. The grammar fails closed, and it was left. A digit run after a dot, such as `2026` in `15.6.2026`, is not a figure, so this check does not see it.

Files: `domain/verify.py`, `domain/calculate.py`, `domain/kid_cost.py`, `domain/isin.py`, `domain/chunking.py`, the cell types in `domain/models.py`, `ingest/parse_pdf.py`.

Nothing here was worth a speed change. `GET /sheet` and `GET /compare` do not call a model. The quote check was not loosened. A stress amount stays inside its block. A label is not repeated onto a single following figure. Reprocessing `FI0008810866.pdf` was not part of this stage. `tests/domain/` passed, and the unit suite outside `tests/integration/` passed. Do not redo this stage.

## Stage 2 — Question path

Done. `pipeline.py` stays the orchestrator. The phrase lists are the branch conditions: "suitable for me" searches once and then refuses, the sure-advice phrases share the no-search refusal with high-confidence advice, "long report" forces search, and "risk indicator" fills `sri` before the sheet read. Moving them would split each branch from its condition. A policy object was not added. The question-path steps do not call each other. `steps/roles.py` calls `grade`; that stays for stage 3.

Left in place. "Suitable for me" searches once, then Python returns `advice_refused` with no body. "Good investment", "should I buy", "pitäisikö minun ostaa", and "split my savings" refuse with no search. A non-empty `instrument_ids` list is the only hard ISIN filter. A fund name is added to the query and is not a filter. Hybrid search is top 8. Grade keeps at most 4. An ongoing-cost question may run a second hybrid on the same vector. The question is not on the trace. `route`, `kept`, and `draft` stay on the scorer copy and off the public response. Advice refusal stays in Python, not only in the router. No prompt file changed. Nothing here was worth a speed change. `tests/pipeline/` and the route, retrieve, grade, prompt, and extract step tests passed. Do not redo this stage.

## Stage 3 — Upload job

Done. `run_document` stays the upload orchestrator, and its stage closures stay in that function. The research loop stays in `steps/roles.py`. It calls `grade` with the research query, no instrument ids, and keeps at most four chunks. The code map says a step does not call the next step. That call stays: the kept chunks are the input of the same pass. The assistant is not a step inside `run_document`. `adapters/service_bus.py` stays send, renew, receive, complete, and abandon.

A finished stage is skipped, so a retry stays on the failed stage. A second analysis drops stage rows named research, analysis, check, and report. Research and check are role names inside the analysis stage, so those two deletes match nothing. The rows that go are analysis and report. Intake, parse, extraction assist, and index stay finished, so the card does not walk back through Extraction or Preparation and indexing. The queued document stage is `analysis`, and the board maps that name to Analysis. A failed or queued card uses the stage name. A running card uses the status written with that stage: extracting, indexing, analysing, generating_report.

Left in place. At most two extra searches after the first pass. One `analysis_v1` call per pass. Three empty searches before a stored analysis raise `DependencyFailure`. A later empty search ends the loop. A pass that already has no gaps does not call `check_v1`, and the last pass does not call it either. Research searches `document_scope` for that document only. Claim stays one conditional update. A second delivery does not start an owned job. A deleted document stops the worker. A dead delivery, or a delivery count of at least 9, fails the job and does not run it. The queue max delivery count is 10. The lock is renewed while a stage runs. The HTTP request enqueues the job and does not run the worker. `save_scorer` keeps the model analysis next to the dropped claims. Who may read that copy is stage 4.

Files: `worker.py`, `worker_process.py`, `steps/roles.py`, `domain/jobs.py`, `domain/board.py`, `prompts/analysis_v1.md`, `prompts/check_v1.md`, `prompts/report_v1.md`.

No prompt file changed. Nothing here was worth a speed change. `tests/jobs/` and `tests/steps/test_roles.py` passed. Do not redo this stage.

## Stage 4 — Trust boundary

Done. `http/app.py` registers the routes. The page, the ask check, the upload, the board, and the eval gate each have their own module. The signed-in user check is `http/sign_in.py` because every private route uses it. A helper used once stayed in its route module. `eval_view.py` still does not decide who is admin. `ADMIN_SUBJECT` stays the fixed oid in `domain/records.py`.

The route check, the owner row, and the search filter agree on a live ask. No scope searches `owner_id eq 'public'`. A scope requires the signed-in subject, and that subject is the Entra `oid` copied onto the envelope. A `document` scope also requires a row that subject owns and that is not on the shelf. The filter then names that oid, and for `document` that document id. A chunk with no `owner_id` matches nothing. The scorer copy is read only by `GET /eval/jobs/{id}` after the admin gate. A missing user is 401 and a basic user is 403.

Owner ids that reach `_owner_filter` are that oid, from the ask route or from the document row the upload wrote. Upload document ids are UUIDs minted here, and a document scope reaches the filter only when the row matches. Shelf document ids also reach `_query_filter`, as `doc_ids` on the ongoing-cost follow-up: the manifest ids, including `report-2026-q3`. They are not request fields. `_safe_id` still rejects an empty id and an id that contains a comma or an apostrophe, and an ISIN filter still requires `is_isin`. The quoting stays.

Left in place. The rate limit is 20 accepted `/ask` calls per 10 minutes in this process. It resets when the process stops. It is not shared across replicas. It is not the spend cap. When `ENTRA_CLIENT_ID` or `ENTRA_AUTHORITY` is unset, sign-in returns no user and does not read `x-subject`. The API stores no password and no session. The Authorization header is not logged. An upload larger than 15 MB is refused before the parser runs. A non-PDF, a password-protected file, a corrupt file, and a 21st kept document are refused before a document row and before a job row. A shelf delete is refused. `GET /sheet`, `GET /compare`, and `POST /ask` with no `scope` stay open. SQL in `postgres.py` stays parameterized. The migration still runs when the connection opens. No pool. `composition.py` does not pass `remove_chunks` or `remove_report`. The website identity is a search reader, and the worker is the principal that can write the index, so the request cannot remove chunks. After delete the PDF is gone, the row is `deleted`, and an owned-scope ask can still retrieve that document's chunks. Closing that means a worker delete or a search writer on the website. That choice was not made.

Nothing here was worth a speed change. No prompt file changed. `tests/http/`, `tests/adapters/test_entra.py`, `tests/adapters/test_search.py`, and `tests/domain/test_search_scope.py` passed. The unit suite outside `tests/integration/` passed. The search key was not in the environment, so `tests/integration/test_claim.py` was not run. Do not redo this stage.

## Stage 5 — Demo UI

One origin, two boards. Do this after stage 4 so the client is not edited against a route that is about to move.

Files: `frontend/src/`, in particular `App.jsx`, `PublicBoard.jsx`, `ProcessingBoard.jsx`, `DocumentPanel.jsx`, `useDocuments.js`, `EvalPage.jsx`, `session.js`.

`docs/ui_processing_board.md` is the spec for the signed-in board. Deleting a control it names is a product change. The grid button stays inert. Dates stay on `dates.js`. The card menu stays outside the card button. Toasts stay capped at 4 and do not fire on the first load.

Analyze the client for a second copy of the refusal rules or the cell states. `07-code-architecture.md` says the page does not contain that copy. Remove a duplicate if one is there. `ProcessingBoard.jsx` is large. Split filters and the card menu out only if they are a second reason to change from the column layout.

The board polls `GET /board` every 2 seconds, and only while a document is moving. Leave that. The ID token is held by MSAL in `sessionStorage`, and the page sends it as a bearer token. It does not belong in `localStorage`. The static files contain no client secret. `GET /sign-in/config` returns only `client_id` and `authority`. The Evaluation control is shown only when `GET /me` says admin. The page does not offer the original PDF.

Check: the existing frontend tests, if any, plus a browser pass on the public board, sign-in when Entra is configured locally, the processing board (filters, delete confirm, report modal), and the eval page as admin and as a basic user. A screenshot of one screen is not the check.

## Stage 6 — Eval, traces, and the running system

Do this last. The golden file is the judge for stages 2 and 3. Changing a pass rule to match a simplification hides a regression.

Files: `eval/score.py`, `eval/run.py`, `eval/upload.py`, `eval/upload_live.py`, `trace.py`, `adapters/telemetry.py`, `adapters/mlflow_log.py`, `.github/workflows/`, `infra/`. `mcp_server.py` stays a local stdio process. It is not mounted on the public app. If stage 2 changed `retrieve` or `calculate`, confirm the MCP tools still call those functions and still do not accept an expression.

Analyze the public trace against `06-ai-architecture.md`. The root holds `request_id`, `caller`, latency, tokens, cost, pre-grade `chunk_ids`, and `reason`. It holds `instrument_ids` only for `caller: demo`. It does not hold the question, the prompt, the completion, or the caller secret. GenAI content capture stays off. The scorer copy is not the public trace. The newest 100 ask rows are kept. An ask row has no question.

Do not add a model-as-judge. Do not score `search_query` or fund-name strings. Tokens and latency stay on the spans. They are not a pass or fail. `by_path` does not decide `ok`.

The running system is recorded here and not changed by this pass:

- A push to `main` deploys `ca-fin-docs-rag` only, unless the commit message contains `[skip ci]`. The worker image is updated with `az containerapp update`, not by that workflow. `infra/upload.bicep` is not wired into `main.bicep`. Do not deploy it.
- The live website image still accepts `x-subject`. This branch does not. `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are set on the website with an image swap, not on the worker, and not by turning on Container Apps authentication.
- Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point the app back at the Free search service, and re-ingest the shelf. That removal ends private uploads. It is not a step in this review.

Check: `tests/eval/` and `tests/mcp/` on fakes. No live eval dispatch.

## Leave across all stages

- `domain` imports no other project package. Steps do not import adapters or HTTP. Adapters do not import steps, pipeline, or HTTP. `composition.py` is the only place that builds real adapters.
- Fakes stay in the test file that uses them.
- The laptop uses `.env`. The running container does not receive those keys. Do not commit `.env`.
- Mockups in `docs/prep-board/` are not in git. Do not add them.
