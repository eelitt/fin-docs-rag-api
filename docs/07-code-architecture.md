# Code map

Paths in the Python column are relative to [src/fin_docs_rag](../src/fin_docs_rag/). Test paths are relative to [tests](../tests/). Run a directory or file with `uv run pytest tests/<path>`. See [AGENTS.md](../AGENTS.md) for the local suite and frontend commands.

All coding changes follow the [required coding principles](../AGENTS.md#required-coding-principles).

## Find the change point

| Task | Python entry points and collaborators | Focused tests |
| --- | --- | --- |
| Startup, configuration, readiness | `http/serve.py` → `config.py` → `composition.py` → `http/app.py`, `http/page.py` | `http/test_build_app.py`, `http/test_app.py`, `http/test_screens.py` |
| Authentication and roles | `http/sign_in.py`, `adapters/entra.py`, `domain/records.py` | `http/test_sign_in.py`, `adapters/test_entra.py`, `domain/test_records.py` |
| Public or scoped questions | `http/ask.py` → `pipeline.py` → `steps/route.py`, `steps/retrieve.py`, `steps/grade.py`, `steps/answer.py` | `pipeline/`, `steps/`, `http/test_ask_scope.py` |
| Ownership and filtering | `domain/scope.py`, `domain/isin.py`, `adapters/search.py` | `domain/test_search_scope.py`, `adapters/test_search.py`, `pipeline/test_scoped_ask.py` |
| Report questions | `http/chat.py`, `http/stored_report.py` → `report_chat.py` → `domain/report_chat.py`, `steps/rewrite.py` | [Report chat checks](#report-chat-checks) |
| Shelf ingestion and comparisons | `ingest/run.py`, `ingest/parse_pdf.py`, `domain/chunking.py`, `ingest/sheet.py`, `steps/extract.py`, `domain/kid_cost.py`, `domain/calculate.py` | `domain/`, `steps/test_sheet.py` |
| Model responses and evidence | `adapters/openai_chat.py`, `adapters/openai_embed.py`, `adapters/prompts.py`, `domain/models.py`, `domain/verify.py` | `adapters/test_chat.py`, `adapters/test_embed.py`, `steps/test_prompts.py`, `domain/test_verify.py` |
| Upload, retry, analysis and deletion | `http/upload.py`, `ingest/upload_pdf.py`, `http/board.py`, `domain/board.py`, `adapters/blob_store.py` | `http/test_upload.py`, `http/test_ask_scope.py`, `jobs/test_worker.py` |
| Queue delivery and processing | `worker_process.py` → `worker.py`, `domain/jobs.py`, `steps/roles.py`, `adapters/service_bus.py` | `jobs/`, `steps/test_roles.py`, `adapters/test_service_bus.py` |
| Job events and admin views | `job_history.py`, `adapters/migration.sql`, `adapters/postgres.py`, `adapters/job_queries.py`, `http/eval_gate.py`, `http/eval_view.py` | `adapters/test_postgres.py`, `http/test_eval.py` |
| Traces, scoring and MLflow | `trace.py`, `adapters/telemetry.py`, `eval/`, `adapters/mlflow_log.py` | `pipeline/test_trace.py`, `eval/` |
| Local MCP tools | `mcp_server.py` | `mcp/test_server.py` |

## Frontend

Start in [App.jsx](../frontend/src/App.jsx). Files below are in [frontend/src](../frontend/src/).

| Surface | Files |
| --- | --- |
| Public shelf and answers | `PublicBoard.jsx`, `usePublicSheet.js`, `AnswerView.jsx` |
| Sign-in and navigation | `session.js`, `AccountMenu.jsx`, `Sidebar.jsx` |
| Document refresh, board and details | `useDocuments.js`, `ProcessingBoard.jsx`, `DocumentPanel.jsx`, `boardMotion.js`, `useBoardMotion.js` |
| Report and conversation state | `ReportPage.jsx`, `ReportFields.jsx`, `fields.js`, `FieldList.jsx` |
| Admin evaluation | `EvalPage.jsx`, `Evaluation.css` |

## Report chat checks

```sh
uv run pytest tests/domain/test_report_chat.py tests/steps/test_rewrite.py tests/pipeline/test_report_chat_pipeline.py tests/http/test_report_chat_http.py tests/eval/test_report_chat_eval.py
node --test frontend/board.test.js frontend/report.test.js
```

The [golden cases](../eval/report_chat/golden.json) run with fakes. Check direct and nested lookups, PDF fallback, hostile history, advice, missing evidence and cross-document requests. The Node tests cover board state and report figures.

In a browser, open a completed report from the board and from document details. Try **Ask about this** on a scenario cell, then ask a follow-up. Hide and reopen chat, switch mobile views and leave the report. Check a version change during a request, a network failure with a newer draft, and HTTP 401, 404 and 409. Verify that the extracted-fields view without a stored report offers no chat.

## Dependency boundaries

Use [ports.py](../src/fin_docs_rag/ports.py) for service contracts and [composition.py](../src/fin_docs_rag/composition.py) for runtime wiring. HTTP handlers validate requests and resolve identities. Orchestrators sequence steps. Adapters translate vendor responses and failures. Keep domain decisions independent of service clients.

For a new field, follow its shape from the [prompt files](../prompts/) through the model schema, verification, stored representation and UI. Check old records with missing values and update the applicable [golden cases](../eval/). For a scope change, exercise both permitted and denied requests, including the report-chat PDF fallback.
