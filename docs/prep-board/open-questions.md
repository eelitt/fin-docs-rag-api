# Open questions

Updated: 2026-12-01

The choices under Answered are closed. `proposal.md` follows them. The items under Still open are not decided. Do not fill them with a default.

## Answered

### Product

Build the upload platform on top of the current app. The public fund documents stay documents anybody can see and ask questions about. User accounts, PDF upload, the processing kanban, private questions, and stored reports are the new layer. The frontend will be replaced. Decided 2026-11-30.

### Cards and the public shelf

A kanban card is an uploaded file moving through processing. The public funds stay a shared library in the new frontend, loaded by the current operator ingest (`ingest index`, then `ingest sheet`). The job pipeline is for user uploads.

### Public access

Seeing and querying the public funds does not require ownership. Uploads require an Entra External ID account.

### Purpose

Show a production-ready agent and RAG architecture on Azure, including evaluation. It is a functioning multi-user app: people can register, and each account's uploads stay private. Expect almost no traffic. The author will register and use it to prove the path. Scalability is still part of the design. Decided 2026-11-30.

### Cost and infra

About €150 of Azure credits expire on 24 December 2026 and are there to be used. Basic search, about $74 a month while it exists, runs during that window. Paid resources are removed before the credits expire so billing does not continue. From 30 November the window is 24 days, not a full month. New resources go in the existing Bicep under `infra/`. Search today is the Free sku in that Bicep. Decided 2026-11-30. The job queue, database, and search filter below are also decided.

### Accounts and the first screen

People register and sign in with Microsoft Entra External ID. This app does not store passwords. That account unlocks upload. Public documents stay open without an account. One user cannot read another user's uploads. The local user row lives in Postgres. The layout roughly follows `example-ui.png`: dark side panel, light board, pipeline columns, document detail. The side panel has two destinations. One is the current public documents. The other is upload and the kanban. The mockup's extra menu entries are not a requirement. Decided 2026-11-30. Copy and spacing stay open. Extra widgets are not added unless the human names one.

### Jobs

Azure Service Bus carries the job id. A second Container App runs `run_document` and scales to zero with the queue. Durable Task on Container Apps was compared and not selected. Durable Functions on a separate Functions app is out. The comparison is in `proposal.md`. Decided 2026-11-30.

### Records

Azure Database for PostgreSQL holds users, jobs, stages, and the report JSON. Blob holds the PDF and a copy of that JSON. Search holds the chunks. Delete Postgres before the credits expire on 24 December 2026. Decided 2026-11-30.

### Search scope

One index. Each chunk is tagged public or with an owner id. Basic search runs until 24 December 2026. Decided 2026-11-30. Who a query may include, and the return to Free search, are the later items.

### What may be uploaded

The model may read an upload. The page tells people to upload public or synthetic PDFs only. The model stays `gpt-4.1-mini` Global Standard. Decided 2026-11-30.

### Review

No person approves the report. The quote and figure checks block an unsupported claim. The uploader can read the result and run it again. Decided 2026-11-30.

### Report

Versioned JSON in Postgres, shown in the document panel, with the same JSON stored in blob. No PDF. Decided 2026-11-30.

### Board refresh

The page polls a status endpoint. Decided 2026-11-30.

### Tools

The worker calls the existing Python functions in-process. MCP stays an external client for `retrieve` and `compare_sentence`. Decided 2026-11-30.

### Roles

All seven roles ship. Where one already exists, modify it. Intake is new. Extraction assist, research, check, and the assistant adapt extract, retrieve, grade, verify, route, and answer. Analysis and the report writer are new modules in this package, not new services. Decided 2026-11-30. Intake and extraction assist do not call the model in this version. See the later item.

### Proof

Keep the public-shelf golden set. Add a Finnish synthetic PDF and a Finnish hostile fixture that can be committed. Score the upload phases, citations, abstention, and the case where another owner sees no chunks. A non-zero "answered when absent" fails the suite. Decided 2026-11-30. The live-run record, the miss artifact, per-role tokens, the single-sample rule, and the prompt-change rule are in `proposal.md`.

### Retry

A chunk key is the document id plus the chunk index. A retry deletes that document's chunks and writes them again. Uploading the same file again creates a new document. Decided 2026-11-30.

### Research loop

Research runs, analysis writes fields, and the check drops a bad claim. Analysis may ask research to search again for the gaps, at most two more times. The cap and the pass number go on the trace. An absent field is not stated. A failed claim is not extracted. Decided 2026-11-30. The word "unknown" was replaced on 2026-12-01.

### Report prose

The report role writes a short summary from quotes that already passed the check. Any other sentence is dropped. The checked fields are still stored. Decided 2026-11-30. The summary rule was narrowed on 2026-12-01.

### Documentation

Tracked docs describe the running system. `proposal.md` describes the next system. A tracked doc is updated only in the change that makes one of its statements false. Decided 2026-11-30.

### Job trace

The API span that enqueues a job and the worker span that runs it are one Application Insights trace. The job id is on the root span and on every worker log line. The public trace does not store the raw PDF, the prompt, or the completion. The scorer's copy is separate. Decided 2026-11-30.

### Orchestrator and upload eval

