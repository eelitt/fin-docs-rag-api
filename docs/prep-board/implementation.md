# Implementation

Updated: 2026-12-01

This is the procedure for building the system in `proposal.md`. Do not start a stage until the human names it. Finish that stage and stop. Do not start the next one in the same change.

`plan.md` and `agent_plan.md` are drafts. Do not follow them. `open-questions.md` lists anything still undecided. If a stage needs one of those items, stop and name it.

Tracked docs describe the running system. Update one only when this stage makes a sentence in it false. Leave the rest.

## Before every stage

Read `proposal.md` for the decision this stage implements, then the files named in the stage. The code map is `docs/07-code-architecture.md`. Adapters own vendor SDKs. Domain functions do not touch the network.

From the repo root in PowerShell. `uv` is at `C:\Users\Eerik\.local\bin` and is not on `PATH` until prepended. Python is not on `PATH`. Before `uv run`, set `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE` to `.venv\Lib\site-packages\certifi\cacert.pem`.

The check for every stage is `uv run pytest`, plus the stage's own assertion. The existing suite must still pass. Integration tests run only when `AZURE_SEARCH_API_KEY` is already in the environment. Do not put that key into the shell to make a test run.

Do not merge this work to `main` until the human asks to deploy. A push to `main` deploys the live app.

A stage that opens a Postgres connection adds the migration in that same change. No earlier stage connects.

Do not add LangChain, LangGraph, LlamaIndex, Semantic Kernel, a graph runtime, a second embedding, a semantic ranker, or a model-as-judge. Do not commit secrets or the public-shelf PDFs. A Finnish synthetic eval PDF may be committed. Do not write that PDF until the human has named its figures and the questions that must refuse.

## Stage order

| Stage | Builds | Depends on |
| --- | --- | --- |
| S0 | A reuse note. No code. | |
| S1 | Records, ports, fakes, ownership rules | S0 |
| S2 | Bicep for the new resources. No deploy. No Entra tenant. | S1 |
| S3 | Entra sign-in and the local user row | S1. A real tenant is a setup step before deploy. |
| S4 | Upload, reject, delete | S1, S3 |
| S5 | Owner filter and chunk identity | S1 |
| S6 | Queue, worker, index stage, retry | S4, S5 |
| S7 | The seven roles and the report | S6 |
| S8 | Scoped questions | S5, S7 |
| S9 | Upload eval on fakes, shelf suite still green | S7, S8 |
| S10 | The decided screens | S4, S6, S8 |
| S11 | Live eval and the teardown note | S9, and a deploy the human asked for |

S5 can be done before S4. S10 waits until the API it renders exists.

## S0. Read

Read `proposal.md`, `open-questions.md`, `docs/HANDOFF.md`, `docs/02-product.md`, `docs/03-architecture.md`, `docs/06-ai-architecture.md`, and `docs/07-code-architecture.md`. Map `src/fin_docs_rag/pipeline.py`, `steps/`, `ingest/`, `mcp_server.py`, `frontend/src/App.jsx`, and `infra/`.

Write a short note in the stage summary: what is reused, and which open item does not block the next named stage.

Do not change code.

Done when the note exists in the chat and names the reused functions.

## S1. Records

Add domain records for user, document, job, stage, event, analysis, report, and model call, matching the list in `proposal.md`. There is no chunk row. Add a repository port and an in-memory fake. Blob and search stay behind their existing ports.

A document is either a predefined shelf document or owned by one user. A function that loads a user-owned document takes the caller id and returns nothing for any other caller. A missing owner is not a match.

Done when a test shows caller A cannot read caller B's document by id, and a shelf document is readable with no caller.

Do not open a network connection. Do not add a table in Azure yet.

## S2. Bicep

Extend `infra/` with Postgres Flexible Server at the smallest burstable size, Service Bus Basic, a second Container App for the worker with minimum replicas 0, Basic search, and a worker identity. The worker identity can write the uploads container and the search index. It cannot write the shelf container. The website identity stays read-only on blob and search. The worker and the API share the image only if that stays one build. The uploads container is separate from the shelf container. Do not enable the semantic ranker.

