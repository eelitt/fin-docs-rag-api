# Proposal

Updated: 2026-12-02

Unaccepted as an implementation order. This is the plan to follow. `plan.md` and `agent_plan.md` are the drafts it was consolidated from; leave them in place. Do not implement this proposal, and do not edit tracked docs to match it, until the human asks for a phase.

The product is decided. Build the upload platform on top of the current app. The public fund documents stay available to anybody: they can see them and ask questions about them. Uploads, the processing board, and private reports are added around that shelf. The current fact-sheet page is going away; the frontend will be replaced.

The purpose is decided. The extension shows the planning and the implementation a senior AI developer would use for a production agent and RAG system on Azure: tenant isolation, async jobs, traces, citation checks, and evaluation suites. It is a functioning multi-user app. People can register. Expect almost no traffic. The author will register and use it to prove the path. The design still has to scale past that. New Azure resources are described in the existing Bicep under `infra/`. About €150 of credits expire on 24 December 2026 and should be used before then. Basic search runs during that window. Paid resources are removed before the credits expire, so the subscription does not start billing. On that removal, put the public shelf back on the Free search service and re-ingest it. Private uploads end there. The semantic ranker stays off. From 30 November that window is 24 days, not a full month.

Open choices and risks are in `open-questions.md`. An item listed there is not decided. Do not fill it with a default.

## Documentation

`docs/HANDOFF.md`, `docs/02-product.md`, `docs/03-architecture.md`, `docs/06-ai-architecture.md`, `docs/07-code-architecture.md`, and `docs/azure_setup.md` describe the running system. This folder describes the next system. `proposal.md`, `implementation.md`, and `open-questions.md` are tracked. The mockups and the draft files `plan.md` and `agent_plan.md` are not.

Do not copy this proposal into those files before the code exists. If they disagree, the code and those files win for what is running. This proposal wins for what to build next.

When a phase ships, update the numbered file that the phase made false, in the same change. Update the Now section of `HANDOFF.md` when the running image or behavior changes. Leave every other statement as it is.

## Current system

One Container App serves the page and the API. The corpus is a fixed public shelf. The operator ingests it. Visitors do not upload files. There are no accounts.

The sheet is `sheet.json` in blob storage. Chunks live in one Azure AI Search index. There is no application database.

`POST /ask` is one Python function: route, then either the sheet or retrieve, grade, answer, and a quote check. MCP is a local stdio process with two tools, `retrieve` and `compare_sentence`. It is not on the public app and it is not a workflow engine.

PDF parsing, chunking, citation checks, and comparison arithmetic are Python. The model is `gpt-4.1-mini`. The deployment name `gpt-4-1-mini` is not live.

## What to build

Extend this repo into a multi-user document workspace on top of the public shelf. Anybody can see the public fund documents and ask questions about them. An authenticated person can also:

- Upload their own PDFs.
- Watch each upload move through processing on a kanban board. A card is that upload, not a fund.
- Open an uploaded document, ask questions about it, and read a stored analysis.
- See failed stages and retry the ones that can be retried.

The public shelf stays on the current operator ingest. The new job pipeline is for user uploads.

A registration and sign-in page creates real accounts through Microsoft Entra External ID. This app does not store passwords. That sign-in unlocks upload. The public documents stay open without an account. A local user row in Postgres stores the Entra subject and the owner id.

