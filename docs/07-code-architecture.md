# Code architecture

Updated: 2026-12-20

How the Python code is split. Product behavior is in `02-product.md`. The model path is in `06-ai-architecture.md`. This file is the module map. Each module has one reason to change.

The package includes `http/serve.py`, a `Dockerfile`, `mcp_server.py`, and `frontend/`. The MCP server is a local stdio process. It is not mounted on the public app. The image build copies `frontend/dist`, and FastAPI serves that page at `GET /` when the build exists. The trace object is built in `trace.py`. `adapters/telemetry.py` writes that object to the log, and exports it to Application Insights when `APPLICATIONINSIGHTS_CONNECTION_STRING` is set. `.github/workflows/deploy.yml` builds the image and, on a push to `main`, updates `ca-fin-docs-rag-worker` before `ca-fin-docs-rag`. If the worker app does not exist, the workflow prints the image id and exits before the website update. If the website app does not exist, it prints the image id and exits after the worker update.

## Rule

A module owns one job. A change to that job should land in that module and leave the others alone.

- The HTTP layer does not contain prompt text and does not import a vendor SDK. `GET /ready` calls the blob and search ports, and Postgres when `POSTGRES_HOST` is set. Adapters make the Azure calls.
- A model step does not check its own quotes and does not call the next step.
- Domain functions do not read the network, the disk, or the environment.
- Vendor SDKs appear only in adapters.
- `composition.py` is the only place that builds real adapters. Tests pass fakes in.

Dependency direction, and nothing back:

```
http, mcp server, ingest CLI, eval runner
        → pipeline
        → steps
        → domain, ports
adapters → ports, vendor SDKs
```

`domain` imports no other project package. `steps` do not import `adapters` or `http`. `adapters` do not import `steps`, `pipeline`, or `http`.

## Tree

```
src/fin_docs_rag/
  domain/
    models.py
    records.py
    scope.py
    isin.py
    chunking.py
    verify.py
    calculate.py
    kid_cost.py
    jobs.py
    report_chat.py
  ports.py
  worker.py
  worker_process.py
  steps/
    route.py
    retrieve.py
    grade.py
    answer.py
    extract.py
    rewrite.py
  pipeline.py
  report_chat.py
  adapters/
    openai_chat.py
    openai_embed.py
    search.py
    blob_store.py
    postgres.py
    service_bus.py
    prompts.py
    telemetry.py
    mlflow_log.py
  ingest/
    parse_pdf.py
    upload_pdf.py
    run.py
  http/
    app.py
    page.py
    ask.py
    chat.py
    upload.py
    board.py
    eval_gate.py
    sign_in.py
    eval_view.py
    serve.py
  mcp_server.py
  eval/
    score.py
    run.py
    upload.py
    report_chat.py
  trace.py
  config.py
  composition.py
prompts/
  router_v1.md
  grade_v2.md
  answer_v2.md
  extract_v1.md
  rewrite_v1.md
frontend/
infra/
tests/
  domain/
  steps/
  pipeline/
  http/
  eval/
  integration/
```

`prompts/`, `frontend/`, and `infra/` stay outside the import package. Bicep is not imported by Python. Prompt text is not stored in Python source. The React app is not imported by Python. The image build copies its static files, and FastAPI serves them.

## Domain

Pure data and pure rules. No Azure, no FastAPI, no prompt wording.