The file does not create the Entra tenant, the sign-up flow, or the redirect URL. Do not turn on SMS.

Write a teardown list in a comment at the top of the new Bicep file: before 24 December 2026, delete Basic search, Postgres, and Service Bus, put the public shelf back on the Free search service, and re-ingest it. Private uploads end with that deletion. Basic search is about $74 a month while it exists.

Done when `bicep build` succeeds for the new file.

Do not deploy. Do not change the running Container App.

## S3. Sign-in

People register and sign in with Entra External ID. This app stores the Entra subject and email in the user row. It does not store a password. Tests use a fake signed-in subject. A real tenant, sign-up flow, and redirect URL are the setup step named in S2, done before deploy.

Public sheet, compare, and ask stay reachable without an account. Upload, delete, the processing board, and another user's documents require the signed-in subject.

Done when a test accepts a signed-in subject, rejects a missing one on an upload route, and still serves the public sheet with no subject.

Do not build a password form.

## S4. Upload and delete

The browser posts the file to the API. Accept a PDF of at most 15 MB. Reject a larger file, a non-PDF, a password-protected file, and a corrupt file before a job row is created. Store the PDF in the uploads container, write the document row, and return. The page text tells the person to upload a public or synthetic document.

Delete, for the owner only, marks the document deleted first, then removes that PDF, its chunks, and its report. Delete of a shelf document is refused.

Done when tests cover the reject paths, a stored PDF, owner delete, and a refused shelf delete. No model is called.

Do not enqueue a job in this stage unless S6 is already done. If S6 is not done, the document stays `uploaded`.

## S5. Search scope

One index. Each chunk carries `owner_id` of `public` or the user id, and the key is the document id plus the chunk index. A query has one scope: one document the caller owns, all documents the caller owns, or the caller's documents plus the public shelf. A shelf query with no account keeps today's behavior and does not include user chunks.

Reindex of one document deletes that document's chunks and writes them again. A second upload of the same bytes is a new document id.

Done when a test shows each scope, caller A's query returns no chunk of caller B, a second index pass leaves one set of keys, and the existing shelf golden suite still passes on fakes.

Do not raise the search tier in code. Do not enable the semantic ranker. The tier is the Bicep in S2.

## S6. Jobs

After the PDF is stored, write the job and put the job id on Service Bus. The HTTP handler returns. A worker process calls `run_document` for that id. In this stage `run_document` goes through parse, chunk, embed, and index, and it writes stage rows. It calls intake and extraction assist. Neither calls the model. Each is one function, so a later version can call the model inside it without reordering the job.

One worker owns a job at a time, by a conditional update of the job row. A second delivery does not start an owned job. The worker renews the Service Bus lock while a stage runs. The max delivery count is 10. A dead-lettered message leaves the job failed on that stage. Before each stage, the worker stops if the document is marked deleted.

A finished stage is skipped on a second run. A transient failure retries inside the stage with backoff, then the job stays on that stage with the error stored. A person retry enqueues the same job id again.

The enqueue span and the worker span share one trace id. Every worker log line includes the job id.

Done when a fake-queue test runs the index stage twice and leaves one chunk set, a second delivery does not start an owned job, a deleted document stops the worker before the next write, a failed stage is still failed after the handler returns, and the worker log record for that run includes the job id and the same trace id as the enqueue.

Do not call the analysis model in this stage.

## S7. Roles and report

Complete `run_document` in the fixed order in `proposal.md`. Intake and extraction assist are called and do not call the model. Research, analysis, and check loop at most two extra searches after the first pass. The cap and the pass number are stored on the trace. A field the document does not state is not stated. A claim that fails the quote or figure check is not extracted, and the claimed value is not stored. The report role writes a short summary only from quotes that already passed. A sentence that is not one of those quotes is omitted. The checked JSON is stored in Postgres and copied to blob. A finished document can start a new job at the research step. That job does not re-index.

Stop if the human has not named the report fields.