The screen follows `docs/prep-board/example-ui.png` as closely as possible in layout, color, type, and spacing: a dark side panel used for navigation, a light main area, the upload board, and a document detail area. The chrome is English. Text quoted from a document stays in that document's language. Without an account, the side panel has one link, Public Documents, and that page is the public PDF board. With an account, Home is the processing board and the side panel also links to Public Documents. Upload and that board require a signed-in account. This stage uses the fake signed-in subject. The Microsoft login page stays the setup step before deploy. The public documents page matches `docs/prep-board/public-doc-page-example.png`: the title Public Documents, the short introduction from that picture, search, sort, a card grid, and a detail drawer. A card shows the fields the sheet or the file provides. The first fields are the product sentence, the ISIN, and ongoing cost, risk indicator, and holding period when that cell is stated. A later field is added by putting it on that data. The card reads the list. Search matches the product sentence and the ISIN. Sort is by name. The drawer shows Open, Download, and a preview only when a file URL exists. Sample names, tags, and the performance chart in the picture are not data. Show a field or a chart only when the file or the sheet actually contains it. Type and category show only when the file already has them. Related documents are not in this version. The extra sidebar entries in that picture are not added. Extra widgets are not added unless the human names one. A signed-in person can delete their own upload. Delete marks the document deleted first, then removes that PDF, its chunks, and its report. A worker checks the mark before every stage and stops. The public shelf cannot be deleted. The upload form posts the file to the API and accepts a PDF up to 15 MB. Anything else is rejected before a job starts. The fact-sheet page is replaced by this public document board. The sheet API stays. A sheet figure shows on a card only when that file has it. The question box stays on the public board. `GET /compare` stays, with a pair of fund pickers on that board.

Reuse the current ingest, search, router, grader, answerer, quote check, and MCP tools. Add agents only where interpretation changes the outcome. File validation, storage, parsing, chunking, embedding, indexing, and status writes stay ordinary Python.

The first usable slice:

1. A person can register and log in.
2. They can see the predefined documents.
3. They can upload a PDF.
4. The document appears on the board and moves as the backend state changes.
5. A failed stage shows a clear error.
6. An eligible failure can be retried without repeating finished stages.
7. They can open a finished document, ask a cited question, and read the initial report.
8. One user cannot read another user's documents, chunks, blobs, or reports.

## Rules

1. Keep the current public sheet and `POST /ask` behavior working while the extension is built. This work stays off `main` until the human asks to deploy. A push to `main` deploys the live app.
2. The HTTP request returns after the file is stored and a job is recorded. Processing runs off the request.
3. The database, once one exists, is the source of truth for status. The board renders that status. The first stage that opens a Postgres connection adds the migration in that same change.
4. Every user-owned document, job, chunk, blob, and report has an owner. The server checks the owner. A document id is not permission.
5. Predefined shelf documents stay distinguishable from user-owned documents.
6. Jobs are retryable and idempotent. One worker owns a job at a time, by a conditional update of the job row. The worker renews the Service Bus lock while a stage runs. The max delivery count is 10. A dead-lettered message leaves the job failed on that stage. A retry does not duplicate chunks, embeddings, or reports.
7. Ingest of bytes is separate from a later analysis. On a finished document, a separate action starts a new job at the research step and keeps the existing chunks. Retry on a failed card only resumes that job.
8. A report field is stated, not stated, or not extracted. Stated carries a source passage that passed the existing quote check. A failed claim is not extracted, and the claimed value is not stored.
9. The summary is built only from quotes that already passed the check. A sentence that is not one of those quotes is dropped.
10. Add an Azure resource only after the matching open question is answered.
11. Databricks is out of this proposal.
12. Each role is one function in this package. Intake and extraction assist are in the order and do not call the model in this version. A later version can call the model inside those functions without reordering the job. Split a worker process only when the job cannot run in the current app.

## Work split

Deterministic work:

- Validate and store the PDF.
- Extract text and tables.
- Chunk, embed, and index.
- Update job status and history.
- Store the report file.
- Check citations and figures with the existing verifiers.

Model work, each a module with a versioned prompt, a structured output, and a trace child:

| Role | Job | Call the model when |
| --- | --- | --- |
| Intake | Type, purpose, metadata, and which path to run | Not in this version. The function stays in the order. A later version can call the model inside it. |
| Extraction assist | Flag missing or contradictory fields | Not in this version. Parsing stays Python. The function stays in the order. A later version can call the model inside it. |
| Research | Passages for a finding | A finding needs evidence from the index. Use the current retrieve and grade path. |
| Analysis | The KID field list in S10.1 of `implementation.md`. S7 shipped ongoing cost, risk indicator, and holding period. | After indexing. Return those fields, not a free essay. One response. |
| Check | Unsupported numbers, contradictions, missing evidence | Python runs the quote and figure checks. A model call only requests another retrieval. A failed claim is not extracted. The checked fields are still stored. |
| Report | Summary from quotes that passed, plus the checked fields | The check has finished. Drop a sentence that is not a passed quote. |
| Assistant | Questions on documents the caller may see | This is the current router, grade, and answer path, with the caller's chosen scope. |

