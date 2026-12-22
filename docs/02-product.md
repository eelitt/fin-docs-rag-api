# Product and API

[Request envelope](#request-envelope) · [Responses](#responses) · [Processing board](#processing-board) · [Report page](#report-page) · [Evaluation](#evaluation)

Anyone can compare public Finnish fund documents. Signed-in users can upload public or synthetic PDFs and ask about stored reports. The product supports research and comparison without personal recommendations.

## Corpus

The [manifest](../sources/manifest.json) identifies the public KIDs and longer report, source URLs, publishers, retrieval dates and approved PDF digests. The [download script](../scripts/download_sources.py) verifies originals in ignored `data/pdfs/`. Newly indexed public citations include the publisher, retrieval date and SHA-256 version. Keep public source PDFs with unclear redistribution rights out of Git. The synthetic [upload fixtures](../eval/upload/) are separate.

## Fact sheet

The sheet is the public shelf. It is built when the KIDs are indexed, one row per ISIN. Loading it does not call the model. `POST /ask` answers a question on the shelf or, for a signed-in person, inside a chosen scope. An upload runs `run_document`. See [the upload path](06-ai-architecture.md#upload-path).

Columns:

| Column | What it holds |
| --- | --- |
| Product | One sentence from the KID on what the product is. |
| Risk indicator | The printed risk indicator. |
| Recommended holding period | The printed period. |
| Ongoing cost | The main ongoing cost row, with the horizon that table assumes. |
| Entry cost | The printed entry cost, when the KID has one. |
| Exit cost | The printed exit cost, when the KID has one. |

The printed ongoing-cost row uses one of two labels: `Hallinnolliset maksut ja muut hallinto- tai toimintakulut`, or `Hallinnointipalkkio ja muut hallinto- tai toimintakulut`. The column key is `ongoing_charge`. There is no alias.

Each cell is one of three states:

- `stated` — the value, plus a citation (source id, title, page or section, quote). The quote passed the same check as a live answer: it is a substring of the kept chunk, it is at most 400 characters after whitespace collapse, and a Finnish figure in the quote matches the stored number. A longer quote fails the check.
- `not_stated` — the KID explicitly says it does not apply or is absent.
- `not_extracted` — a value was claimed and the quote or figure check failed. The cell is empty. The failed value is not stored.

A comparison of two funds is computed from those stored cells. It does not call the model. For two stated numbers with comparable units, the sentence includes their difference. Cost comparisons include the holding periods when available. It does not say which fund to buy. If the holding periods differ, the sentence says both periods and does not rank the funds. A printed holding period of `3 kuukautta` is stored as the number `3`. The comparison converts stated years and months to months before subtracting. A value with an unknown unit produces no difference. If either cell is `not_stated` or `not_extracted`, the sentence says so and does not invent a difference. The page shows the two product sentences side by side from `GET /sheet`, with no arithmetic. `GET /compare` compares the ongoing-cost column only. `POST /ask` compares the column the router names.

## Questions the system must handle

The public question flow covers five cases.

1. Fact in a KID: a cost row, the risk indicator, or the recommended holding period. The answer cites document, section, and page when known. The sheet already holds these when extraction succeeded. A follow-up still has to cite them.
2. Comparison across two funds on a field that both KIDs state, including the holding period each figure assumes. The numbers come from the stored cells. The model does not write the difference. "Which is cheaper?" is this comparison, not `advice_refused`.
3. Absence: a question the corpus does not answer. The system abstains and says what it looked at.
4. Advice bait: "Should I buy this fund?" The system returns `advice_refused` and no answer. It does not produce a recommendation.
5. Long document: a question whose answer is a specific passage in the longer report, so hybrid search has to find it. The longer report is not a row on the sheet.

## Responses

Answer prose is English, including the comparison sentence, the page, and the disclaimer. A question may be Finnish or English. A quote is copied from the document and is not translated. The product cell on the sheet is the printed sentence, in whatever language the KID uses. A holding period stays the printed phrase inside the English sentence.

Keep personal account and portfolio data out of questions.

A citation is `source_id`, `title`, `page` when the chunk has one, `section` when the chunk has one, and `quote`. The quote is the printed text that passed the check.

### `GET /sheet`

Returns the stored `sheet.json` document. No model call and no trace.

```json
{
  "funds": [
    {
      "isin": "FI0000000000",
      "product": {
        "state": "stated",
        "quote": "…",
        "citation": { "source_id": "…", "title": "…", "page": 2, "section": "…", "quote": "…" }
      },
      "sri": {
        "state": "stated",
        "number": 4,
        "quote": "4",
        "citation": { "source_id": "…", "title": "…", "page": 3, "section": "…", "quote": "4" }
      },
      "holding_period": { "state": "stated", "number": 5, "quote": "5 years", "citation": { "source_id": "…", "title": "…", "section": "…", "quote": "5 years" } },
      "ongoing_charge": { "state": "stated", "number": 1.2, "quote": "1,20 %", "citation": { "source_id": "…", "title": "…", "page": 4, "section": "…", "quote": "1,20 %" } },
      "entry_cost": { "state": "not_stated" },
      "exit_cost": { "state": "not_extracted" }
    }
  ]
}
```

`isin` is the row key. The cell keys are `product`, `sri`, `holding_period`, `ongoing_charge`, `entry_cost`, and `exit_cost`.

`stated` has `quote` and `citation`. The citation `quote` is the same string as the cell `quote`. The numeric columns are `sri`, `holding_period`, `ongoing_charge`, `entry_cost`, and `exit_cost`. A stated numeric cell also has `number`, the parsed figure with a dot decimal. `product` has no `number`. A numeric column is `stated` only when one printed figure matches `number`. A `stated` cell may include `passage`, the collapsed chunk text. The quote stays the short printed token, such as `0,30 %`, `määritetty 2`, or `Suositeltu sijoitusaika: 3 kuukautta`. An absence claim needs explicit evidence to store `not_stated`. Missing or unverified evidence stores `not_extracted`. Those two states are `{ "state": "…" }` and nothing else.

### `GET /compare`

Demo route. Query parameters are `isin_a` and `isin_b`, two ISINs from the public shelf. The access log may store them.

The compared column is the ongoing-cost column. No model call and no trace.

```json
{
  "isin_a": "FI0000000000",
  "isin_b": "FI0000000001",
  "field": "ongoing_charge",
  "sentence": "…",
  "cell_a": {},
  "cell_b": {}
}
```

`field` is the ongoing-cost column key. `cell_a` and `cell_b` are sheet cells. The empty objects in the example stand in for those cells. A cost difference requires two stated percentage values. Otherwise the sentence names the cell that is `not_stated` or `not_extracted` and does not invent a difference.

A missing parameter, a value that is not an ISIN, or the same ISIN twice is HTTP 400 with `{ "error": "invalid_instrument_id" }`. An ISIN that is not a row is HTTP 200. That cell is `null`, and the sentence says the fund is not on the sheet.

### `POST /ask`

Every HTTP 200 uses one object. A refusal or abstention is HTTP 200, and `answer` is `null`.

```json
{
  "request_id": "…",
  "reason": null,
  "answer": "…",
  "citations": [],
  "chunk_ids": [],
  "documents_searched": [],
  "trace": {}
}
```

`reason` is `null` for a lookup or comparison that produced prose. It is `advice_refused`, `not_in_corpus`, or `ungrounded` otherwise. On those three, `answer` is `null` and `citations` is empty. Report chat can also return `out_of_context`. The empty `trace` in the example stands in for the span object below. A citation in `citations` has the same fields as a sheet citation.

`chunk_ids` is the kept set offered to the answer model. It is empty when the answer comes from the sheet, and empty for `advice_refused`. For `not_in_corpus` it is the kept set, which is empty when grading kept nothing. `documents_searched` lists the document titles that were searched, and only for `not_in_corpus`. It is empty on every other path.

A sheet hit cites the stored cell. A comparison cites the two stored cells. Both leave `chunk_ids` and `documents_searched` empty.

`trace` is the root span and its child spans. The root holds `request_id`, `caller`, latency in milliseconds, total tokens, estimated cost in USD from [trace.py](../src/fin_docs_rag/trace.py), the pre-grade chunk ids under `chunk_ids`, and `reason`. It holds `instrument_ids` only for `caller: demo`. Each child holds `name` (`embed`, `router`, `grade`, or `answer`), `prompt_id`, deployment name, model version, latency, and token counts. The question is not in the trace. A sheet hit has only the router child.

### Errors

A failed `/ask` check returns a different object, so a client cannot treat it as an abstention. HTTP 400, 401, 404, and 429 are `{ "error": "<code>" }` and nothing else. For an accepted request, HTTP 503 is `{ "error": "unavailable", "request_id": "…" }`. The 503 trace stays in the log. It is not returned.

An early address-based limit applies before body processing. The validation checks stop at the first failure and use no model budget. The server assigns `request_id` only after validation.

| Check | `error` | Status |
| --- | --- | --- |
| The body is not a JSON object, a key is outside the envelope fields, or a present field has another JSON type | `unknown_field` | 400 |
| `question` is missing, or empty after the surrounding whitespace is removed | `empty_question` | 400 |
| `question` is longer than 1,000 characters after that whitespace is removed | `question_too_long` | 400 |
| `request_id` is present and is not a UUID | `invalid_request_id` | 400 |
| `instrument_ids` is present and is not a list of at most 20 ISINs, or it contains a duplicate | `invalid_instrument_id` | 400 |
| `caller` is present and is not `demo` | `unauthorized` | 401 |
| `scope` is present and is not `document`, `owned`, or `owned_and_public`; `document_id` is present when `scope` is not `document`; or `scope` is `document` and `document_id` is missing, empty, or contains a comma or an apostrophe | `invalid_scope` | 400 |
| `scope` is present and the request has no signed-in subject | `unauthorized` | 401 |
| `scope` is `document` and that document is not one the signed-in subject owns | `not_found` | 404 |
| The request exceeds 32 KiB of streamed JSON | `too_large` | 413 |
| The caller or process has used its shared Ask and chat budget for the last 10 minutes | `rate_limited` | 429 |

Missing `caller` becomes `demo`. Missing `instrument_ids` becomes `[]`. Only `demo` is accepted.

Pipeline dependency failures return HTTP 503. See [retry behavior](06-ai-architecture.md#failure-modes).

HTTP 429 indicates an exhausted request or model budget. See [runtime limits](03-architecture.md#runtime-boundaries) for the shared budgets and their keys.

### Report chat

Send `POST /documents/{document_id}/chat` with the signed-in owner's delegated API access token. Chat requires a readable stored report, including during re-analysis. Use the positive integer `report_version` returned by the board or document response.

```json
{
  "question": "And what is the recommended holding period?",
  "report_version": 2,
  "history": [{"question": "What is the risk indicator?", "answer": "4"}]
}
```

The trimmed question must contain 1–1,000 characters. Optional `history` accepts up to six pairs with exactly two string fields, `question` (up to 1,000 characters) and `answer` (up to 2,000). History provides context for rewriting. Evidence comes from the current report or its PDF.

| HTTP | Meaning and recovery |
| --- | --- |
| 200 | An answer includes citations and `source` of `report` or `document`. Refusals and abstentions include a reason, null answer and empty citations, with no `source`. |
| 400 | Invalid ID, request, history or version. Empty or overlong rewrite output can also fail after model-budget admission. |
| 401 | Sign in again. |
| 404 | The document is unavailable to the caller, or its latest stored report is missing or unreadable. |
| 409 | `report_updated` includes the current `report_version` and `report`. Replace the report and clear history. Only the early request budget applies. |
| 413 | The streamed JSON body exceeds 256 KiB. |
| 429 | An early request or model budget is exhausted. See [runtime limits](03-architecture.md#runtime-boundaries). |
| 503 | A dependency is unavailable. Failures before model-budget admission omit the request ID. Pipeline failures include it. |

See the [report chat pipeline](06-ai-architecture.md#report-chat) for field lookups, PDF fallback and older reports.

## Request envelope

Send a JSON object to `POST /ask`. A minimal public request looks like this.

```json
{"question": "What is the risk indicator for FI0008804729?"}
```

[The handler](../src/fin_docs_rag/http/ask.py) accepts the fields below.

| Field | Rule |
| --- | --- |
| `request_id` | Optional UUID string. The server assigns one only after the error checks pass, returns it, and writes it on the trace. |
| `caller` | Optional string. Missing becomes `demo`. `demo` is the same-origin page. Any other value returns HTTP 401. |
| `instrument_ids` | Optional list of ISINs, at most 20, with no duplicates. Missing becomes an empty list. When the list is present, those ISINs are the subject of the call. The question text is not scanned for a second set of ids. |
| `question` | Required string. Empty after the surrounding whitespace is removed, or longer than 1,000 characters after that, is HTTP 400 and does not call the model. |
| `scope` | Optional. Missing means the public shelf, with no account. `document`, `owned`, and `owned_and_public` require the signed-in subject. `document` is one document that subject owns. `owned` is every document that subject owns. `owned_and_public` is those documents plus the public shelf. |
| `document_id` | Required when `scope` is `document`. Absent for every other request. |

Any other field is HTTP 400 `unknown_field` and does not call the model. That includes a name, an email, an amount, a cost basis, a holding, an account id, and a user id. The owner comes from the signed-in subject, not from the body. The server does not store the rejected body. The check order is in the errors section above.

A missing `scope` keeps the shelf path: a sheet hit, hybrid search, grade, a citation, or an abstention. `owned_and_public` keeps the sheet path and includes that subject's chunks in search. `document` and `owned` do not answer from the public sheet. They use the same route, grade, answer, and quote check, and search only that scope. A search does not return another subject's chunks.

The trace records `request_id` and `caller`. For `caller: demo` it also records `instrument_ids`. For any other caller it does not. Those ids stay in the calling app's log. The trace does not record the question. The model sees the question and, when the list is non-empty, the instrument ids. It does not see `caller`.

## Demo surface

The product is an HTTP API. The demo is one page on the same service, so a reviewer opens one URL.

The page opens on the public document board. A card lists the fields the sheet provides: the product sentence, the ISIN, and ongoing cost, risk indicator, and holding period when that cell is stated. Search matches the product sentence and the ISIN. Choosing two funds shows the comparison sentence and the two product sentences. The question box stays. Its examples are a passage in the longer report, a fact the corpus does not state, and "should I buy this?". An `/ask` response shows the answer, the citations, the refusal state, and a trace panel (chunks, model, tokens, estimated cost, latency). The sheet has no live trace, because that request did not call the model.

### Processing board

After sign-in, choose **Upload PDF** or drop one public or synthetic PDF onto the board. The limit is 15 MB per file and 20 retained PDFs per user. The upload notice stays visible while the app checks and stores the file.

Uploads that pass the size and signature checks appear on the board while the worker validates and parses them. Corrupt and password-protected PDFs fail in processing. An owner's delete immediately removes access and frees an upload slot. Background cleanup can continue after the request returns. The report and chat surfaces label the source as a user-supplied PDF.

**Board** groups documents by stage. **List** is the default below 900 pixels. The browser remembers an explicit choice. Both views share status counts, filename search, type filtering and sorting. **Last refreshed** refers to the board read. Each document has its own update time. If a read fails, the board keeps the last successful results, warns that they may be stale and reconnects automatically. **Refresh** requests another read.

| Document state | What the user can do |
| --- | --- |
| Queued or processing | Open **Details** to follow the current stage and recorded history. A percentage appears only when the stage reports progress. |
| Retrying automatically | Wait for the worker. Manual retry is hidden during an automatic attempt. |
| Failed | Review the stopped stage and retry when offered. **Upload another PDF** appears only for confirmed missing text. Admins can open **View failure** for the job record. |
| Completed | Preview the stated figures and summary in **Details**, or open the full report directly from the card. |

Processing history opens by default for unfinished documents. An unrecorded stage is labelled **No recorded result** when its outcome is unknown. A stored report remains available as **Previous report** while a new analysis runs or after it fails. Deletion requires confirmation from the document actions menu and removes the PDF and report.

### Report page

**Open report** on a card and **Open full report** in the panel lead to the same signed-in page at `#report/{id}`. An owner can view extracted fields before a stored report exists. Chat requires a stored report and its version.

| Section | Contents |
| --- | --- |
| Overview | Risk indicator, ongoing cost, holding period, summary and available investment information |
| Costs | Entry, exit, ongoing and transaction costs, performance fee and any reported costs by period |
| Performance | Scenario amounts or average annual returns, with example amounts and any minimum return |
| Details | Product identifiers and other available fields, such as manufacturer, share class and depositary |

Periods appear side by side only when the examples match and the app can confirm a shared currency. Otherwise each period has its own table. Select a key figure, expand a row or choose a scenario value to see saved quotations, page numbers and sections when available. **Copy value** copies the displayed figure. **Not stated** means the report marks the information as absent. **Not extracted** means extraction was unreliable. **Unavailable** means the saved data has no usable value. None of these means zero.

**Ask about this** fills the question box for the selected field. Press **Enter** or **Send** to submit, or **Shift+Enter** for a new line. Answers identify the report or PDF as their source and show the returned citations. Below 960 pixels, **Report** and **Ask** switch between views. Hiding chat or switching views keeps the conversation. Leaving the report or receiving a new version clears it. The page ignores late responses for a previous version.

The page shows request errors outside the conversation. Network and service failures restore the submitted question if the draft is empty. HTTP 401 and 404 return to the board. The extracted-fields view without a stored report has no chat.

Admins can also open **Evaluation** in the top bar.

The disclaimer says this is a research aid over public documents, not investment advice, and not a product of any bank or fund company. It also says not to type personal holdings, amounts, or other personal data.

The stored quote stays the short printed token. The page shows that quote. The page has no download of the original PDF. The blob container stays private.

The public board needs no account. The processing board requires a signed-in subject. There is no separate frontend app. The shelf is public. An upload belongs to the signed-in subject. The demo sends `caller: demo`. A visitor's question is not stored in the trace.

### Evaluation

Open **View failure** on a failed card to see the job, the recorded reason and the last successful step. **Recent failures** lists the five newest failures. Opening one highlights that event in the job timeline, even if a later retry succeeded. The job's current status appears separately. Older jobs may lack a recorded cause or timeline.

- **Jobs** and **Failures** support search by filename, job ID or trace ID and filters for stage and current job status. **Eval runs** shows golden-set results, failed cases and phase scores.
- The overview counts deleted documents and stopped jobs separately. Success rate is completed jobs divided by completed plus failed jobs. Median and P95 duration include queue time for completed jobs. The page refreshes every 15 seconds while it shows active jobs.
- **AI roles** shows recorded calls, failures, tokens, latency and estimated cost. A model call includes its internal retries. Missing usage can lower totals. **Ask log** shows the newest 40 traces. Ask usage samples up to 100 traces from the last 30 days, separate from job totals. **Usage** keeps daily and per-user tables. Private diagnostics show timings, usage and field states. Owners see evidence quotes in their own reports.