| Module | Owns | Does not |
| --- | --- | --- |
| `domain/models.py` | `Chunk`, `Route`, `Citation`, `Answer`, `SheetCell`, `RequestEnvelope`, reason codes, the sheet columns | Decide a path, call a model, format HTTP |
| `domain/isin.py` | The ISIN regex and the scan of a question or a page | Search, or guess a fund name |
| `domain/chunking.py` | Heading split, the token windows from `06-ai-architecture.md`, and chunk ids `{doc_id}:{section}:{page}:{window}` | Open a PDF or embed a chunk |
| `domain/verify.py` | Chunk-id membership, quote substring, the 400-character cap, Finnish comma decimal against the model's number | Call the model again, or rewrite the answer |
| `domain/kid_cost.py` | KID grammars for the ongoing cost, the risk indicator, and the recommended holding sentence. A sheet cell out | Call the model, or compare funds |
| `domain/calculate.py` | The difference of two `stated` cells, both holding periods, and the comparison template. An empty cell produces no difference. The template does not rank the funds | Extract numbers from prose, or read the blob |
| `domain/scope.py` | Who a search may return: the public shelf, one document the caller owns, that caller's documents, or those plus the shelf. The key `{doc_id}_{index}`, the index row for one chunk, and the keys left after reindex. A missing owner matches nothing | Call search |
| `domain/jobs.py` | Claim a job, finish it, fail it, or stop it. Skip a finished stage. Intake and extraction assist, which do not call a model | Open a queue, parse a PDF, or embed |
| `domain/report_chat.py` | Map a question to one report field, answer from a stated cell, and decide `out_of_context` from known funds and documents. If the report ISIN cell is empty, an ISIN in the document name is this document | Search, call a model, or read HTTP |

## Ports

`ports.py` holds the protocols. One protocol, one capability. The ask steps call `Chat`, `Embedder`, `Searcher`, `PromptSource`, and `Tracer`. `DocumentStore` is the ownership record port.

| Protocol | Method |
| --- | --- |
| `Chat` | `complete(prompt_id, payload) -> dict` |
| `Embedder` | `embed(text) -> list[float]` |
| `Searcher` | `hybrid(query, vector, isin_filter, scope=None) -> list[Chunk]`. No scope is the public shelf |
| `PromptSource` | `load(prompt_id) -> str` |
| `BlobStore` | `put(name, bytes) -> None`, `get(name) -> bytes`, `delete(name) -> None` |
| `Tracer` | `write(trace) -> None` |
| `DocumentStore` | `add(document) -> None`, `get(document_id, caller_id) -> Document or nothing`, `owned(caller_id) -> documents that caller owns`, `load(document_id) -> Document or nothing` for the worker, `status_counts()` |
| `UserStore` | `add(user) -> None`, `get(subject) -> User or nothing`. The row is the subject, the email, and the created time. It stores no password |
| `JobStore` | `add(job)`, `get(job_id)`, `claim(job_id, worker_id, now) -> Job or nothing`, `stages(document_id)`, `save_stage(stage)`, `drop_stages(document_id, names)`, `save_role(job_id, call)`, `roles(job_id)`, `save_analysis(analysis)`, `analyses(document_id)`, `save_report(report)`, `save_scorer(job_id, copy)`, `scorer(job_id)`, `record_event(...)`, `history(job_id)`, `activity(...)`, `metrics()`, `recent(limit)`, `failed(limit)`, `status_counts()`, `token_totals()`, `usage_rows()`, `models_for(job_ids)`, `field_states()`. `claim` is the conditional update. The scorer copy is not the public trace |
| `EvalLog` | `add_ask(trace, now)`, `asks(limit)`, `add_run(suite, report, now)`, `runs(limit, offset=0)`, `run(run_id)`. An ask row has no question. A run row is the report already built for MLflow |
| `JobQueue` | `send(job_id)`, `renew(job_id)`. The message is the job id |
| `Index` | `replace_document(doc_id, documents)`. Deletes that document's chunks, then writes them |

A fake in tests is a small class in the test file that implements one protocol. Fakes are not a package of their own.

## Steps

One step, one model or search action. A step returns a domain object. It does not catch a failure and turn it into an answer. The pipeline sets `ungrounded` or `not_in_corpus`. The sheet, the comparison, `POST /ask`, and report chat map a dependency failure to HTTP 503.