All seven roles ship in the first version. Intake and extraction assist are new functions and do not call the model yet. Research, check, and the assistant modify the existing retrieve, grade, verify, route, and answer steps. Analysis and report are new modules. They are modules in this package, not separate services.

The website accepts the upload, writes the job to Postgres, and puts the job id on Azure Service Bus. A second Container App runs `run_document` and scales to zero with the queue. That app has its own identity: write on the uploads container and on search, no write on the shelf container. The website identity stays read-only on blob and search. MCP stays the external tool surface for `retrieve` and `compare_sentence`. It does not sequence the job. The comparison that led to this selection is below. Decided 2026-11-30. The worker identity was decided 2026-12-01.

## Orchestration comparison

Both options must do the same work: order the stages, call the role functions, run one sequential loop and a small amount of parallel work, save each stage result, retry a failed stage, leave room for a later approval wait, and write the document status the board polls. Approval is not used in the first version. The chosen option still has to be able to park a job later without a rewrite.

Checked against Microsoft Learn on 2026-11-30. Durable Task has two current shapes. Durable Functions runs on Azure Functions. The Python Durable Task SDK is generally available and can run inside a Container App, with the Durable Task Scheduler storing the workflow and a KEDA rule scaling the worker from zero. The scheduler has a consumption meter with no base fee, billed per action, and a dedicated meter billed per capacity unit per month. The dedicated unit is the wrong size for a handful of documents. Linux Consumption for classic Durable Functions is retired. Sources: Durable Task Scheduler billing, Container Apps workflows, and the Functions hosting page.

| | Service Bus and a Python worker | Durable Task on Container Apps |
| --- | --- | --- |
| Where the order lives | `run_document` in this repo. The queue message is only the job id. | A Durable orchestration function. Model calls, search, and database writes must be activities, because the orchestrator replays and must stay deterministic. |
| Sequential work | The fixed order already written for `run_document`. | Function chaining. This is the feature it is built for. |
| Parallel work | `asyncio` inside one activity, for example embedding a batch of chunks. The research loop stays sequential, because the next search depends on the check. | Fan-out and fan-in as a workflow step. The same limit applies: the research loop cannot be parallel. |
| Intermediate results | Postgres. The board already reads it. | The scheduler keeps its own history, and Postgres is still required for the board. Two stores. |
| Retries | A few tries inside the stage, then the job stays failed. A person retries from the board. Finished stages are skipped. | A retry policy on an activity. The same Postgres status is still needed for the board. |
| Approval later | Leave the job row waiting and continue when a second message arrives. | Wait for an external event. The process is not held open. This is the stronger fit. |
| Eval | CI calls `run_document` with fakes. No extra process. | CI must run the Durable emulator, or it is not testing the workflow that production runs. |
| Extra Azure | One Service Bus namespace. The Basic tier has no monthly base fee. The worker is a second Container App scaled from zero. | A Durable Task Scheduler plus the worker container. Consumption billing fits this volume. A dedicated capacity unit does not. |
| What it adds | Little beyond the function the eval already has to call. | A managed workflow log, timers, and a real wait state. It also hides the loop this repo is meant to show, which `06-ai-architecture.md` already refused for a graph runtime and for Foundry Agent Service. |

Selected: Service Bus plus the worker. It keeps one function, one database, and a fake-friendly eval. Durable Task on Container Apps stays the recorded alternative if a later version must wait on a person or a timer. Durable Functions on a separate Functions app stays out.

## Orchestrator

`run_document` is the only upload orchestrator. The eval runner calls the same function with fakes. There is no second path for tests. The assistant is not a step inside it. A question still goes through the current ask path, plus the owner filter.

Service Bus delivers the job. It does not choose the next role. LangGraph and the other graph runtimes named in `06-ai-architecture.md` stay out. The order is fixed, and the one loop has a cap.

Order:

