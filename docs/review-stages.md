# Review stages

Updated: 2026-12-08

One pass over this branch: analyze, simplify, optimize, secure. The stages follow the dependency direction in `07-code-architecture.md`. A file sits in the earliest stage that owns its reason to change. Do the stages in order. Finish the check for one stage before editing the next.

This file is a work plan. It does not change product behavior. Do not push this branch to `main`. Do not edit `docs/HANDOFF.md`. Edit a numbered doc only when a change makes one of its sentences false.

## Rules for every stage

- Specified behavior is not waste. A shorter function that drops a rule in `02-product.md` or `06-ai-architecture.md` is a product change, not a simplification.
- Split a module only when it has a second reason to change. Do not add a layer, a framework, or a config switch that was not asked for.
- Do not add LangChain, LangGraph, LlamaIndex, Semantic Kernel, a second chat model, a semantic ranker, OCR, Document Intelligence, a shared rate-limit store, or a workflow engine. Those are rejected in `06-ai-architecture.md`.
- The quote check stays a substring check. `docs/dropped_fields_issue.md` says what not to loosen.
- Tests for that stage are the check. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell.
- A prompt change is not done until one shelf run and one upload run are stored. `docs/before-main.md` says the live-eval secret is missing and a red run must stay red. Prefer not to change prompt wording in this pass. If a stage cannot proceed without a prompt change, stop and say so.
- An open choice stays open. Do not implement a default.

## Stage 1 — Grounding

The contract every later stage cites. Answer citations and upload report cells use the same quote and figure rules, and the PDF parser builds the lines those rules match.

Files: `domain/verify.py`, `domain/calculate.py`, `domain/kid_cost.py`, `domain/isin.py`, `domain/chunking.py`, the cell types in `domain/models.py`, `ingest/parse_pdf.py`.

`domain/verify.py` has two callers: the question path (`grounded_answer`, `quote_failure`) and the upload path (`checked_report`, stress blocks). That is the analyze question. If the file is split, `quote_in_text`, `one_figure_matches`, `_on_row`, and `_stress_blocks` stay one implementation. The rules do not split. `calculate.py`, `kid_cost.py`, `isin.py`, and `chunking.py` already have one job each. Leave them unless the read finds a second job.

Nothing here is worth a speed change. These functions are pure and already the cheap path. `GET /sheet` and `GET /compare` do not call a model. Keep that.

Secure by refusing to weaken the check. A quote may not skip words or figures. A stress amount stays inside its block. A label is not repeated onto a single following figure. Document text stays data: a line in a PDF cannot change these rules. The dropped-fields fix in `e3efde8` stays. Do not re-implement it. Reprocessing `FI0008810866.pdf` is an operations step, not this stage, and the old scorer copy stays.

Check: `tests/domain/`, including `test_a_table_row_repeats_its_label_on_each_figure` and `test_a_stress_amount_can_sit_on_the_lines_under_the_heading`. No Azure.

## Stage 2 — Question path

One question is `answer_question` in `pipeline.py`. The steps do not call each other. Token cost and refusal live here.

Files: `pipeline.py`, `steps/route.py`, `steps/retrieve.py`, `steps/grade.py`, `steps/answer.py`, `steps/extract.py`, `prompts/router_v1.md`, `prompts/grade_v2.md`, `prompts/answer_v2.md`, `prompts/extract_v1.md`, and the ask spans in `trace.py`. `ingest/run.py` writes `sheet.json` through extract and verify. Touch it only if this stage or stage 1 changes the rule that a failed ingest leaves the previous sheet in place.

Analyze whether `pipeline.py` has a second reason to change: call order, versus the phrase lists that force `advice_refused`, fill `sri`, or send "long report" to search. Move the phrase lists only if that split is real after the read. Do not invent a policy object.

Leave these in place. They are specified:

- "Suitable for me" searches once, then Python returns `advice_refused` with no body.
- "Good investment", "should I buy", "pitäisikö minun ostaa", and "split my savings" refuse with no search.
- A non-empty `instrument_ids` list is the only hard ISIN filter. A fund name is added to the query and is not a filter.
- Hybrid search is top 8. Grade keeps at most 4. An ongoing-cost question may run a second hybrid on the same vector. Do not remove that second call as waste, and do not add a ranker.

