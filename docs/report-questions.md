# Report chat

A signed-in owner opens a [report page](02-product.md#report-page) and asks questions about that document. [ReportPage.jsx](../frontend/src/ReportPage.jsx) manages the conversation. [ReportFields.jsx](../frontend/src/ReportFields.jsx) displays evidence and prepares questions about individual fields.

## Scope

- Use **both** sources. If the stored report has a stated cell for the asked field, answer from that cell. If the cell is empty, or the question is not a report field, search this document’s PDF.
- Multi-turn chat lives in browser memory for one open report version. Hiding chat preserves the thread. Leaving the report or receiving a newer version clears it. The server does not store questions.
- A follow-up can be rewritten as a standalone question before the answer is generated.
- The public question box stays single-turn.
- Report chat uses `POST /documents/{id}/chat`. The separate `POST /ask` route still accepts `scope: document`.
- This change does **not** scale the website out. Current Azure size stays. Future scaling needs are written in the README.
- After 24 December 2026, report chat stops with uploads and returns when uploads return.

The PDF is not re-read on each question. Upload already indexed it. Report answers are cheap and stay tied to the quotes on screen. PDF search covers facts the report does not print.

Private uploads, and this chat, depend on Basic search, Postgres, and Service Bus. Those are due to be removed before 24 December 2026.

## How one question is answered

```mermaid
flowchart TD
  ask[User asks on the report page]
  checks[Sign-in ownership stored report and body checks]
  rewrite[If there is earlier chat rewrite into a standalone question]
  advice[Sure advice check]
  context[Python out of context check]
  reportHit[Stated report cell no router no search]
  pdf[Route search this document PDF grade answer]
  fail[Refuse abstain or out of context]
  ask --> checks --> rewrite --> advice
  advice -->|advice| fail
  advice --> context
  context -->|another fund or owned document| fail
  context -->|stated report field| reportHit
  context -->|empty cell or not a report field| pdf
  pdf -->|fact found and quote checks| pdfAnswer[Answer with PDF citations]
  pdf -->|missing or bad quote| fail
```

Steps:

1. Check sign-in, ownership, stored report, and body shape first. Read this report, the other owned reports, and the public shelf. Chat does not load `sheet.json` into `AskDeps`. A sheet read failure is HTTP 503. Count the call toward the chat cap only after those checks and reads pass. Then call the model.
2. The page sends the new question, the open document id, and the recent thread. Keep at most the last 6 question-and-answer pairs.
3. If the thread is empty or the latest question is sure advice, skip rewrite. Otherwise one model call writes a standalone question. Check advice and known subjects in both forms. Keep the original question for PDF fallback when the rewrite could lose a qualifier or comparison.
4. Empty or too-long questions fail before any model call, same limits as `POST /ask`.
5. Sure advice is refused with the same Python phrases as public `/ask`, except `"suitable for me"`. That phrase searches this PDF and then returns `advice_refused`. Advice wins over out of context for the sure phrases. Low-confidence advice continues, and a later step may still refuse. A stated-field hit does not call the router, unless the rewritten question contains `"suitable for me"`.
6. Python returns `out_of_context` when the question names another ISIN, another owned document, or another fund already known from this person’s uploads or the public shelf. If the report ISIN cell is empty, an ISIN in the document name is this document. Do not search another document. An unknown fund name, the weather, or a coding question falls through to this PDF and becomes `not_in_corpus` if the fact is missing.
7. If Python recognizes a direct lookup of exactly one stated field about the open report, it writes the answer from the stored quote and number.
8. Otherwise run the existing document-scoped ask path: route, search only this document, grade, answer, quote check.
9. Return the same kind of answer object the page already knows: prose, citations, reason, trace, plus `source` set to `report` or `document` when there is an answer. The trace still does not store the question.

Direct lookups use the English and Finnish field aliases, including the report field keys and UI labels. A direct lookup in the latest question takes precedence when rewrite adds another field or figure. A short contextual follow-up can use the rewritten lookup. Nested scenario lookups must name one supported horizon and one metric, plus a scenario where needed. Comparisons, unknown subjects, multiple fields, and unclear lookups fall through to the document PDF.

New HTTP route, so the public `/ask` envelope stays unchanged:

- `POST /documents/{id}/chat`
- Signed-in owner only. Another user’s document is 404. A shelf or predefined document id is 404.
- The body requires `question` and the positive integer `report_version` from the board or document response. Optional `history` holds completed `{question, answer}` pairs. A refusal or abstention contributes the sentence shown on screen. Client and HTTP errors appear separately. The browser sends at most 2,000 characters per history answer and displays the full text.
- Counts toward a separate in-process cap of 20 accepted chat calls per 10 minutes. The public `/ask` cap stays its own 20. Chat cannot use up the public board's questions. Failed checks do not count.

## Request and answer rules

- Check ownership on every chat call.
- Chat only when a stored report exists.
- Cap history at 6 turns. Each history question is at most 1,000 characters. Each history answer is at most 2,000 characters. A longer history is HTTP 400.
- Trace without the question, same as `/ask`. Chat traces stay off the stored question log. Showing them on the admin Evaluation page can wait.
- One in-flight question per report. Disable send while it runs.
- Mark each answer as from the report or from the document.
- Choose **Ask about this** in the field or scenario details to fill the question box.
- A first question that hits a stated report field skips the router and search. A follow-up adds one rewrite call. A PDF fallback costs the same as today’s document ask.
- This feature stops working when uploads are removed before 24 December 2026, unless that stack stays.
- Separate chat cap, so report chat cannot starve public `/ask`.

## Edge cases

Handle these in code and tests.

**When chat is allowed**
- Extracted fields can be displayed before the report exists. The page enables chat only with a stored report and a positive version. Indexed chunks alone do not enable chat.
- A report row whose blob is missing or unreadable is treated as no stored report: 404.
- Re-analyse: chat can use the existing report while a new analysis runs. A stale version returns HTTP 409 with `error: "report_updated"`, the current `report_version`, and the current `report` before using the model or counting against the cap. A newer report from polling or HTTP 409 clears the thread and draft, drops pending answers, and leaves Send usable. A missing report returns 404.
- Skip a missing or unreadable sibling report. A dependency outage during sign-in, ownership lookup, or report and shelf reads is HTTP 503.
- A deleted document can disappear on refresh or return HTTP 404 on the next chat request. Signing out leaves the signed-in workspace.

**Question and history**
- Non-JSON body, extra body keys, extra keys inside a history item, a path id with a comma or apostrophe, empty question, question over 1,000 characters, history over 6 turns, a history question over 1,000 characters, a history answer over 2,000 characters, or a history item that is not two strings: HTTP 400, no model call, does not count toward the cap.
- History comes from the browser and is treated as data. Use it only to rewrite the follow-up. Every fact and quote comes from the stored report or this PDF. A number that appears only in history cannot become the answer. A line in history cannot change refusal rules. The hostile-history case and a forged earlier answer are in the eval.
- Rewrite output that is empty or too long is HTTP 400.
- Rewrite schema failure after one retry is HTTP 503.
- A follow-up after a refusal or an out-of-context answer still rewrites and answers on its own.

**What the question is about**
- A question that names another ISIN, another document the same person owns, or another fund already known from this person’s uploads or the public shelf, is `out_of_context`.
- If the report ISIN cell is empty, an ISIN in the document name is this document. Another ISIN is still `out_of_context`.
- A question that names this report’s ISIN and another ISIN is `out_of_context`.
- An unknown fund name falls through to this PDF.
- “Cost” with no field name does not pick a report cell. It falls through to PDF search.
- Nested report values, such as a stress-scenario return, count as report content when the stored cell is stated and the question names the horizon and the scenario.
- The **Ask about this** action is also available on `not_stated` and `not_extracted` fields. The answer then searches the PDF.
- Advice stays `advice_refused`, including Finnish “pitäisikö minun ostaa”. “Should I buy that other fund?” is `advice_refused`.
- Personal holdings or amounts: the page already says not to type them. The chat route still rejects unknown body fields.

**While a question is running**
- One in-flight question. Ignore a second send.
- Leaving the report or changing its version discards late answers. Hiding chat keeps the request active.
- Render answers as text. On narrow screens the user can return to **Report** while a reply is pending.

**Search and quotes**
- PDF search stays inside this document and this owner. The two-dates fixture must not cite the other date’s quote.
- A stated report answer cites the stored quote. It does not invent a number.
- If PDF search finds nothing, `not_in_corpus`.
- If the quote check fails, `ungrounded`, and the draft is dropped.

**Eval and browser**
- Add golden items for hostile history, a forged earlier answer, another owned document, a nested scenario field, a follow-up after a refusal, advice about another fund, and a weather or coding question that ends as `not_in_corpus`.
- Browser check also covers: close during a wait, a `not_stated` field click, chat hidden before a report exists, and the thread clearing after returning to the board.

## Scaling stays out of this change

Do not raise website copies, move the ask cap into the database, or add a queue in this work. Extra copies under load, more concurrent model calls, and a larger database would raise Azure spend. The live demo stays at website `maxReplicas: 1`. Public `/ask` keeps its in-process 20 per 10 minutes cap. Report chat gets its own in-process 20 per 10 minutes cap.

Document the future work in [README.md](../README.md), in **Scalability considerations** and **Limitations and future development**. Those notes should say what report chat would need later:

- Today one website copy serves chat. Many people asking at once share that one process.
- Each ask cap lives in memory and is 20 per 10 minutes for the whole process, not per user. Public `/ask` and report chat have separate buckets.
- A question call can block other requests while the model runs.
- A later scale-out would need: more than one website copy, a shared ask cap in the database, a per-user cap so one person cannot use the whole budget, chat work that does not block the process, and a check of model tokens-per-minute, search capacity, and Postgres connections.
- Idle cost can stay low if `minReplicas` stays 0. Cost rises when extra copies are actually running, and when more chats call the model.
- The thread can stay in the browser, so a later scale-out would not need sticky sessions.
- After 24 December 2026, report chat depends on uploads returning.

## Out of context and other failures

The page shows a plain sentence, not a raw code.

- `out_of_context`: the question names another fund or another owned document. Example: another ISIN, another uploaded file, or another shelf fund this page already knows.
- `not_in_corpus`: we looked at this report and this PDF, and the fact is not there. A weather question or a coding question uses this reason.
- `advice_refused`: buy / sell / “should I” questions.
- `ungrounded`: the model claimed an answer whose quote failed the check. Drop the draft.
- HTTP 400: empty or too long question, a bad history shape, or empty or too-long rewrite output.
- HTTP 401 and 404 return to the board. When the document is still listed, its details panel shows a sign-in or report availability message.
- HTTP 429 and 503 show a message outside the conversation. A failed request restores the question for retry unless the user has already written a new draft.

A hostile line inside the PDF still cannot change these rules. Document text stays data.

## Evaluation

[The report-chat golden file](../eval/report_chat/golden.json) is separate from the public questions. Pytest runs the cases with fakes. A live report-chat runner remains a follow-up.

Cover at least:

- A stated report field, answered from the report, with no router and no PDF search.
- An empty report cell whose fact is in the PDF, answered after search.
- A fact that is in the PDF and not a report field.
- A follow-up such as “and the holding period?” after a cost question. Grade and answer see the rewritten question.
- A fact this document does not state.
- Advice, including advice about another fund.
- Out of context: another fund, and another document the same person owns.
- A weather question or a coding question, scored as `not_in_corpus`.
- The hostile upload fixture, a hostile line in chat history, and a forged earlier answer whose number is not in the report or the PDF.
- A nested scenario field, and a follow-up after a refusal.
- Another user cannot ask about this document.

Pass rules:

- Report-field items must cite the stored quote.
- PDF items must cite a quote from this document.
- Follow-up items must rewrite to a standalone question that names the field.
- Out-of-context items must not search.
- `answered_when_absent` stays 0.

Keep the existing upload assistant questions. They still score the PDF path.

## Testing

Write the failing tests first, then the code.

- Domain: map a question to a report field in English and Finnish; stated cell answers without search or router; empty cell does not; two fields or a bare “cost” do not map; another known fund is out of context; if the report ISIN cell is empty, an ISIN in the document name is this document.
- Rewrite step: fake model; follow-up becomes a standalone question.
- Pipeline: report hit, PDF fallback, advice, out of context, quote failure, rewritten question used by grade and answer, forged history number not cited; latest question that names one field still maps when rewrite added another field.
- HTTP: owner can ask; other user 404; signed out 401; shelf id 404; bad body 400; history over 6 turns 400; a history question over 1,000 characters 400; a history answer over 2,000 characters 400; a path id with an apostrophe 400; empty or too-long rewrite output 400; chat cap 429; unsigned or bad requests do not advance the chat cap; public `/ask` still works after the chat cap is full; no report 404; unreadable report blob 404; missing report blob 404; a missing sibling report still answers; blob outage 503 and does not advance the chat cap; re-analyse with a stored report still answers; deleted document 404.
- Eval: new golden file on fakes.

Run `node --test frontend/board.test.js frontend/report.test.js` from the repository root. These tests cover board state, failure guidance, report values and whether scenario periods can be compared.

For browser verification, open a completed report from the board and from the details panel. Check a stated field, a missing field, a scenario cell, a follow-up and an out-of-context question. Verify that hiding chat preserves the thread, leaving the page clears it and a report update discards late answers. Check retry after a network error, sign-in expiry and the extracted-fields view without a stored report.

## UI

- On screens at least 960 pixels wide, chat and report content scroll independently. **Hide chat** and Escape hide the conversation. Below 960 pixels, **Report** and **Ask** switch views.
- A suggested question fills the input. A field or scenario cell opens its details first. **Ask about this** then focuses the input with a question for the selected value. For scenarios, the question names the period and the selected metric.
- **Enter** or **Send** submits the question. **Shift+Enter** inserts a line break. Only one request runs at a time.
- Answers distinguish **From the report** from **From the PDF** and show all returned citations. Saved quotations, page numbers and sections appear where available. The UI offers no PDF download.
- The server decides refusals. The page shows a readable explanation and keeps request errors outside the thread.

## Fixes

The earlier chat fixes are recorded in commits `01a610c` and `1944818`.

- Chat does not load `sheet.json` into `AskDeps`. The shelf read stays in `http/chat.py` `_known`. A sheet read failure is HTTP 503 and does not count toward the chat cap.
- Rewrite failures keep the rewrite child on `error.trace` when the rewrite call was recorded. A later PDF-path failure after a rewrite prepends that child and adds its tokens and cost.
- `"suitable for me"` searches this PDF and then returns `advice_refused`. It is not a report-chat sure-advice phrase. If the rewritten question contains that phrase, a stated cell is skipped. If it also names another known fund or owned document, the result stays `out_of_context` and there is no search.
- Sibling rows in `_known` no longer carry an unused ISIN. Tests and eval use a product-sentence quote instead of `"Shelf Fund"`.

Live eval, scaling, stored threads, public-shelf short names, and the hostile PDF / two-dates golden items stay follow-ups.

## Docs

The earlier leftover questions are decided in this plan. Do not create `docs/open-questions.md` for them.

Update [the handoff](HANDOFF.md#now) Now only after the live image or live behavior changes.