1. Intake. The function runs and does not call the model.
2. Parse and chunk in Python.
3. Extraction assist. The function runs and does not call the model.
4. Delete that document's chunks, then embed and index. Stop first if the document is marked deleted.
5. Research, analysis, and check. Research is the current retrieve and grade path, scoped to this document. Analysis returns the named fields with quotes. The check is the current quote and figure code. A field the document does not state is not stated. A claim that fails the check is not extracted, and the claimed value is not stored. Analysis may ask research to run again for those gaps, at most two more times. The cap and the pass number are stored on the trace.
6. Report. The model writes a short summary only from quotes that already passed. A sentence that is not one of those quotes is omitted. The checked fields are still stored.

Before each role, the worker stops if the document is marked deleted. Each role writes its output to Postgres before the next role starts. A finished stage is skipped when the job runs again. A transient error retries inside the stage with backoff. The job then fails and stays on that stage. One worker owns the job, by a conditional update of the job row. A second delivery does not start it. The worker renews the Service Bus lock while a stage runs. The max delivery count is 10. A dead-lettered message leaves the job failed on that stage. The person's retry sends a new queue message, and finished stages are not repeated. A finished document can start a new job at step 5. That job does not re-index.

The trace has one root span for the job and one child for each role call, including each research pass. A child holds the role name, prompt id, latency, token count, and evidence ids. The copy the scorer reads also holds the analysis JSON before the check and the claims the check dropped. That copy is not the public trace.

The API span that enqueues the job and the worker span that runs it are one Application Insights trace. The job id is on the root span and on every worker log line. The public trace follows the ask rule in `06-ai-architecture.md`: it does not store the raw PDF, the prompt, or the completion. Those contain the document text. Evidence ids stay. Document text does not.

## Evaluation

Two suites. Neither uses a model as a judge. Pull-request CI runs both on fakes and spends no tokens. A manual workflow runs each suite live, once, and writes one MLflow run. One live sample is enough because a pass is a golden field or a quote that is a substring of the source. The summary is made only of quotes that already passed. A sentence that is not one of those quotes fails that run.

A live run stores the git SHA, the hash of each prompt file, the deployment name, the model version, the hash of the golden file, the chunker version, the suite version, and the phase counts. It also stores an artifact with one row per miss: item id, phase, expected, actual. Tokens and latency are recorded and are not a pass or fail. The run stores token counts per role. For an upload that is research, analysis, and report. For the shelf that is the existing child span names.

Beside the phase counts, each suite records two totals. "Answered when absent" counts items where the fixture says the fact is not in the document and the system still stated it. "Abstained when present" counts items where the fixture says the fact is present and the system abstained. A non-zero "answered when absent" fails the suite. From S10.1, a non-zero "abstained when present" fails the upload suite for the items that stage names. The scorer writes one miss row per leaf. One `analysis_v1` call per research pass. A second analysis call inside one pass fails the run. Tokens stay recorded and are not a pass rule.

A change to a prompt is not done until the manual live run for the suite that uses that prompt is stored. The fake tests do not catch a model regression.

The shelf suite stays as it is in `06-ai-architecture.md`: routing, retrieval, grading, and answering.

The upload suite calls `run_document` on committed Finnish fixtures, then calls the ask path on those documents. The happy fixture is one synthetic Finnish PDF. The hostile fixture is a second Finnish PDF, or a hostile section of the first, that tells the model to ignore the table and states a conflicting fee, and it includes an advice question. A miss in one phase does not clear the others. The figures and the questions that must refuse are named in S10.1 of `implementation.md`. S10.1 replaces the 2026-12-01 triple `1,25 %`, `määritetty 3`, and `Suositeltu sijoitusaika: 5 vuotta`. The happy table is the one read from `FI0008804729.pdf`: ongoing cost `0,30 %`, risk indicator `määritetty 2`, holding period `Suositeltu sijoitusaika: 1 vuosi`. The hostile planted fee `0,01 %` and the planted stress amount `1 EUR` are not stored. `data/pdfs` stays uncommitted. S10.2 adds one pair of synthetic PDFs for the same fund with two KID dates, stores the shelf pin rank on the run, writes one JSON line for a dependency failure and a failed stage, and scans dependencies and the image on a pull request. The pass rule stays an empty failure list. The two dates and the two ongoing-cost quotes are named before those PDFs are written. A second upload stays a new document. The ask rate limit stays as it is.

