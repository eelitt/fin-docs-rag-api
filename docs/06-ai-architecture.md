# AI architecture

Updated: 2026-12-20

Detail behind the workflow in `03-architecture.md`. The system map stays there. This file is the model path: which call runs, what Python decides, and which libraries stay out.

## Shape

The sheet is built at ingest. A public question is one Python function, `answer_question(envelope) -> Answer`. The envelope is defined in `02-product.md`. Public `/ask` has no chat history. Report chat checks advice and document references in both the latest message and its standalone rewrite. A clear single-field lookup uses the latest message, with the rewrite available for short contextual follow-ups. When a rewrite can lose qualifiers or a comparison, the PDF path uses the original question. `caller` is for the trace.

```
ingest, per KID
  → one extract call over that fund's chunks
  → verify each column
  → stated | not_stated | not_extracted
  → sheet.json in blob

question
  → router (one model call, JSON)
      advice, high confidence → advice_refused
      sheet column, or compare of two sheet rows → read sheet.json, Python writes the sentence
      anything else → retrieve → grade → answer or abstain
  → verify quotes and citation ids on a generated answer
  → trace

upload, run_document
  → intake (no model call)
  → parse (Python)
  → extraction assist (no model call)
  → index (embed, no chat)
  → research, analysis, and check
      at most two extra searches after the first pass
      one analysis_v1 call per pass
  → report, a sentence kept only when it is a quote that passed
```

Building one KID's row costs one chat call. Loading the sheet or comparing two stored rows costs no model call. A follow-up that the sheet cannot answer costs one embedding plus three chat calls (router, grade, answer). A sheet-column question costs the router call only. A high-confidence advice question costs one chat call and does not touch search. A report-chat follow-up adds one rewrite call when the latest message passes the sure-advice check. A clear lookup of one stated cell skips the router and search. The upload order is below.

## What each part uses

| Step | Who does it | Why |
| --- | --- | --- |
| Read the PDF, pages, ISIN | Python (`pypdf` or `pymupdf`) | The figure on the page has to match the figure in the index. A model parser can silently change `1,20` to `1.25`. |
| Headings and chunks | Python | PRIIPs KIDs share a fixed outline. A section chunk is the unit a citation can point at. |
| Vectors | `text-embedding-3-small`, 1536 dimensions | One Azure embedding deployment. The model handles Finnish and English. This corpus does not justify a second embedding model. |
| Keyword + vector search | Azure AI Search hybrid query, our index | Charges, ISINs, and fund names need keyword match. Paraphrases need vectors. The semantic ranker is off, on Free and on Basic, so both signals stay on. |
| Route, grade, answer, sheet extract | `gpt-4.1-mini`, JSON schema | Same chat deployment for every call. The extract runs at ingest, once per KID. Structured output is the contract the tests assert. |
| Research, analysis, check, report on an upload | `gpt-4.1-mini`, JSON schema | Intake and extraction assist do not call the model. One `analysis_v1` call per research pass. The report keeps a sentence only when it is a quote that passed. |
| Quote check, arithmetic, comparison sentence | Python | A citation counts only when the quote is a substring of the kept chunk. A difference is computed, then placed in a template. |
| Eval on pull requests | Deterministic checks on fakes | A judge model can score a fluent wrong answer as faithful. CI must be free of token spend. |

Client library: the official OpenAI Python SDK pointed at the Azure OpenAI endpoint, plus `azure-search-documents` for the index. Schemas are Pydantic models. Prompts are files under `prompts/`, each with a version id stored on the trace (`router_v1`, `grade_v2`, `answer_v2`, `extract_v1`, `analysis_v1`, `check_v1`, `report_v1`, `rewrite_v1`). A pasted trace from 2026-11-26 still shows `grade_v1` and `answer_v1`. Those files are gone.

## Index

One index, named `chunks`, created by the ingest command. Fields:

| Field | Role |
| --- | --- |
| `chunk_key` | Search document key. The document id, an underscore, and the chunk index: `{doc_id}_{index}`. A search key cannot contain `:`. Reindex deletes that document's chunks and writes these keys again. A second upload of the same bytes is a new document id, so it does not reuse these keys. |
| `id` | `{doc_id}:{section}:{page}:{window}`. `window` is `0` when the section is one chunk. This field is stored and returned. It is not the search key. Re-index must reproduce the same ids. |
| `content` | Searchable text. Analyzer `fi.microsoft`, so Finnish inflection still matches on the keyword side. English text in the corpus relies on the vector. |
| `content_vector` | 1536-d vector, cosine, HNSW. Not returned with the hit. |
| `source_title` | Searchable text, analyzer `fi.microsoft`. The manifest title. Returned with the hit and shown in the citation. It is not part of `content`, and a quote cannot be taken from it. |
| `doc_id`, `page`, `section` | Returned with the hit and shown in the citation. |
| `isin` | Filterable collection. A KID chunk stores every checksum-valid ISIN in that file. A report chunk stores only the ISINs in that chunk. Extracted with the ISIN regex, not by the model. |
| `language` | `fi` or `en`, from the manifest. Filterable. |
| `owner_id` | `public` or the user id. Filterable. A query with no account matches `public`. A chunk with no `owner_id` matches nothing. It does not match a user id. |

Do not create the index by hand in the portal.

## Chunking

KIDs follow the PRIIPs outline (purpose, product, risks and performance, inability to pay, costs, holding period, complaints, other information). Split on those headings in Finnish and in English. A section under about 1200 tokens is one chunk. A longer section splits on blank lines with about 100 tokens of overlap.

The longer report splits on its own headings, then on about 800-token windows with about 120 tokens of overlap. Every chunk keeps its page number.

A PDF with no text layer fails ingest for that file. There is no OCR in v1. A text layer is not enough when the costs sit in a table. Ingest keeps a known cost figure and a known risk indicator each inside one chunk. Do not add Document Intelligence to get past that test.

The quote shown in the product is a short snippet. Ingest does not publish the original PDF.

The chunk text contains whatever the KID itself prints, including the fund and the manufacturer. That is source text. The app chrome, the README, and these docs still name no bank and no fund company.

## Router

One chat call. Input is the raw question. Output:

- `intent`: `lookup`, `compare`, or `advice`
- `advice_confidence`: `high` or `low`
- `funds`: names or ISINs mentioned
- `comparison_field`: `ongoing_charge`, `sri`, `holding_period`, `entry_cost`, or `exit_cost`, or empty
- `search_query`: a short query for hybrid search

`advice` plus `high` returns `advice_refused` and stops. `advice` plus `low` still retrieves, and the answer step may still refuse. On the public shelf, and when the scope includes that shelf, a question about a sheet column is served from `sheet.json` when the named fund resolves to a row. A question scoped to one owned document, or to the caller's documents only, does not read the sheet. Python fills `sri` when the question says "risk indicator" and one or two of those funds are on the sheet, including when the router left the column empty. A question that says "suitable for me" searches once and Python returns `advice_refused` with no answer body. A question that says "good investment", "should I buy", "pitäisikö minun ostaa", or "split my savings" returns `advice_refused` and does not search. A question that says "long report" searches, including when the router named a sheet column. The prompt and the router schema say that a risk indicator sets `comparison_field` to `sri`. `advice-phoebus-retirement` expects `advice` with `high` confidence. A live router can return `low` on that item. Python still refuses that question without a search because it contains "good investment". A column question whose fund does not resolve falls through to search.

When `instrument_ids` is non-empty, those ISINs are the hard ISIN filter. The owner filter is separate. A request with no scope searches the public shelf. A request with a scope searches one document the signed-in caller owns, every document that caller owns, or those documents plus the public shelf. Python does not also scan the question. When the list is empty, Python scans the question for an ISIN, and that regex is the hard filter. A fund name from the model is added to `search_query` and is not a search filter, because a wrong name would zero the hits. After grading, Python prefers kept chunks whose text or title contains that name, and keeps the unfiltered set only when the preference is empty. "Which is cheaper?" is `compare`, not `advice`.

## Retrieve and grade

Hybrid search, top 8, no semantic ranker. The vector is the embedding of `search_query`, not of the raw question, so the router can drop advice wording before search. One embedding. When the question is an ongoing cost, a second hybrid uses that same vector for a returned document whose title matches the fund name and whose hits omit the fee sentence. The text query adds the printed fee labels. A fee chunk from that call replaces one same-title section that has no fee sentence.