| Module | Owns | Does not |
| --- | --- | --- |
| `steps/route.py` | The router call. Returns a `Route`. | Search, refuse by itself, or read the PDF |
| `steps/retrieve.py` | Embed `search_query`, call hybrid search, return chunks. An ongoing-cost question calls hybrid search again on the same vector for a returned document whose title matches the fund name and whose hits omit the fee sentence | Grade, filter on a fund name, or embed the raw question |
| `steps/grade.py` | The grade call. Returns the kept chunks, at most four | Answer, drop chunks for a fund-name preference, or drop chunks for any reason other than the model's `relevant` flag |
| `steps/answer.py` | The lookup call. Returns the draft answer and its citations | Run `verify`, or discard the draft |
| `steps/extract.py` | The ingest extract call for one KID. Returns raw column items | Compute a difference, assign `stated`, or fill the template |
| `steps/roles.py` | Research, analysis, check, and report for one uploaded document. The fields are the upload report fields in `domain/models.py`, with one performance-scenario record per printed horizon. At most two extra searches after the first pass. One analysis call per pass. The report keeps a sentence only when it is a quote that passed | Call the assistant, or store the prompt or the completion on the public trace |
| `steps/rewrite.py` | The rewrite call. Returns a standalone question | Answer, search, or keep history after the rewrite |

The step names the prompt id (`router_v1`, and the others). Wording changes happen in `prompts/`. Call-shape changes happen in the step.

## Pipeline

`pipeline.py` orchestrates a question. `report_chat.py` checks advice and document references in the original and rewritten question. It answers a clear single-field lookup from a stated report cell and sends other answerable questions through the document ask path. `run_document` orchestrates an upload. `answer_question(envelope, deps) -> Answer`. The envelope is the one in `02-product.md`. `caller` is copied onto the trace and is not sent to a step.

It sequences the steps from `06-ai-architecture.md`. A sheet-column question on the shelf, or on a scope that includes the shelf, reads the stored sheet and calls `calculate`. A scope of one owned document, or of the caller's documents only, does not. Any other question applies the fund-name preference after grading, then calls `verify`. It builds the trace via `trace.py`. It does not talk to a vendor SDK, read prompt files, or know HTTP status codes. Ingest, not the question pipeline, calls `extract`.

`trace.py` builds one root span and one child span per model call, with the fields in `06-ai-architecture.md`. It does not store the raw question, the prompt, the completion, the caller secret, or a rejected field, and it does not export anywhere. Export is `adapters/telemetry.py`.

## Adapters

One adapter, one external system.