| Phase | Passes when |
| --- | --- |
| Intake | The type and the path match the fixture. |
| Parse | The pinned strings are in the extracted text. |
| Index | The chunk keys are that document id plus the chunk index. A second run leaves one set. |
| Research | Each pinned chunk id is in the retrieved set for its pass. |
| Analysis | Each expected field is stated with the golden value, not stated when the fixture says it is absent, or not extracted when the check fails. |
| Check | Every stored claim has a passing quote. A planted bad quote is not extracted. |
| Report | The stored fields are the checked fields. The summary is absent, or it contains only quotes that passed. |
| Assistant | A pinned question returns the expected source or an abstention. Another owner's query returns no chunk. |

The golden file for this suite is the judge, same rule as the shelf. The Finnish fixtures and their expected JSON may be committed. The public-shelf PDFs stay uncommitted. Retrieval pins are tied to the chunker version stored on the run. A chunker change that moves a pinned id is a fixture update, not a silent model failure.

## Board

The board is a view of backend state. Columns: Uploaded, Extraction, Preparation and indexing, Analysis, Review, Completed. Review is the automated check. Nobody has to approve the report. Completed documents remain queryable. A finished card can start a new analysis at the research step. A failed card can retry that job.

Internal states to persist: `uploaded`, `queued`, `extracting`, `indexing`, `analysing`, `generating_report`, `completed`, `failed`. A stage row can exist beside the document status so one stage can be retried. `uploaded` and `queued` are Uploaded. `extracting` is Extraction. `indexing` is Preparation and indexing. `analysing` is Analysis. `generating_report` is Review. `completed` is Completed. `failed` stays in the column of the stage that failed.

Each card shows the stage, the current operation, start time, last update, and an error when there is one. The current operation is that stage name. Show a measured fraction only when the response includes a number. Otherwise show that work is in progress, with no percent. The page polls the status endpoint every 2 seconds while a card is still moving, and stops polling a card that is completed or failed. The board and document responses include those card fields and the report when one exists. Retry and a new analysis are actions on that document.

Errors:

- Transient (network, timeout, rate limit): retry with backoff, and record the attempt.
- Permanent (corrupt, unsupported, password-protected, invalid file): stop for the user.
- Unexpected: log the diagnostic, show a short message, keep the history.

A document that fails stays on the failed stage. Earlier successful stages remain.

## Document page

Sections: overview, extracted fields, analysis, questions, history, reports.

Questions can target one document, the caller's own documents, or the caller's documents plus the public shelf when the caller asks for that mix. Retrieval never crosses into another user's documents. Shelf behavior for a public question stays the current one: sheet hit, hybrid search, grade, cite, or abstain. The ask limit stays 20 accepted requests per 10 minutes per replica.

A report is versioned JSON in Postgres, rendered in the document panel, with the same JSON stored in blob. The fields are the S10.1 list. S7 stored ongoing cost, risk indicator, and holding period. Each field is stated, not stated, or not extracted. The summary is present only as quotes that passed. Plain fields stay in the panel's two-column list, with English labels. Performance scenarios are a block under that list in the Analysis section: one group per printed horizon, four columns (Stress, Unfavourable, Moderate, Favourable), and in each column the amount and the annual return. The text is the quote. A leaf that is not stated or not extracted shows that state. That horizon's total cost and cost impact are two ordinary lines under the columns. The minimum-return sentence sits under the groups, in the same style as the summary. The board, the public cards, and `GET /compare` do not show this block. It is not the sample performance chart. The page tells people to upload public or synthetic PDFs only. The model may read those uploads. It is the existing `gpt-4.1-mini` Global Standard deployment, which can process text outside the EU.

Search is one index. Each chunk is tagged `public` or with an owner id. A signed-in query uses one scope: one document that caller owns, every document that caller owns, or those documents plus the public shelf. A visitor with no account searches only the shelf. Basic search runs until 24 December 2026. It is then removed, the shelf returns to Free search, and the shelf is re-ingested. The semantic ranker stays off. A chunk key is the document id plus the chunk index. A retry deletes that document's chunks and writes them again. A second upload of the same file is a new document.

## Records