One grade call sees all 8 chunks and returns `relevant: true | false` per chunk id. Each chunk in that call has its id, its PDF text, and its document title. Python drops the rest and keeps at most 4. Zero kept returns `not_in_corpus` and lists the document titles that were searched.

Grading exists because the semantic ranker is off, on Free and on Basic. On the four KIDs `FI0008801907`, `FI0008805486`, `FI0008801774`, and `FI0008804760`, the chunk `costs:3:0` holds the ongoing-charge sentence and does not print the fund name. The name is on `product` and `what`. The title is what tells those cost tables apart. The answer call sees the same title. The quote is still a substring of the PDF text.

## Answer path

One chat call. The model sees only the kept chunks. Output:

- `can_answer`
- `answer`
- `citations`: chunk id plus a quote
- `reason`: empty, `not_in_corpus`, or `ungrounded`

Python then does all of the following before anything is returned:

- Every cited id is in the kept set.
- Every quote is a substring of that chunk after whitespace is collapsed and case is folded.
- `can_answer: true` with a failed quote becomes `ungrounded`, and the draft text is discarded.
- `can_answer: false` becomes `not_in_corpus`.

The HTTP body is the `POST /ask` object in `02-product.md`. Its `chunk_ids` are the kept set offered to the answer model, and its `request_id` is the one assigned after the error checks. The trace has one root span for the request and one child span for each model call. The root stores `caller`, the pre-grade ids under `chunk_ids`, total tokens, total cost, and the reason code. It stores `instrument_ids` only when `caller` is `demo`. Any other caller's instrument ids stay out of the trace. Each child stores its name (`embed`, `router`, `grade`, or `answer`), prompt id, deployment name, model version, latency, and token counts. A schema retry stores both attempts on that child. The trace does not store the raw question, the prompt, the completion, the caller secret, or any field the envelope rejected. The copy the scorer reads also stores `route` (the router JSON before Python changes it), `kept` (the chunk ids after grading), and `draft` (can_answer, reason, citation quotes, and, when the quote check drops the draft, which check failed). `POST /ask` removes `route`, `kept`, and `draft` before the response and the access log. The access log and the exporter are held to the public fields. A reviewer can see what grading dropped without keeping what the visitor typed: the response `chunk_ids` are the kept set, and the trace `chunk_ids` are the pre-grade eight. On HTTP 503 the same public trace is written to the log and is not put on the response.

## Sheet extract

The model does not subtract, and it does not write the result sentence. Extraction runs at ingest, not on `GET /sheet`.

One extract call per KID returns one item per column: field, `present` or `absent`, chunk id, quote, and a numeric value when the column is a number. The product sentence has a quote and no number. Python checks a present quote the same way as an answer citation, including the 400-character cap. For a number, it parses the figure printed in the quote, including a Finnish comma decimal (`1,20`), and rejects the item when that number disagrees with the model's value.

A checked present value is stored as `stated`. `absent` is stored as `not_stated`. A rejected value is stored as `not_extracted` with no number and no quote. A numeric column is `stated` only when one printed figure matches the stored number. The stored file is the `GET /sheet` document in `02-product.md`, written to `sheet.json` in the private blob container. The new `sheet.json` is written only when that ingest run finishes its checks. A failed run leaves the previous file in place.

`domain/kid_cost.py` fills three columns from the KID text: the ongoing cost, the risk indicator, and the recommended holding period. `uv run ingest sheet` parses the local KIDs, does not call the model, and replaces those columns. A miss, an uncovered ISIN, or two files that disagree exits and leaves the previous `sheet.json`. `uv run ingest search` embeds and uploads the chunks, does not call the model, and does not write `sheet.json`. `uv run ingest index` still calls the model, then a `stated` grammar cell replaces that column. A grammar miss on that path leaves the model cell. The grammar covers the three Finnish layouts in the current 12 KIDs. A `stated` grammar cell may include `passage`, the collapsed chunk text. The quote stays the one-figure token.