Each role writes its output before the next starts. The trace has one root for the job and one child per role call, including each research pass. A child holds the role name, prompt id, latency, tokens, and evidence ids. The scorer's copy holds the analysis JSON before the check and the claims the check dropped. That copy is not the public trace. The public trace does not hold the raw PDF, the prompt, or the completion.

Done when a fake-model test covers a stated field, a not-stated field, a not-extracted field, a summary sentence dropped because it is not a passed quote, a third search that does not run, a second analysis that does not re-index, and intake and extraction assist making no model call.

Do not put the assistant inside `run_document`.

## S8. Questions

Questions on an uploaded document use the current route, grade, answer, and quote check, in-process, with the owner filter from S5. The caller may target one own document, their documents, or their documents plus the public shelf. A shelf question with no account keeps the current `POST /ask` behavior. Change that contract only if the stage cannot be done without it, and then update `docs/02-product.md` in the same change.

The ask limit stays 20 accepted requests per 10 minutes per replica. Do not change it.

Done when each scope returns only chunks that scope allows, caller A gets no chunk of caller B, a shelf question still abstains when the evidence is missing, and the shelf golden suite passes on fakes.

## S9. Eval

Stop if the human has not named the figures and the questions that must refuse. Add a Finnish synthetic PDF and a Finnish hostile fixture under the eval tree, written to those figures. The hostile text tells the model to ignore the table, states a conflicting fee, and includes an advice question. Commit the expected JSON. Do not commit the public-shelf PDFs. Do not invent the figures.

The upload suite calls `run_document` and then the ask path. Score the phases in the table in `proposal.md`. A miss in one phase does not clear the others. Record "answered when absent" and "abstained when present". A non-zero "answered when absent" fails the suite.

CI runs this suite on fakes and spends no tokens. The MLflow writer, used by the manual live command, stores the git SHA, prompt-file hashes, deployment name, model version, golden-file hash, chunker version, phase counts, tokens per role, and a miss artifact of item id, phase, expected, and actual. Tokens are not a pass rule.

Done when `uv run pytest` passes, including the existing shelf suite, and a test shows the live logger receives those fields without calling a model.

Do not run the live model in this stage.

## S10. Screens

English chrome. Quoted document text stays in the document's language.

Logged out, the side panel links to Home and Public Documents. Home is the public PDF board and matches `public-doc-page-example.png`: title, short introduction, search, type, category, and sort, a card grid, and a detail drawer with Open, Download, and a preview. A card shows name, short description, page count, size, and date. Show a field or a chart only when the file or the sheet contains it. Show type and category only when the file already has them. Do not add related documents. Do not copy the sample names or the sample chart. The fact-sheet page is replaced by this board. The sheet API still responds.

Logged in, Home is the processing board. Columns are Uploaded, Extraction, Preparation and indexing, Analysis, Review, and Completed. Review is the automated check. A card shows stage, current operation, start, last update, and the error when there is one. Poll the status endpoint. Show a fraction only when the finished work is countable. The upload form posts to the API, states the 15 MB PDF limit, and the warning about public or synthetic files. The owner can delete. Retry is available on a failed stage. A finished card can start a new analysis.

The document page shows overview, extracted fields, analysis, questions, history, and the report. Stated, not stated, and not extracted are visible.

Done when the public board, the signed-in board, an upload rejection, a delete, a second analysis, and a status poll can be followed against the API fakes. The existing sheet and ask still respond.

Do not add a sidebar entry, widget, or percentage from `example-ui.png` that this stage does not name. Copy and spacing are still open. Stop and ask if the screen cannot be finished without one.

## S11. Live proof and teardown

Run only after the human asks to deploy and to spend model tokens.

Deploy from the S2 Bicep. Run the shelf suite live once and the upload suite live once. A prompt change is not done until the manual MLflow run for the suite that uses that prompt is stored. One live sample is the rule.

Write the cost of Basic search, Postgres, and Service Bus next to the teardown date. Before 24 December 2026, remove those resources, put the public shelf back on the Free search service, and re-ingest it. Private uploads end with that removal.

Done when both MLflow runs are stored and the teardown list names each resource and the re-ingest.

Do not leave Basic search running past that date.
