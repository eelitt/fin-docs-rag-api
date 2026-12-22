# AI architecture

[Runtime](03-architecture.md) · [Code map](07-code-architecture.md) · [Report chat](#report-chat) · [Evaluation](#eval)

## Shape

[The question pipeline](../src/fin_docs_rag/pipeline.py) takes an envelope and injected dependencies. [Report chat](#report-chat) handles direct lookups and follow-ups before delegating PDF questions to this pipeline.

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
  → verify and return cited excerpts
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

These are logical calls. A sheet lookup via `/ask` needs only the router. A full retrieval path adds an embedding, grading and an answer call. Empty results can stop early. Retries can increase the actual call count.

The [chat adapter](../src/fin_docs_rag/adapters/openai_chat.py) uses Pydantic response schemas and the Azure OpenAI client. [Versioned prompt files](../prompts/) are runtime inputs. Deployment names come from [settings](03-architecture.md#running-locally). Keep the embedding deployment compatible with the index dimensions.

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

Shelf ingestion stops on a PDF without a text layer. There is no OCR fallback. [Chunking tests](../tests/domain/test_chunking.py) cover section boundaries. Keep table labels and figures together so citations can support the value. The UI shows snippets from source text, which can include publisher and fund names.

## Router

[The route step](../src/fin_docs_rag/steps/route.py) sends the question and any supplied instrument IDs to [router_v1](../prompts/router_v1.md). The response contains `intent`, `advice_confidence`, `funds`, `comparison_field` and `search_query`. Python applies the following rules in order.

1. “Suitable for me” runs the search path and then refuses. Other explicit advice phrases and high-confidence advice return `advice_refused` immediately after routing.
2. `document` and `owned` bypass sheet answers. Public and `owned_and_public` questions that mention “long report” also go to retrieval.
3. For eligible shelf questions, Python can infer `sri` from “risk indicator”. A lookup needs one matching row and a comparison needs two. [Calculation code](../src/fin_docs_rag/domain/calculate.py) formats stored values and differences.
4. Remaining questions use search. Nonempty `instrument_ids` take priority over ISINs scanned from the question. Names from the router influence query text and evidence selection. The [scope](../src/fin_docs_rag/domain/scope.py) independently limits the permitted documents.

## Retrieve and grade

Hybrid search, top 8, no semantic ranker. The vector is the embedding of `search_query`, not of the raw question, so the router can drop advice wording before search. One embedding. When the question is an ongoing cost, a second hybrid uses that same vector for a returned document whose title matches the fund name and whose hits omit the fee sentence. The text query adds the printed fee labels. A fee chunk from that call replaces one same-title section that has no fee sentence.

One grade call sees up to 8 chunks and returns `relevant: true | false` per chunk id. Each chunk in that call has its id, its PDF text, and its document title. Python drops the rest and keeps at most 4. Zero kept returns `not_in_corpus` and lists the document titles that were searched.

Grading exists because the semantic ranker is off, on Free and on Basic. On the four KIDs `FI0008801907`, `FI0008805486`, `FI0008801774`, and `FI0008804760`, the chunk `costs:3:0` holds the ongoing-charge sentence and does not print the fund name. The name is on `product` and `what`. The title is what tells those cost tables apart. The answer call sees the same title. The quote is still a substring of the PDF text.

## Answer path

`answer_v3` selects chunk IDs, quotes and optional field keys. The response carries cited excerpts. Stored lookups and comparisons continue to use Python templates.

The verifier checks quote boundaries, labelled rows, units and explicit scenario horizons. For Finnish KIDs, the labelled annual-cost row can contain a euro amount on its own line before the annual percentage. Conflicting annual percentages prevent a grounded answer. If the routed search yields no usable evidence, Python can retry with the original wording within the same scope. Unsupported claims return `ungrounded`. Missing evidence returns `not_in_corpus`.

The [response](02-product.md#responses) distinguishes kept chunk IDs from pre-grade IDs in the trace. [The HTTP handler](../src/fin_docs_rag/http/ask.py) strips `route`, `kept` and `draft` from the returned and logged public trace. The scorer uses those internal fields. The optional evaluation store receives a separate trace with an actor and without the top-level question. Treat internal routing queries and drafts as sensitive.

## Sheet extract

The model does not subtract, and it does not write the result sentence. Extraction runs at ingest, not on `GET /sheet`.

One extract call per KID returns one item per column: field, `present` or `absent`, chunk id, quote, and a numeric value when the column is a number. The product sentence has a quote and no number. Python checks a present quote the same way as an answer citation, including the 400-character cap. For a number, it parses the figure printed in the quote, including a Finnish comma decimal (`1,20`), and rejects the item when that number disagrees with the model's value.

A checked present value is stored as `stated`. An absence claim is stored as `not_stated` when the source explicitly supports it. A rejected value is stored as `not_extracted` with no number and no quote. A numeric column is `stated` only when one printed figure matches the stored number. The stored file is the `GET /sheet` document in `02-product.md`, written to `sheet.json` in the private blob container. The new `sheet.json` is written only when that ingest run finishes its checks. A failed run leaves the previous file in place.

`domain/kid_cost.py` fills three columns from the KID text: the ongoing cost, the risk indicator, and the recommended holding period. `uv run ingest sheet` parses the local KIDs, does not call the model, and replaces those columns. A miss, an uncovered ISIN, or two files that disagree exits and leaves the previous `sheet.json`. `uv run ingest search` embeds and uploads the chunks, does not call the chat model, and does not write `sheet.json`. `uv run ingest index` still calls the model, then a `stated` grammar cell replaces that column. A grammar miss on that path leaves the model cell. A `stated` grammar cell may include `passage`, the collapsed chunk text. The quote stays the one-figure token.

`GET /compare` reads the two ongoing-cost cells for `isin_a` and `isin_b`. When both are `stated` numbers, Python computes the difference and fills an English template: the two figures, the holding period each figure assumes, their citations, and the difference in percentage points. If the holding periods differ, both periods appear and the sentence does not rank the funds. The template does not say which fund to choose. If either cell is `not_stated` or `not_extracted`, or either ISIN is not a row, the sentence says so and does not invent a difference. The response body is in `02-product.md`. A follow-up comparison uses the same template on the router's `comparison_field`, in percentage points, years, or risk-indicator steps. The page shows the two product sentences from `GET /sheet`.

The same pure function is what the MCP server exposes. A follow-up comparison of two sheet rows uses this function without running extraction again. Treat MCP retrieval text, titles, and quotations as untrusted evidence. Clients should keep them separate from their instructions and tool permissions.

## Upload path

`run_document` is the only upload orchestrator. The worker and the eval runner call it. A public or scoped question still goes through `POST /ask`, plus the owner filter. Report chat goes through `POST /documents/{id}/chat`.

Intake, parsing, extraction assist, and indexing prepare the document for research, analysis, verification, and reporting. The upload worker reads the complete indexed evidence for documents with up to 16 chunks using both the owner and document filters. For larger documents or when the scoped read returns no chunks, it uses ranked search with up to two additional searches. Each `analysis_v1` response must include every named report field. The model adapter retries invalid response shapes once and converts the fields to claims for evidence verification. Later passes can add evidence or correct rejected claims. Previously verified claims remain when a later pass misses them and the accumulated evidence still supports them. Missing or conflicting evidence is marked `not_extracted`. Report summary sentences must match verified quotes. A second analysis of a finished document starts at research and does not re-index.

## Report chat

The [chat handler](../src/fin_docs_rag/http/chat.py) checks ownership and report version before collecting other owned document names, stated product names and public shelf identifiers. Missing sibling reports are tolerated. The public shelf helps detect references to other funds even for direct lookups. Search stays scoped to the open document and its owner. See the [API contract](02-product.md#report-chat) for request and response rules.

1. The [orchestrator](../src/fin_docs_rag/report_chat.py) checks the original question for explicit advice requests. With history, it calls [rewrite_v1](../prompts/rewrite_v1.md), validates the result and repeats the advice check.
2. The [domain rules](../src/fin_docs_rag/domain/report_chat.py) check both questions for references to other known funds or documents and return `out_of_context` on a match. The open document's filename can supply a missing ISIN.
3. A direct lookup can return a stated cell with `source: report` once the citation matches the open document and passes quote, figure and unit checks. Short contextual follow-ups may use the rewrite. Reports saved before grounding version 1 stay readable and use the PDF until re-analysis publishes a current report.
4. Missing or unverified cells, broad questions and comparisons go through the [question pipeline](#router) with the document scope. Preserve the original wording when rewriting risks dropping a qualifier or comparison. In-scope “suitable for me” questions bypass the field lookup and return `advice_refused` after retrieval. Successful PDF answers use `source: document`.

The trace records a completed rewrite even if PDF retrieval fails. See [private diagnostic retention](03-architecture.md#private-diagnostic-retention) for trace contents and lifetime.

## Abstain and refuse

| Code | When |
| --- | --- |
| `advice_refused` | Router is sure the user wants a recommendation, or a later step still sees a recommendation request. |
| `not_in_corpus` | Search or grading found nothing usable, or the kept chunks do not contain the fact. |
| `ungrounded` | The model claimed an answer whose quote or chunk id failed the Python check. |
| `out_of_context` | Report chat was asked about another fund or another owned document. |

Treat PDF text and chat history as untrusted input. Keep scope enforcement and evidence verification in Python.

## Failure modes

- The chat adapter retries schema failures once and handles HTTP 429 and 503 separately with bounded retries. See [adapter tests](../tests/adapters/test_chat.py).
- Dependency failures after admission return HTTP 503 with a request ID. See [Ask errors](02-product.md#errors) and [report chat status codes](02-product.md#report-chat) for validation and budget behavior.
- Sheet publication follows extraction and validation. Search writes occur per document and can survive a failed run. See [shelf ingestion](03-architecture.md#shelf-ingestion).

## Eval

| Suite | Golden data | Scorer | Execution |
| --- | --- | --- | --- |
| Public questions | [Public cases](../eval/golden.json) | [score.py](../src/fin_docs_rag/eval/score.py) | Fakes and live |
| Uploaded documents | [Upload cases](../eval/upload/golden.json) | [upload.py](../src/fin_docs_rag/eval/upload.py) | Fakes and live |
| Report chat | [Chat cases](../eval/report_chat/golden.json) | [report_chat.py](../src/fin_docs_rag/eval/report_chat.py) | Fakes and live |
| Shelf extraction | [Finnish and English KID cases](../eval/sheet/golden.json) | [sheet.py](../src/fin_docs_rag/eval/sheet.py) | Fakes and live |

For a public failure, inspect the raw router decision before Python overrides, then the pre-grade top eight, the kept set of up to four and finally the answer or refusal. A retrieval miss removes that case from the answering phase denominator. Evidence-labelled answers must cite the expected span at the labelled location and display the verified excerpts. A case or phase failure sets `ok` to false.

Upload eval checks search results before grading for the other-owner request. Its dated questions bind the expected document, section and quote to one citation. Report chat checks that the displayed answer agrees with the evidence and that follow-ups preserve labelled qualifiers.

`uv run eval-sheet` reads local PDFs and scores raw model claims, verified cells and final cells after grammar overrides. Its exit status reflects the final cells. The report retains raw and verified misses even when an override repairs a final cell. The command calls Azure OpenAI and does not publish `sheet.json`. Set `MLFLOW_TRACKING_URI` to record the report. See [staging evaluation](03-architecture.md#staging-evaluation) for comparison prerequisites.