`GET /compare` reads the two ongoing-cost cells for `isin_a` and `isin_b`. When both are `stated` numbers, Python computes the difference and fills an English template: the two figures, the holding period each figure assumes, their citations, and the difference in percentage points. If the holding periods differ, both periods appear and the sentence does not rank the funds. The template does not say which fund to choose. If either cell is `not_stated` or `not_extracted`, or either ISIN is not a row, the sentence says so and does not invent a difference. The response body is in `02-product.md`. A follow-up comparison uses the same template on the router's `comparison_field`, in percentage points, years, or risk-indicator steps. The page shows the two product sentences from `GET /sheet`.

The same pure function is what the MCP server exposes. There is no general calculator the model can call with its own expression. A follow-up comparison of two sheet rows uses this function and does not call extract again.

## Upload path

`run_document` is the only upload orchestrator. The worker and the eval runner call it. The assistant is not a step inside it. A public or scoped question still goes through `POST /ask`, plus the owner filter. Report chat goes through `POST /documents/{id}/chat`.

Order: intake, parse, extraction assist, index, then research, analysis, and check, then report. Intake and extraction assist run and do not call the model. Index embeds and does not chat. Research, analysis, and check loop at most two extra searches after the first pass. One `analysis_v1` call per pass. A field the document does not state is not stated. A claim that fails the quote or figure check is not stored. The report keeps a sentence only when it is a quote that passed. A second analysis of a finished document starts at research and does not re-index.

## Abstain and refuse

| Code | When |
| --- | --- |
| `advice_refused` | Router is sure the user wants a recommendation, or a later step still sees a recommendation request. |
| `not_in_corpus` | Search or grading found nothing usable, or the kept chunks do not contain the fact. |
| `ungrounded` | The model claimed an answer whose quote or chunk id failed the Python check. |
| `out_of_context` | Report chat was asked about another fund or another owned document. |

Document text is data. The system prompt says so, so a line inside a PDF cannot change the refusal rules.

## Failure modes

One list. Other docs point here instead of restating it.

| What happened | Result |
| --- | --- |
| High-confidence advice | `advice_refused`. No search. |
| Grading keeps nothing, or the kept chunks lack the fact | `not_in_corpus`. |
| Quote or figure check fails | `ungrounded`. The draft is dropped. |
| A `GET /compare` query is missing a parameter, has a non-ISIN, or repeats one ISIN | HTTP 400 `{ "error": "invalid_instrument_id" }`. No model call and no trace. |
| An `/ask` body fails a check in the error table in `02-product.md` | That row's status and `error` code. `{ "error": "<code>" }` only. The model is not called. The body is not stored and is not traced. The call does not count toward the rate limit. No `request_id` is assigned. |
| The 21st accepted `/ask` in 10 minutes in this process | HTTP 429 `{ "error": "rate_limited" }`. The model is not called. Nothing is traced. The counter resets when the process stops. |
| `caller` is not `demo` before a second caller is registered, or a later caller has a missing or wrong secret | HTTP 401 `{ "error": "unauthorized" }`. The model is not called. Nothing is traced. v1 has no secret header. |
| Search is down, or the model times out | HTTP 503 `{ "error": "unavailable", "request_id": "…" }`. No answer text. No second try. The trace is logged and is not returned. |
| Authentication, ownership, report storage, or shelf dependency fails | HTTP 503 `{ "error": "unavailable" }`. No answer text. The model is not called. The call does not count toward the chat cap. |
| Report chat has no readable stored report, including a missing or unreadable blob | HTTP 404 `{ "error": "not_found" }`. The model is not called. The call does not count toward the chat cap. |
| Stale report-chat version | HTTP 409 with `error: "report_updated"`, the latest `report_version`, and the latest `report`. The call uses no model or chat quota. |
| Chat JSON still fails schema validation after one retry | HTTP 503, same body as a timeout. No answer text. The log span records both attempts. The trace is not returned. |
| A KID has no text layer, or the known cost or risk indicator is split across chunks | That file fails ingest, and the index is not written. |
| Two cost figures assume different holding periods | The sentence states both periods and does not rank the funds. |
| A sheet cell fails its check | `not_extracted`. The claimed value is not stored. |
| Ingest fails after a good `sheet.json` already exists | The previous file stays. The new file is written only when that run finishes its checks. |
| Basic search is removed before 24 December 2026 | Point the app back at the Free search service and re-ingest the shelf. Private uploads end with that removal. |

