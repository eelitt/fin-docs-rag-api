# Report modal chat

## What we are building

A signed-in person opens a finished report and can ask questions about **that** report. The chat sits in the report modal in [frontend/src/DocumentPanel.jsx](frontend/src/DocumentPanel.jsx).

Decisions already made:

- Use **both** sources. If the stored report has a stated cell for the asked field, answer from that cell. If the cell is empty, or the question is not a report field, search this document’s PDF.
- Chat is **multi-turn**. The thread lives in the browser while the modal is open. The server does not store questions.
- A follow-up is **rewritten** into a standalone question, then answered. Closing the modal, pressing Escape, or using Back to overview clears the thread. Reopening the same report starts a new conversation. A later visit does not restore the thread.
- The public question box stays single-turn.
- `POST /ask` with `scope: document` stays as it is. The modal calls only the new chat route. The unused helpers in [frontend/src/useDocuments.js](frontend/src/useDocuments.js) stay unused.
- This change does **not** scale the website out. Current Azure size stays. Future scaling needs are written in the README.
- After 24 December 2026, report chat stops with uploads and returns when uploads return.

The PDF is not re-read on each question. Upload already indexed it. Report answers are cheap and stay tied to the quotes on screen. PDF search covers facts the report does not print.

Private uploads, and this chat, depend on Basic search, Postgres, and Service Bus. Those are due to be removed before 24 December 2026.

## How one question is answered

```mermaid
flowchart TD
  ask[User asks in the report modal]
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
  pdf -->|fact found and quote checks| reportHit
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

Keep the unused helpers in [frontend/src/useDocuments.js](frontend/src/useDocuments.js) from becoming a second ask path. The modal calls the new route.

## Also included in this change

These are part of the work, not later extras.

- Check ownership on every chat call.
- Chat only when a stored report exists.
- Cap history at 6 turns. Each history question is at most 1,000 characters. Each history answer is at most 2,000 characters. A longer history is HTTP 400.
- Trace without the question, same as `/ask`. Chat traces stay off the stored question log. Showing them on the admin Evaluation page can wait.
- One in-flight question per modal. Disable send while it runs.
- Mark each answer as from the report or from the document.
- Click a report field or scenario cell to fill the question box.
- A first question that hits a stated report field skips the router and search. A follow-up adds one rewrite call. A PDF fallback costs the same as today’s document ask.
- This feature stops working when uploads are removed before 24 December 2026, unless that stack stays.
- Separate chat cap, so report chat cannot starve public `/ask`.

## Edge cases

Handle these in code and tests.

**When chat is allowed**
- Chat only when a stored report exists. Analysis fields alone are not enough. The modal can show fields before a report file exists. In that state, show the analysis and say questions open when the report is ready. Hide the chat box.
- No stored report: 404. A document that is still processing and has never finished a report cannot chat. A failed report stage with indexed chunks still cannot chat.
- A report row whose blob is missing or unreadable is treated as no stored report: 404.
- Re-analyse: chat can use the existing report while a new analysis runs. A stale version returns HTTP 409 with `error: "report_updated"`, the current `report_version`, and the current `report` before using the model or counting against the cap. A newer report from polling or HTTP 409 clears the thread and draft, drops pending answers, and leaves Send usable. A missing report returns 404.
- Skip a missing or unreadable sibling report. A dependency outage during sign-in, ownership lookup, or report and shelf reads is HTTP 503.
- Delete while the modal is open: the next chat call is 404, the report modal closes, and document details stay open.
- Sign-out, an expired token, or HTTP 401: close the modal and show “Sign in again to ask about this report.”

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
- Clicking a `not_stated` or `not_extracted` field still fills the question. The answer then searches the PDF.
- Advice stays `advice_refused`, including Finnish “pitäisikö minun ostaa”. “Should I buy that other fund?” is `advice_refused`.
- Personal holdings or amounts: the page already says not to type them. The chat route still rejects unknown body fields.

**While a question is running**
- One in-flight question. Ignore a second send.
- Close, Escape, Back to overview, or switch document while waiting: drop the late response. Do not show it on another report.
- Render answers as text, not HTML.
- On a small screen the chat stays inside the modal and the modal can scroll.

**Search and quotes**
- PDF search stays inside this document and this owner. The two-dates fixture must not cite the other date’s quote.
- A stated report answer cites the stored quote. It does not invent a number.
- If PDF search finds nothing, `not_in_corpus`.
- If the quote check fails, `ungrounded`, and the draft is dropped.

**Eval and browser**
- Add golden items for hostile history, a forged earlier answer, another owned document, a nested scenario field, a follow-up after a refusal, advice about another fund, and a weather or coding question that ends as `not_in_corpus`.
- Browser check also covers: close during a wait, a `not_stated` field click, chat hidden before a report exists, and the thread clearing after Back to overview.

## Scaling stays out of this change

Do not raise website copies, move the ask cap into the database, or add a queue in this work. Extra copies under load, more concurrent model calls, and a larger database would raise Azure spend. The live demo stays at website `maxReplicas: 1`. Public `/ask` keeps its in-process 20 per 10 minutes cap. Report chat gets its own in-process 20 per 10 minutes cap.

Document the future work in [README.md](README.md), in **Scalability considerations** and **Limitations and future development**. Those notes should say what report chat would need later:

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
- HTTP 401: not signed in. The page closes the modal and shows “Sign in again to ask about this report.”
- HTTP 404: not this user’s document, a shelf document, or no stored report yet. The page closes the report modal and leaves document details open.
- HTTP 429: ask cap. The modal shows a plain sentence.
- HTTP 503: search, model, or blob store down. The modal shows a plain sentence.

A hostile line inside the PDF still cannot change these rules. Document text stays data.

## Evaluation

Add a golden file for this chat, separate from the public 29-question set. Score steps on their own, same idea as today. No judge model. Pull-request CI uses fakes and spends no tokens. Live eval stays manual. Add the new golden file to the manual `live-eval` workflow in this change if that workflow is easy to extend. Otherwise record that live run as a follow-up.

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
- After UI work: open a finished report in the browser, ask a report question, ask a follow-up, click a field to ask, check the source label, ask an out-of-context question, close the modal and confirm the thread is gone. Also close during a wait, click a `not_stated` field, open a modal before a report exists, and use Back to overview.

There are no frontend unit tests today. Browser check is the UI proof.

## UI

Fit the current report modal: white panel, Manrope / DM Sans, quiet buttons, `#233149` text, `#edf0f4` borders.