The question is not stored on the trace. `route`, `kept`, and `draft` stay off the public response. Advice refusal stays in Python, not only in the router.

Check: `tests/pipeline/` and `tests/steps/` for route, retrieve, grade, answer, and extract. If a prompt file changes, stop. The live shelf run cannot be stored until the missing secret in `docs/before-main.md` is handled, and that is not this stage.

## Stage 3 — Upload job

The worker state machine and the research loop. A stage skip, a second analysis, and the board's stage names are one story.

Files: `worker.py`, `worker_process.py`, `steps/roles.py`, `domain/jobs.py`, `domain/board.py`, `prompts/analysis_v1.md`, `prompts/check_v1.md`, `prompts/report_v1.md`. `adapters/service_bus.py` stays a port: send, renew, receive, complete, abandon. It does not choose the next stage.

`steps/roles.py` calls `steps/grade.py`. The code map says a step does not call the next step. Record that. Do not merge this loop into `pipeline.py`. The assistant is not a step inside `run_document`.

`run_document` keeps its stage closures in one function. Split a stage function out only when it can be tested without the claim loop. Do not add a workflow engine.

Caps that stay: at most two extra searches after the first pass (`EXTRA_SEARCHES`), one `analysis_v1` call per pass, three empty-search tries then `DependencyFailure`, a second analysis starts at research and does not clear the index stage. A pass that already has no gaps must not call `check_v1`. Confirm that and leave it. Do not raise the search cap.

Research searches `document_scope` for that document only. Confirm it and do not widen it. Claim stays one conditional update. A second delivery does not start an owned job. A deleted document stops the worker. A dead letter fails the job. The lock is renewed while a stage runs. The HTTP request does not run the worker.

`save_scorer` stores the model analysis next to the dropped claims. That copy is for the eval page. Do not delete it here. Who may read it is stage 4.

Check: `tests/jobs/` and `tests/steps/test_roles.py`.

## Stage 4 — Trust boundary

A request is safe only when the route check, the owner row, and the search filter agree. Review them together.

Files: `http/app.py`, `http/eval_view.py`, `adapters/entra.py`, `adapters/postgres.py`, `adapters/migration.sql`, the filter builders in `adapters/search.py`, `domain/scope.py`, `role_of` and `document_for_caller` in `domain/records.py`, `ingest/upload_pdf.py`, `composition.py`, `config.py`.

`http/app.py` is one function that serves the page, checks `/ask`, accepts uploads, reads the board, and gates eval. Those are separate reasons to change. After the read, split along those reasons if each new module still has one job. Do not split a helper that is used once. SQL in `postgres.py` is already parameterized. Do not rewrite it. The migration runs when the connection opens. Do not add a pool without a measurement from this process.

Search filters reject an empty id and an id that contains a comma or an apostrophe, and an ISIN filter requires `is_isin`. Owner ids that reach the filter are Entra `oid` values, and upload document ids are UUIDs minted here. Confirm no other id can reach `_owner_filter` or `_query_filter`. If that holds, leave the quoting.

Leave these. They are specified:

- The rate limit is 20 accepted `/ask` calls per 10 minutes in this process. It resets when the process stops. It is not shared across replicas. It is not the spend cap.
- When `ENTRA_CLIENT_ID` or `ENTRA_AUTHORITY` is unset, sign-in returns no user and does not read `x-subject`.
- The API stores no password and no session. The Authorization header is not logged.
- An upload larger than 15 MB is refused before the parser runs. A non-PDF, a password-protected file, a corrupt file, and a 21st kept document are refused before a document row and before a job row.
- A shelf delete is refused. `GET /sheet`, `GET /compare`, and `POST /ask` with no `scope` stay open.
- Eval routes require the admin subject. A missing user is 401. A basic user is 403.
- A chunk with no `owner_id` matches nothing.

Open, do not decide: `ADMIN_SUBJECT` in `domain/records.py` is the fixed oid `ecec6852-0b39-4626-81ec-eaa7e89d8e72`. Moving it to configuration changes who is admin and makes a sentence in `07-code-architecture.md` false. Leave it unless the human says to move it.

Check: `tests/http/`, `tests/adapters/test_entra.py`, `tests/adapters/test_search.py`, `tests/domain/test_search_scope.py`. `tests/integration/test_claim.py` only when the search key is already in the environment.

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