| Module | Owns | Does not |
| --- | --- | --- |
| `adapters/openai_chat.py` | Azure OpenAI chat, JSON schema, one retry on a broken schema. A 429 or 503 waits on Retry-After, capped at 60 seconds. Any other HTTP status fails once | Choose a prompt, or interpret an answer |
| `adapters/openai_embed.py` | `text-embedding-3-small`. A 429 or 503, or a missing status, waits on Retry-After, capped at 60 seconds, across eight tries, and that call then fails. Any other HTTP status fails once | Index vectors |
| `adapters/search.py` | Index create and hybrid query. `content` and `source_title` use the `fi.microsoft` analyzer. A stored title that is not searchable is deleted and created again on the next ingest | Embed, or grade |
| `adapters/blob_store.py` | Upload original PDFs and `sheet.json` to the private `documents` container, and read `sheet.json` back | Parse a PDF, or verify a cell |
| `adapters/job_queries.py` | Aggregate job metrics and page through jobs and failure events. A job keeps its ID across manual retries. Each recorded terminal failure has its own event ID. A failed job without an event falls back to its saved job row | Attribute a later analysis attempt's stages to an earlier job |
| `adapters/postgres.py` | The user, document, and job rows, including document stages, append-only job events, analyses, reports, role calls, the scorer copy, ask traces, and eval runs. `claim` is one conditional update. The migration runs when the connection opens. A dropped connection is closed and opened again, and the failed call is raised as unavailable so the stage can retry it. A role row stores the role, the prompt version, the tokens, the input and output tokens, the deployment, the model version, the evidence ids, the status, the latency, the pass number, and the time. An analysis row stores the job that wrote it. A document upsert leaves a row in place when its stored status is `deleted`, unless the new status is `deleted`. An ask trace stores the pipeline trace without the question, plus the actor, and the newest 100 rows are kept | Store the prompt, the completion, or chunk text |
| `adapters/service_bus.py` | The Service Bus client. The port stays `send` and `renew`. The worker receives, completes, and abandons on this client, and reads the dead-letter queue at start | Choose the next stage |
| `adapters/entra.py` | Check an Entra ID token with PyJWT: the signature, the issuer, the audience, and the expiry. The audience is the client id. The subject is the `oid` claim. The email is the `email` claim or the first address in the `emails` claim. The value `user.mail` is not an address; `preferred_username` is used when that claim contains `@`. `preferred_username` is not an email otherwise. When either Entra setting is unset, return no user and do not read `x-subject` | Log the Authorization header or the token, request Microsoft Graph, or store a session |
| `adapters/prompts.py` | Read `prompts/` by id | Edit wording in code |
| `adapters/telemetry.py` | Send the spans from `trace.py` to Application Insights, with GenAI content capture off | Add prompt text, completion text, or the raw envelope |
| `adapters/mlflow_log.py` | Write one shelf eval run, or one upload eval run with the git SHA, prompt hashes, deployment, model version, golden hash, chunker version, phase counts, tokens per role, and a miss artifact | Run during a user request |

## Edges