- Put the chat under the analysis, still inside the modal, and only when `document.report` exists.
- If the modal opened from analysis fields alone, show the analysis and say questions open when the report is ready.
- Short hint: ask about this report. Do not type personal data.
- Example chips: a report field, a follow-up, an out-of-context question, an advice question. A chip fills the box and waits for Send.
- Thread of user and assistant lines. Show the quote under an answer.
- Show whether the answer came from the report or from the document, and only when there is an answer.
- Show a plain sentence for each reason, including 429 and 503. Do not show the raw code. Do not show the trace panel in the modal.
- Clicking a report field or scenario cell fills the question box. Summary sentences stay plain text.
- Disable send while a question is running.
- Keep the existing focus trap and Escape close. Include the new input in the trap.
- When a newer stored report arrives, clear the thread, say the report was updated, and leave Send usable.
- On HTTP 401, close the modal and show “Sign in again to ask about this report.”
- Do not copy refusal rules into the page. The server decides.

## Fixes

These repairs are on this branch, uncommitted.

- Chat does not load `sheet.json` into `AskDeps`. The shelf read stays in `http/chat.py` `_known`. A sheet read failure is HTTP 503 and does not count toward the chat cap.
- Rewrite failures keep the rewrite child on `error.trace` when the rewrite call was recorded. A later PDF-path failure after a rewrite prepends that child and adds its tokens and cost.
- `"suitable for me"` searches this PDF and then returns `advice_refused`. It is not a report-chat sure-advice phrase. If the rewritten question contains that phrase, a stated cell is skipped. If it also names another known fund or owned document, the result stays `out_of_context` and there is no search.
- A network error clears the question box. HTTP 404 closes the report modal and leaves document details open.
- Sibling rows in `_known` no longer carry an unused ISIN. Tests and eval use a product-sentence quote instead of `"Shelf Fund"`.

Live eval, scaling, stored threads, public-shelf short names, and the hostile PDF / two-dates golden items stay follow-ups.

## Docs

The earlier leftover questions are decided in this plan. Do not create [docs/open-questions.md](docs/open-questions.md) for them.

Update [docs/HANDOFF.md](docs/HANDOFF.md) Now only after the live image or live behavior changes.
