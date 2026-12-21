# Report chat

A signed-in owner can ask questions while a readable stored report exists, including during re-analysis. A report saved before grounding version 1 stays readable and sends chat questions to the PDF until re-analysis publishes a current version. [Report page](02-product.md#report-page) covers the UI. Public `POST /ask` remains single-turn.

## Request and answer rules

Send `POST /documents/{document_id}/chat` with the signed-in user's bearer token. Use the positive integer `report_version` returned by the board or document response. Example for version 2

```json
{
  "question": "And what is the recommended holding period?",
  "report_version": 2,
  "history": [{"question": "What is the risk indicator?", "answer": "4"}]
}
```

[The handler](../src/fin_docs_rag/http/chat.py) accepts a nonblank question of up to 1,000 characters after trimming. Optional history contains at most six pairs with exactly two string fields, up to 1,000 characters per question and 2,000 per answer. History is untrusted context for rewriting. A prior answer cannot serve as evidence.

| HTTP | Meaning and recovery |
| --- | --- |
| 400 | Invalid path ID, body, history or version. Empty or overlong rewrite output can also fail after quota is consumed. |
| 401 | Sign in again. |
| 404 | Unknown, deleted, public or other owner's document, or missing or unreadable latest report. Check [stored_report.py](../src/fin_docs_rag/http/stored_report.py). |
| 409 | `report_updated` includes the current `report_version` and `report`. Replace the report and clear history. No model call or quota charge. |
| 429 | The chat process accepted 20 calls within 10 minutes. The public ask counter is separate. |
| 503 | Dependency failure. Failures before quota, including shelf or report read outages, omit the request ID. Pipeline failures include it. |

The handler checks ownership and version before collecting other owned document names, stated product names and public shelf ISINs and product quotes. Missing sibling reports are tolerated. The shelf lookup helps identify other funds even for direct answers. Short fund names may escape detection. Search scope always remains the open document and owner.

## How one question is answered

1. [The orchestrator](../src/fin_docs_rag/report_chat.py) checks explicit advice phrases before rewriting. With history it calls [rewrite_v1](../prompts/rewrite_v1.md), validates the result and repeats the advice check.
2. [Domain rules](../src/fin_docs_rag/domain/report_chat.py) check the original and rewritten question for other known funds or documents. A match returns `out_of_context`. A filename ISIN can identify the open document when its report ISIN is missing.
3. Map the original direct lookup to one field. Short contextual follow-ups may use the rewrite. A stated cell supplies the answer and citation with `source: report`. No router or search is needed.
4. Missing cells, broad questions and comparisons go through [the question pipeline](06-ai-architecture.md#router) with document scope. Preserve the original wording when rewriting risks dropping a qualifier or comparison. In-scope “suitable for me” bypasses the cell lookup, searches and returns `advice_refused`.
5. A successful PDF answer returns cited excerpts and has `source: document`. Refusals and abstentions return HTTP 200 with a reason, null answer and no source. A recorded rewrite contributes to the trace even when the subsequent PDF path fails.

## UI

[ReportPage.jsx](../frontend/src/ReportPage.jsx) owns the temporary thread. Hiding chat preserves it. Leaving the report or changing versions clears it. Ignore late responses for a previous version. Keep request errors outside the thread. Network and service failures restore the question unless a newer draft exists. HTTP 401 and 404 return to the board.

## Evaluation and telemetry

The manual live-eval workflow runs `uv run eval-report-chat`. Set `REPORT_CHAT_EVAL_INDEX` to an existing index named `eval-report-chat-*` with the application Search schema on the configured service. The runner writes synthetic target and decoy chunks under unique document IDs and removes them after scoring. It logs the case results to MLflow and to PostgreSQL when configured.

Admin Ask history can filter by surface. Report-chat traces retain status, source, evidence counts, timings, usage and model metadata. They omit the conversation, rewritten text, quotes and customer identifiers. Pre-admission outcomes go to telemetry without a request record. The retained Ask history covers at most 100 requests across both surfaces.

## Testing

```sh
uv run pytest tests/domain/test_report_chat.py tests/steps/test_rewrite.py tests/pipeline/test_report_chat_pipeline.py tests/http/test_report_chat_http.py tests/eval/test_report_chat_eval.py
node --test frontend/board.test.js frontend/report.test.js
```

[Golden cases](../eval/report_chat/golden.json) run with fakes. Check direct and nested fields, PDF fallback, hostile history, advice, missing evidence and cross-document requests. The Node tests cover board state and report figures. Check navigation and request races in a browser.

- Open a completed report from both the board and details. Try **Ask about this** on a scenario cell, then a follow-up.
- Hide and reopen chat, switch mobile views and leave the report. Check the thread lifetime.
- Simulate a version change during a request, a network failure with a newer draft, and 401, 404 and 409 responses. Verify the extracted-fields view without a stored report offers no chat.