`run_document` is the only upload orchestrator. The worker and the eval runner call it. The assistant stays on the ask path. The upload suite is scored in phases by a golden file, on fakes in CI, and live only in a manual MLflow run. No model is the judge. The phase table is in `proposal.md`. Decided 2026-11-30.

### Search after the credit window

On 24 December 2026, delete Basic search, Postgres, and Service Bus. Put the public shelf back on the Free search service and re-ingest it. Private uploads end with that deletion. The semantic ranker stays off. Decided 2026-12-01.

### What Postgres stores

Postgres does not store chunk text. Search holds the chunks. Postgres stores one row per model call: role, prompt version, tokens, evidence ids, and status. That row does not store the prompt or the completion. Decided 2026-12-01.

### Who a question may see

A signed-in person chooses one scope: one of their documents, all of their documents, or their documents plus the public shelf. Another person's documents are never included. A visitor with no account searches only the public shelf. Decided 2026-12-01.

### Intake and extraction assist

Both roles ship as functions in the fixed order. This version does not call the model from either one. A file is a normal PDF, or it is rejected before a job starts. Parsing stays Python. A later version can call the model by changing the body of that function. The order does not change. Decided 2026-12-01.

### Report outcomes

A report field uses the sheet's three outcomes: stated, not stated, and not extracted. The summary is built only from quotes that already passed the check. A sentence that is not one of those quotes is dropped. The field list for the first test PDF is still open. Decided 2026-12-01.

### Run analysis again

On a finished document, a separate action starts a new job at the research step and keeps the existing chunks. Retry on a failed card only resumes that job. Decided 2026-12-01.

### Delete while processing

Delete marks the document deleted first. The worker checks that mark before every stage and stops. The PDF, its chunks, and its report are still removed. Decided 2026-12-01.

### One worker per job

One worker owns a job at a time, by a conditional update of the job row. The worker renews the Service Bus lock while a stage runs. The max delivery count is 10, the Service Bus default. A dead-lettered message leaves the job failed on that stage. Decided 2026-12-01.

### Database schema

The first stage that opens a Postgres connection adds the migration in that same change. No earlier stage connects. Decided 2026-12-01.

### Merging to main

This work stays off `main` until the human asks to deploy. A push to `main` deploys the live app. Decided 2026-12-01.

### Worker identity

The worker has its own identity. It can write the uploads container and the search index. It cannot write the public shelf. The website identity stays read-only on blob and search. Decided 2026-12-01.

### Sign-in and Bicep

The Bicep creates Postgres, Service Bus, the worker app, Basic search, and the worker identity. It does not create the Entra tenant, the sign-up flow, or the redirect URL. Those are a setup step before a real sign-in. Tests use a fake signed-in user until then. Decided 2026-12-01.

### Expected answers

The human names the figures and the questions that must refuse before the test PDF is written. The PDF matches those figures. Decided 2026-12-01. The figures themselves are still open.

### Ask limit

The current limit stays: 20 accepted requests per 10 minutes, per replica. It is a demo limit. It is not per person, and it resets when that replica shuts down. Decided 2026-12-01.

### Public page

The sheet API stays. The fact-sheet page is replaced by the public document board. A sheet figure shows on a card only when that file has it. Type and category show only when the file already has them. Related documents are not in this version. Extra widgets from `example-ui.png` are not added unless the human names one. Decided 2026-12-01.

## Still open

### Copy and spacing

Copy and spacing on the signed-in processing board are not decided. The screens stage stops if it cannot finish without that choice.

### Report fields

The human names the fields in the first upload report before the roles stage. Do not invent the list.

### Golden figures

The human names the figures in the synthetic PDF, and which questions must refuse, before the eval stage. Do not invent them.

## Apprehensions

- Basic search is about $74 a month. The credit window ends 24 December 2026, which is 24 days after 30 November, so a full month would run past the credits and start billing. Remove it before expiry. A second paid meter in the same window competes with search for the €150.
- Entra External ID core sign-up is free for the first 50,000 monthly active users. Do not turn on SMS or other paid add-ons. Source: Microsoft Learn, External ID pricing, checked 2026-11-30.
- A worker that must stay up to drain a queue fights scale-to-zero. Minimum replicas are 0 on purpose.
- The web identity can read blob and search. It cannot write them. The ingest principal writes the shelf. The worker identity is the upload write path.
- The quote and figure checks are built for this KID shelf. Arbitrary PDFs will often fail those checks. Weakening the check to make reports succeed would drop the property the app is built around.
- Intake and extraction assist stay in the order and do not call the model in this version. A later model call goes inside those functions. Seven names can still hide the loop if the other roles stop being one function.
- A processing board can show ingest status and still leave a person with nothing they can use. The result has to help someone read a document. The first report's fields are still unnamed.
- The ask limit is 20 accepted requests per 10 minutes, per replica. It is accepted as a demo limit and is not changed.
- Postgres is new. The schema is the record list in `proposal.md`. There is no database in the repo to copy.
- `proposal.md`, `implementation.md`, and `open-questions.md` are tracked. The mockups are not. Tracked product docs still describe the shelf. Do not edit those docs to match this plan until a stage makes a sentence in them false.
- Public-shelf PDFs stay uncommitted. The license to redistribute them is unclear. User uploads are someone else's documents and do not belong in git.