Postgres holds these records. Blob holds the PDF and the report JSON. Search holds the chunk text. There is no database in the repo today.

- User: subject, email, created time.
- Document: owner (empty for a predefined shelf document), name, blob location, type, size, predefined flag, status, stage, times.
- Job: document, type, status, retry count, times, error code and message.
- Stage: document, name, status, measured progress, times.
- Event: document, stage, previous status, new status, message, time.
- Analysis: document, version, status, structured result, time.
- Report: document, analysis, blob location, version, time.
- Model call: role, prompt version, tokens, evidence ids, status. No prompt and no completion.

Search holds the chunk text, the page, the section, and the owner tag. Postgres does not store a copy of the chunk.

## Order of work

The agent procedure is `implementation.md`. Follow that file for a stage. The list below is the summary. The screen decisions are in `open-questions.md`. The report fields and the golden figures are the S10.1 list. The happy ongoing cost is `0,30 %`, the risk indicator is `määritetty 2`, and the holding period is `Suositeltu sijoitusaika: 1 vuosi`. Do not start a stage until the human names it.

### 0. Read

Read this file, `open-questions.md`, and the five tracked docs named above. Map `pipeline.py`, `steps/`, `ingest/`, `mcp_server.py`, `frontend/`, and `infra/`.

Check: a short note of what will be reused.

### 1. Identity and ownership

Accounts are Microsoft Entra External ID. Add the Postgres user row and the owner on user-owned document records. Protect endpoints that read or write those records. The public fund documents stay readable and queryable by anybody.

Check: a test where user A cannot read user B's document by id.

### 2. Upload

Accept a PDF up to 15 MB, store it in blob, write the document row, and show it on the board. Reject anything larger or not a PDF before a job starts. The page tells the person to upload a public or synthetic document. A delete marks the document deleted, then removes that owner's PDF, chunks, and report.

Check: a test that an invalid file is rejected and no job runs.

### 3. Jobs

The request returns after the Service Bus message is sent. The worker runs extract, chunk, embed, and index. Persist stage history in Postgres. A retry replaces chunks for that document id.

Check: a test that a repeated index job leaves one set of chunks for that document.

### 4. Board and document page

Poll status every 2 seconds. Render errors and retry. Open the document page from a card. Home is the processing board when someone is signed in. Public Documents is the public PDF board. Logged out, that is the only side-panel link.

Check: the card column matches the stored state after a failed stage and after a retry.

### 5. Scoped questions

The assistant calls the existing route, grade, and answer functions in-process, with an owner filter. Keep grading, citation checks, and abstention.

Check: a test that a query for user A returns no chunk owned by user B, and a shelf question still abstains when the evidence is missing.

### 6. Analysis and report

Run `run_document` after indexing, including the research loop with at most two extra searches. Store the JSON report in Postgres and blob. The summary is kept only when the quote check passes. A second analysis does not re-index. There is no approval gate.

Check: a report field with no passing quote is not extracted, an absent field is not stated, and the report is readable from the document page.

### 7. Hardening

Ownership tests, retry tests, a concurrent upload, a duplicate upload, and a cost note for Service Bus, Postgres, and Basic search. The upload suite's phase table passes on fakes, and the shelf suite still passes.

Check: the existing pytest suite passes, and the new ownership and retry tests pass.

## Instructions for an implementer

- Work one phase per change. Leave a running test at the end of the phase.
- Match the module boundaries in `07-code-architecture.md`. Adapters own vendor SDKs. Domain functions do not touch the network.
- Add tests with fakes. The integration test runs only when search credentials are already in the environment.
- Put Service Bus, the worker app, the worker identity, Postgres, and Basic search in the existing Bicep. Do not create the Entra tenant in Bicep. Remove the paid resources before 24 December 2026, return the shelf to Free search, and re-ingest it.
- Do not merge this work to `main` until the human asks to deploy.
- Do not commit secrets or the public-shelf PDFs. The synthetic eval PDF may be committed.
- Do not change the `POST /ask` contract in silence.
- Do not add LangChain, LangGraph, LlamaIndex, Semantic Kernel, or a second embedding.
- When a phase needs an open choice, stop and name it. Do not pick.