| Module | Owns | Does not |
| --- | --- | --- |
| `mcp_server.py` | Local stdio MCP server. Tools `retrieve` and `compare_sentence` call `steps/retrieve.py` and `domain/calculate.py`. `compare_sentence` reads the stored sheet and fills the template. `main` builds the adapters through `composition.py` | Mount a route on the public app, accept an expression, or run a second search query |
| `http/app.py` | Build the app and register the page, the ask check, report chat, the upload, the board, and the eval gate. `GET /health`, `GET /ready`, `GET /sheet`, `GET /compare`, `GET /me`, and `GET /sign-in/config`. `GET /sheet` and `GET /compare` stay open with no subject. `GET /me` returns the email and the role. The subject `ecec6852-0b39-4626-81ec-eaa7e89d8e72` is admin and every other subject is basic. `GET /sign-in/config` returns `client_id` and `authority`, or 404 when either is unset. A bearer ID token is checked before the subject is accepted. The stored subject is the `oid`. The API stores no session and does not log the Authorization header. Access logs omit the body. A dependency failure on the sheet or the comparison is 503 | Call Azure from a route handler, branch on intent, build the sheet, log a body or a secret, or store a password |
| `http/page.py` | Serve `frontend/dist` at `GET /` when that build exists. Otherwise serve the short disclaimer page. The page tells the person to upload a public or synthetic PDF | Call a model, or read a document |
| `http/sign_in.py` | Resolve the request to a stored user. A missing sign-in check, a missing user store, or an empty subject is no user. The 401 body is `unauthorized` | Log the Authorization header, or store a password |
| `http/chat.py` | `POST /documents/{id}/chat`. Validate the signed-in owner, the readable report and its version, then read sibling reports and the shelf before applying the chat cap. A stale version returns 409. An unreadable sibling is skipped. A dependency outage is 503. Chat traces stay off the stored question log | Branch on the report field, or call a model |
| `http/ask.py` | `POST /ask`. The bodies and the check order are in `02-product.md`. Assign `request_id` only after those checks pass. A caller other than `demo` is HTTP 401 in v1, with no secret header. Count only accepted `/ask` calls toward the process limit of 20 per 10 minutes. The next one is HTTP 429 and is not traced. Map an `Answer` to status 200 and a dependency failure to 503 `{ "error": "unavailable", "request_id": "…" }`. That failure logs `signal` `ask_unavailable`. The trace is logged, and when an eval log is configured the stored copy drops the question and records the actor, the signed-in subject or `public`. The response still omits `route`, `kept`, `draft`, and the actor. `POST /ask` with no `scope` stays open. `POST /ask` with `scope` requires that subject and searches only the scope in `domain/scope.py` | Branch on intent, treat the request limit as a spend cap, or run the upload worker |
| `http/upload.py` | `POST /upload` requires a signed-in subject. It stores a PDF of at most 15 MB, and at most 20 documents for one subject that are not deleted. A request larger than 15 MB plus the form wrapper is refused before the parser runs. A larger file, a non-PDF, a password-protected file, a corrupt file, and a 21st kept document are refused before a document row and before a job row. When a job store and a queue are provided, the handler writes the job, puts the job id on the queue, sets the document to `queued`, and returns. It does not run the worker and it does not call a model. Without those ports the document stays `uploaded` | Run the upload worker inside the request, or search |
| `http/board.py` | `GET /board`, `GET /documents/{id}`, `POST /documents/{id}/retry`, `POST /documents/{id}/analysis`, and `DELETE /documents/{id}`. A document that is not on the shelf requires a signed-in subject. Delete marks the owner's document `deleted`, deletes that PDF and the stored report blobs, and sends the latest job id so the worker clears the chunks. A shelf delete is refused. A deleted document is left off the board. For a failed document, an admin also receives `failed_job_id` when a matching failed job exists. The board and document responses include the stage, the operation, the start, the last update, the error code and a safe `failure` object with `reason` and `action` when the document failed, the report when one is stored, and `retrying` while an automatic retry is in progress. `POST /documents/{id}/retry` requeues that same failed job, and returns 409 while the job is running, queued, or the card is retrying. Retry and re-analyse return 404 when the caller does not own the upload. A running document is marked failed when the board or the document is read if that document or its latest stage has not updated for 15 minutes, the failed stage keeps its last progress, and that read logs `signal` `job_failed`. `POST /documents/{id}/analysis` enqueues a new analysis when the document is completed | Call a model, or run the worker |
| `job_history.py` | Records stage and model attempts by job and execution. Diagnostics use known failure categories and allowlisted check messages. A diagnostic write failure is logged and processing continues | Save prompts, PDF text, model output or exception dumps in events |
| `http/eval_gate.py` | `GET /eval/overview`, `/eval/jobs`, `/eval/failures`, `/eval/runs`, `/eval/jobs/{id}` and `/eval/runs/{id}` require the admin subject. A missing user is 401 and a basic user is 403. List routes take a one-based `page` and return up to 25 `rows` plus `more`. Jobs and failures also accept `q`, `stage` and `status` | Decide which subject is admin, or build the eval JSON |
| `http/eval_view.py` | The JSON for `GET /eval/overview`, `/eval/jobs`, `/eval/failures`, `/eval/runs`, `/eval/jobs/{id}` and `/eval/runs/{id}` | Decide who is admin, or read the request |
| `worker.py` | `enqueue_upload` writes the job and sends the job id. `enqueue_analysis` starts a finished document again at research and does not clear the index stage. `handle` claims the job, then `run_document` runs intake, parse, extraction assist, index, analysis, and report. A finished stage is skipped. An analyse job drops research, analysis, check, and report only when the report stage is finished and no stored analysis has this job's id. Before claim, a missing or deleted document clears that document's chunks and the latest report blob, stops a job that is not completed or stopped, and the message is completed. During index and report, a delete clears the artifact just written and stops the job. A transient search, timeout, or unavailable failure retries inside the stage, then the job stays failed. A schema, check, report, or analysis failure fails on the first escape. A redelivery or a later attempt writes the stage as `retrying` before the work. While that retry is in progress the stage status is `retrying` and the document stays in its working status. A second delivery does not start an owned job. The lock is renewed while a stage runs. If the renewal fails, the attempt stops before an analysis or report write, the stage stays unfinished, and the message is left for another delivery. The ninth delivery fails a job that is not completed or stopped and completes the message. The tenth delivery stays on the main queue when that fail was not saved. A dead-lettered delivery fails a job that is not completed or stopped. On worker start, a dead-lettered job that is not completed or stopped is marked failed. A failed job logs `signal` `job_failed`, and a dead letter logs `signal` `dead_letter`. The worker log line carries the job id and the enqueue trace id. Uploaded PDFs are chunked as KID sections. The public trace has one root and one child per role call | Open Service Bus from this module, or run the assistant. The queue port is the bus. The role functions call the model |
| `worker_process.py` | Settle dead-lettered job ids, receive one message, renew its lock, and call `handle` once. Complete the message, or abandon it when the lock was lost. The worker container runs this instead of uvicorn | Serve HTTP |
| `frontend/src/App.jsx` | Select the public board, signed-in workspace, report or admin Evaluation view. Resolve the report fragment inside the React app. Show Evaluation only when `GET /me` reports an admin | Authorize access on the server’s behalf |
| `useDocuments.js` and `ProcessingBoard.jsx` | Refresh the signed-in board, retain the last successful list on errors and ignore superseded reads. Share search, status, type and sorting across Board and List. Use the existing upload, retry and delete routes | Infer an unreadable PDF from an unknown failure |
| `DocumentPanel.jsx` | Present document status, recorded processing history, the report preview, recovery actions and confirmed deletion | Own the report conversation |
| `ReportPage.jsx` and `ReportFields.jsx` | Render the dedicated report page and field evidence. Keep chat in memory for one document and version. Send bounded history to `POST /documents/{id}/chat` and display returned sources. Hiding chat keeps it mounted | Call a model directly, duplicate refusal rules or serve the original PDF |
| `ingest/parse_pdf.py` | PDF bytes to pages of text, including table text in reading order | Chunk, embed, upload, or call Document Intelligence |
| `ingest/upload_pdf.py` | Reject an upload that is over 15 MB, not a PDF, password-protected, or corrupt | Call a model, store a blob, or open a job |
| `ingest/run.py` | The ingest command: parse, chunk, upload, embed, push, extract one row per KID, verify, write `sheet.json` | Answer a question |
| `eval/score.py` | Score routing, retrieval, grading, and answering separately. `by_path` is the final card by label and does not decide `ok` | Call a model |
| `eval/run.py` | Load the golden file, call the pipeline, score, hand the summary to MLflow, and write that report to Postgres when `POSTGRES_HOST` is set | Live inside the web process |
| `eval/upload.py` | Score the upload phases for the Finnish fixtures. A miss in one phase stays. A non-zero count of answered-when-absent fails the suite | Call a model |
| `eval/upload_live.py` | Run the upload golden against the configured model and index, write one MLflow run, and write that report to Postgres when `POSTGRES_HOST` is set | Run during a user request |
| `config.py` | Read the environment once into a settings object | Open an Azure client |
| `composition.py` | Build settings, adapters, and the pipeline. When `POSTGRES_HOST` is set, pass the user store, the document store, the job store, and the queue into the app | Contain business rules |