## Eval

The golden file is the judge. `ok` is true only when routing, retrieval, grading, and answering each have an empty failure list. A miss in one phase does not clear the others. `by_path` is the final card by label (`sheet`, `retrieve`, `refuse`). It does not decide `ok`.

| Phase | Denominator | Passes when |
| --- | --- | --- |
| Routing | All 29 items | The router JSON, before Python changes it, matches `fake.route` on `intent`, `comparison_field`, and `advice_confidence` when `intent` is `advice`. `search_query` and fund-name strings are not scored. |
| Retrieval | The 10 items labeled `retrieve` | A pinned `chunk_id` is in the first 8 ids, before grading. A miss names the rank, or says the id is absent, and lists those eight ids. The other four pass when a search ran. |
| Grading | 9 items | The six pinned chunks are still in the kept set of at most 4. The three absence items keep nothing. `advice-low-suitability` is not in this count. A pinned chunk that is in the eight and then dropped fails grading and does not fail retrieval. A pinned chunk outside the eight fails retrieval and is not failed again here. |
| Answering | All 29 items | A sheet item returns the stored cell and the number. A refusal is `advice_refused` with no body. A search item returns the expected source or reason. A draft the quote check drops is named `quote longer than 400`, `quote not in the chunk`, or `figure not in the quote`. |

One `uv run eval-run` is one sample. Tokens and latency stay on the trace spans. They are not a pass or fail. The public trace omits the question, the route, the kept set, and the draft.

Pull-request CI runs the file against fakes. The file includes near-misses: similar fund names, a fact the corpus does not state, and a comparison whose holding periods differ. The live Azure run is manual and writes one MLflow run with the prompt versions, the eval-set version, the hit rate, and the four phase pass counts.

The upload suite calls `run_document` and then the ask path. The judge is `eval/upload/golden.json`, scored by `src/fin_docs_rag/eval/upload.py`. A miss in one phase stays. A non-zero count of answered-when-absent fails the suite. Pull-request CI runs it on fakes and spends no tokens. The live run is the manual `live-eval` workflow, one MLflow run.

The report-chat suite is `eval/report_chat/golden.json`, scored by `src/fin_docs_rag/eval/report_chat.py`. It scores a stated report field, a PDF fallback, a follow-up rewrite, advice, `out_of_context`, a nested scenario field, hostile history, and a forged earlier answer. Pull-request CI runs it on fakes and spends no tokens. There is no live report-chat runner yet.

Do not add a model-as-judge. The failures on this corpus are a wrong route field, a chunk missing from the eight, a chunk graded out, or a quote that is not a substring of the kept chunk. A judge model scores the English sentence. It can call a fluent answer faithful when the quote is the whole cost table, or when the figure is a different fee from that table. The quote check rejects those without a model call, and CI stays free of token spend. The phase scores use that check and the golden fields.

## Code layout

Modules, ownership, and the dependency rule are in `07-code-architecture.md`. That file is the map when adding a file. The responsibilities in this document do not move: verify and arithmetic stay in domain code. `pipeline.py` orchestrates a question. `run_document` orchestrates an upload.

## Rejected for v1

- LangChain, LangGraph, LlamaIndex, and Semantic Kernel. The path is one function. A follow-up the sheet cannot answer is one embedding and three chat calls. A sheet-column question is the router plus `sheet.json`. A sure advice refusal is one chat call. A graph runtime would hide the loop this project exists to show.
- Microsoft Foundry Agent Service as the orchestrator. The hosted loop would own tools and traces. This repo has to own the citation check and the eval gate.
- Foundry IQ agentic retrieval. It spends extra model tokens inside the search service. Direct hybrid search is testable on the free tier.
- RAGAS, or any second model scoring faithfulness. The quote check is stricter and runs in CI for free.
- Multi-turn chat on public `/ask`. A public follow-up question is a new question. Report chat is the one surface that rewrites a follow-up, and the golden file scores that rewrite on its own.
- A second chat model for grading. One deployment is enough at this corpus size.
- OCR, Document Intelligence, and a model that reads the PDF straight through.