`GET /health` does not construct the chat client and does not call a port. `GET /ready` calls the blob and search ports, and Postgres when it is configured. It does not call the model, and it does not import a vendor SDK.

## Tests

| Folder | Exercises | Uses |
| --- | --- | --- |
| `tests/domain/` | Chunking, stable chunk ids, ISIN, verify, calculate, the intact cost and risk-indicator strings from one real KID, report-field mapping, a stated report answer, `out_of_context`, and an empty report ISIN cell using an ISIN in the document name | No fakes and no network |
| `tests/steps/` | One step, including rewrite of a follow-up into a standalone question | A fake of the one port that step calls |
| `tests/pipeline/` | The five question types in `02-product.md`, a sheet-column question that does not call extract, a search failure that calls search once, and report chat on a stated cell, a PDF fallback, advice, `out_of_context`, a rewritten follow-up, latest-question field mapping, and empty or too-long rewrite output | Fake steps or fake ports, never Azure |
| `tests/eval/` | The golden file on fakes, the path and refusal gate, the upload fixtures on fakes, the report-chat golden on fakes, and the MLflow logs | Fake ports, never Azure |
| `tests/jobs/` | A repeated index leaves one chunk set, a blob blip leaves one chunk set, three index failures then a retry skips finished stages, a second attempt is retrying and refuses a manual retry, the ninth delivery fails a running job without running, a completed or stopped job on that delivery stays, and the delivery before it still runs, a lost lock stops before the index write and the worker process abandons that message, a lost lock during analysis does not save the analysis, a redelivered intake says Retrying before its work, a schema failure does not retry the stage, two claims at once and one wins, a chat rate limit waits and then succeeds, a second delivery does not start an owned job, a deleted document stops the worker, a failed stage stays failed, a dead letter fails the job, a dead letter on start fails the job without reading the PDF, the worker log shares the enqueue trace id, a stated field, a not-stated field, a not-extracted field, a summary sentence dropped because it is not a passed quote, a search past two extra searches, a second analysis that does not re-index, a redelivery that keeps an analysis this job already wrote, a save during an unfinished analysis stage still running that stage, a working status that does not replace deleted, a delete during index or report that leaves no chunks and no report, a later delivery of a deleted document that clears the index and completes the message, intake and extraction assist making no model call, and the worker process calling `handle` once for one message | A fake queue, blob, index, search, and chat. No Azure |
| `frontend/board.test.js` and `frontend/report.test.js` | Board status, legacy failure guidance, stated previews, missing values and scenario comparability | Node’s test runner with local fixtures |
| `tests/http/` | Status codes, the error object in `02-product.md`, a 400 that does not advance the rate limit, `question_too_long`, `GET /compare` for an ISIN that is not a row, `GET /sheet` making no model call, an envelope with a forbidden field returning 400 without a model call, a signed-in subject accepted on `POST /upload`, a missing subject rejected there, `GET /sheet` with no subject, a rejected upload with no job, a stored PDF, an owner delete, a refused shelf delete, another user cannot delete, retry, or re-analyse, a silent running job fails on a board read and a fresh one stays, a stage that moved inside 15 minutes stays, and an older stage fails and keeps its progress, a failed card's column, a retry of that job, a second analysis, a later status read, ready fails when Postgres is down, `build_app` passing the stores and the delete callbacks only when `POSTGRES_HOST` is set, and report chat for the owner, another user, a missing report, a missing or unreadable report blob, a missing sibling report, a blob-store outage, a bad body, history limits, an apostrophe id, rewrite 400, and the separate chat cap | The pipeline, the sheet, the blob, and the signed-in subject replaced with fakes. No model call |
| `tests/mcp/` | Tool names and schemas, one local client call, and the public app having no MCP route | Fake embedder, search, and sheet. Never Azure |
| `tests/integration/` | Ingest and one live question, and a second claim of an owned job changing no row | Azure credentials. Skipped when the credentials are absent |

A test that needs two vendor services is an integration test. A unit test that imports `openai` or `azure` is in the wrong folder.

## When a module is too big

Split it when it has a second reason to change. Typical cases:

- A file imports two vendor SDKs.
- A function both calls the model and checks a quote.
- A function both parses a PDF and decides chunk boundaries.
- HTTP code builds a prompt or a search filter.

Do not split a module that still has one reason to change just to add a layer.
