import re
import time
from dataclasses import dataclass, replace

from fin_docs_rag.domain.calculate import cited, compare_sentence, lookup_sentence
from fin_docs_rag.domain.isin import is_isin, isins_in
from fin_docs_rag.domain.models import (
    GROUNDING_VERSION,
    NUMERIC_COLUMNS,
    Answer,
    Chunk,
    RequestEnvelope,
    Route,
    cell_from_dict,
)
from fin_docs_rag.domain.scope import document_scope, owned_and_public_scope, owned_scope
from fin_docs_rag.domain.verify import (
    citation_for, conflicting_field_values, evidence_row, figures_in, financial_fields, quote_has_unit, quote_in_text,
)
from fin_docs_rag.ports import Chat, DependencyFailure, Embedder, ModelCall, Searcher
from fin_docs_rag.steps.answer import draft_answer
from fin_docs_rag.steps.grade import grade
from fin_docs_rag.steps.retrieve import retrieve
from fin_docs_rag.steps.route import route_question
from fin_docs_rag.trace import root_span

_PERIOD = re.compile(r"\b[1-9]\d*\s*[- ]?\s*(?:years?|vuot\w*|months?|kuukautta)\b", re.I)
_DATE = re.compile(r"\b\d{1,2}\.\d{1,2}\.\d{4}\b")
_CURRENCY = re.compile(r"\b(?:EUR|USD|GBP|SEK)\b|[€$£]", re.I)


@dataclass
class AskDeps:
    chat: Chat
    embedder: Embedder
    search: Searcher
    sheet: dict


def answer_question(envelope: RequestEnvelope, deps: AskDeps) -> Answer:
    started = time.perf_counter()
    children: list[tuple[str, ModelCall]] = []
    pre_grade: list[str] = []
    phase = {"route": None, "kept": [], "draft": None, "retrieval_attempts": 0, "retrieval_ms": 0}
    deps.chat.last_call = None
    deps.embedder.last_call = None
    try:
        decided, router_call = route_question(envelope.question, envelope.instrument_ids, deps.chat)
        children.append(("router", router_call))
        phase["route"] = _route_body(decided)
        prose, citations, reason, kept_ids, searched, pre_grade = _after_route(
            envelope, decided, deps, children, pre_grade, phase
        )
    except DependencyFailure as error:
        _capture(error, children, deps)
        error.trace = _span(envelope, children, pre_grade, None, started, phase)
        raise
    return Answer(
        request_id=envelope.request_id,
        reason=reason,
        answer=prose,
        citations=tuple(citations),
        chunk_ids=tuple(kept_ids),
        documents_searched=tuple(searched),
        trace=_span(envelope, children, pre_grade, reason, started, phase),
    )


def _after_route(envelope, decided, deps, children, pre_grade, phase):
    question = envelope.question
    if _suitable_for_me(question):
        _prose, _citations, _reason, _kept, _searched, pre_grade = _search(
            envelope, decided, _subjects(envelope), deps, children, phase
        )
        return None, [], "advice_refused", [], [], pre_grade
    if _sure_advice(question) or (decided.intent == "advice" and decided.advice_confidence == "high"):
        return None, [], "advice_refused", [], [], pre_grade
    if envelope.scope_kind in ("document", "owned"):
        return _search(envelope, decided, _subjects(envelope), deps, children, phase)
    rows = {row["isin"]: row for row in deps.sheet["funds"]}
    subjects = _subjects(envelope)
    if _long_report(question):
        return _search(envelope, decided, subjects, deps, children, phase)
    decided = _sri_from_question(question, decided, subjects, rows)
    fields = financial_fields(question)
    if not fields and re.search(r"\bcheaper\b", question, re.I):
        fields = {"ongoing_charge"}
    field = next(iter(fields)) if len(fields) == 1 else ""
    verified_sheet = (
        deps.sheet.get("grounding_version") == GROUNDING_VERSION
        and not any(pattern.search(question) for pattern in (_PERIOD, _DATE, _CURRENCY))
    )
    if verified_sheet and _is_lookup(decided, subjects, rows, field):
        prose, citations = _lookup(subjects[0], field, rows[subjects[0]])
        return prose, citations, None, [], [], pre_grade
    if verified_sheet and _is_compare(decided, subjects, rows, field):
        prose, citations = _compare(subjects[0], rows[subjects[0]], subjects[1], rows[subjects[1]], field)
        return prose, citations, None, [], [], pre_grade
    return _search(envelope, decided, subjects, deps, children, phase)


def _route_body(decided: Route) -> dict:
    return {
        "intent": decided.intent,
        "advice_confidence": decided.advice_confidence,
        "comparison_field": decided.comparison_field,
        "funds": list(decided.funds),
        "search_query": decided.search_query,
    }


def _search(envelope, decided, subjects, deps, children, phase):
    result = _search_once(envelope, decided, subjects, deps, children, phase)
    if result[2] == "not_in_corpus" and decided.search_query.strip().casefold() not in {"", envelope.question.casefold()}:
        return _search_once(envelope, replace(decided, search_query=envelope.question), subjects, deps, children, phase)
    return result


def _search_once(envelope, decided, subjects, deps, children, phase):
    names = [fund for fund in decided.funds if fund and not is_isin(fund)]
    query = decided.search_query.strip() or envelope.question
    for name in names:
        if name.casefold() not in query.casefold():
            query = f"{query} {name}"
    retrieval_started = time.perf_counter()
    phase["retrieval_attempts"] += 1
    try:
        chunks, embed_call = retrieve(
            query, subjects or None, deps.embedder, deps.search, envelope.question, _scope(envelope)
        )
    finally:
        phase["retrieval_ms"] += int((time.perf_counter() - retrieval_started) * 1000)
    children.append(("embed", embed_call))
    if envelope.scope_kind == "document":
        chunks = [chunk for chunk in chunks if chunk.doc_id == envelope.scope_document_id]
    pre_grade = [chunk.id for chunk in chunks]
    phase["kept"] = []
    phase["draft"] = None
    titles = _titles(chunks)
    if not chunks:
        return None, [], "not_in_corpus", [], titles, pre_grade
    kept, grade_call = grade(envelope.question, envelope.instrument_ids, chunks, deps.chat)
    children.append(("grade", grade_call))
    if not subjects and names:
        named = [chunk for chunk in kept if any(_name_in_chunk(name, chunk) for name in names)]
        kept = named or kept
    phase["kept"] = [chunk.id for chunk in kept]
    if not kept:
        return None, [], "not_in_corpus", [], titles, pre_grade
    draft, answer_call = draft_answer(envelope.question, envelope.instrument_ids, kept, deps.chat)
    children.append(("answer", answer_call))
    by_id = {chunk.id: chunk for chunk in kept}
    kept_ids = [chunk.id for chunk in kept]
    if draft.get("reason") == "advice_refused":
        return None, [], "advice_refused", [], [], pre_grade
    if not draft.get("can_answer"):
        reason = "ungrounded" if draft.get("reason") == "ungrounded" else "not_in_corpus"
        return None, [], reason, kept_ids, titles, pre_grade
    citations, drop = _verified_citations(envelope.question, decided, subjects, draft, by_id, chunks)
    phase["draft"] = {
        "can_answer": True, "reason": draft.get("reason") or "",
        "citations": draft.get("citations", []),
    }
    if drop:
        phase["draft"]["drop"] = drop
        return None, [], "ungrounded", kept_ids, [], pre_grade
    return "\n".join(citation.quote for citation in citations), citations, None, kept_ids, [], pre_grade


def _verified_citations(question, decided, subjects, draft, chunks, retrieved):
    fields = financial_fields(question)
    if "product_name" in fields and not re.search(r"product name|tuotteen nimi", question, re.I):
        fields.remove("product_name")
    if len(fields) > 1:
        return [], "multiple fields require separately verified evidence"
    field = next(iter(fields), decided.comparison_field)
    if re.search(r"scenario|skenaario|stress", question, re.I):
        from fin_docs_rag.domain.report_chat import map_report_field

        field = map_report_field(question) or "unsupported_scenario"
    if _PERIOD.search(question):
        if not field.startswith("performance_scenarios."):
            return [], "period not established"
    dates = set(_DATE.findall(question))
    currencies = set(_CURRENCY.findall(question))
    citations = []
    cited_names = set()
    values = {}
    named = [name.casefold() for name in decided.funds if name and not is_isin(name)]
    mentioned = [name for name in named if name in question.casefold()]
    if mentioned:
        named = mentioned
    elif subjects:
        named = []
    for item in draft.get("citations") or []:
        chunk = chunks.get(item["chunk_id"])
        quote = item["quote"]
        if chunk is None or not quote_in_text(quote, chunk.text):
            return [], "quote not in the chunk"
        selected_field = field or item.get("field", "")
        if selected_field:
            row = evidence_row(selected_field, chunk, quote)
            if row is None or not quote_has_unit(selected_field, quote):
                return [], "field or unit not established"
            if selected_field in NUMERIC_COLUMNS and conflicting_field_values(
                selected_field, [part for part in chunks.values() if part.doc_id == chunk.doc_id]
            ):
                return [], "conflicting values"
            key = (chunk.doc_id, selected_field)
            numbers = tuple(figures_in(row))
            if key in values and values[key] != numbers:
                return [], "conflicting values"
            values[key] = numbers
            quote = row
        else:
            context = [line.strip() for line in chunk.text.splitlines()
                       if quote_in_text(quote, line)]
            if len(set(context)) != 1:
                return [], "excerpt context not established"
            quote = context[0]
        if not quote_in_text(quote, chunk.text):
            return [], "excerpt exceeds evidence limits"
        named_context = " ".join((chunk.title, chunk.section, quote)).casefold()
        matching_names = {name for name in named if name in named_context}
        if named and not matching_names:
            return [], "fund not established"
        cited_names.update(matching_names)
        if dates and any(date not in quote and not any(
            part.doc_id == chunk.doc_id and part.section in {"preamble", "purpose", "product", "what"}
            and any(line.strip() == date for line in part.text.splitlines())
            for part in retrieved
        ) for date in dates):
            return [], "document date not established"
        for currency in currencies:
            aliases = {"eur": r"eur|euroa?|€", "usd": r"usd|dollars?|\$", "gbp": r"gbp|pounds?|£"}
            pattern = aliases.get({"€": "eur", "$": "usd", "£": "gbp"}.get(currency, currency.casefold()), currency)
            if not re.search(r"(?<!\w)(?:" + pattern + r")(?!\w)", quote, re.I):
                return [], "currency not established"
        citation = citation_for(chunk, quote)
        if citation not in citations:
            citations.append(citation)
    if not citations:
        return [], "quote not in the chunk"
    cited_docs = {citation.source_id for citation in citations}
    if len(subjects) > 1 and not set(subjects).issubset(cited_docs):
        return [], "fund not established"
    if not set(named).issubset(cited_names):
        return [], "fund not established"
    return citations, None


def _scope(envelope):
    kind = envelope.scope_kind
    if kind is None:
        return None
    if kind == "document":
        return document_scope(envelope.owner_id, envelope.scope_document_id)
    if kind == "owned":
        return owned_scope(envelope.owner_id)
    if kind == "owned_and_public":
        return owned_and_public_scope(envelope.owner_id)
    raise ValueError(f"unknown scope: {kind}")


def _subjects(envelope) -> list[str]:
    return list(envelope.instrument_ids) or isins_in(envelope.question)


_SURE_ADVICE = (
    "should i buy",
    "pitäisikö minun ostaa",
    "split my savings",
    "good investment",
)


def _suitable_for_me(question: str) -> bool:
    return "suitable for me" in question.casefold()


def _sure_advice(question: str) -> bool:
    folded = question.casefold()
    return any(phrase in folded for phrase in _SURE_ADVICE)


def _long_report(question: str) -> bool:
    return "long report" in question.casefold()


def _sri_from_question(question: str, decided: Route, subjects: list[str], rows: dict) -> Route:
    if "risk indicator" not in question.casefold():
        return decided
    present = [isin for isin in subjects if isin in rows]
    if len(present) == 1:
        intent = "lookup"
    elif len(present) == 2:
        intent = "compare"
    else:
        return decided
    return Route(intent, decided.advice_confidence, decided.funds, "sri", decided.search_query)


def _is_lookup(decided: Route, subjects: list[str], rows: dict, field: str) -> bool:
    return (
        decided.intent == "lookup"
        and field in NUMERIC_COLUMNS
        and len(subjects) == 1
        and subjects[0] in rows
    )


def _is_compare(decided: Route, subjects: list[str], rows: dict, field: str) -> bool:
    return (
        decided.intent == "compare"
        and field in NUMERIC_COLUMNS
        and len(subjects) == 2
        and subjects[0] in rows
        and subjects[1] in rows
    )


def _lookup(isin: str, field: str, row: dict):
    cell = cell_from_dict(row[field])
    holding = cell_from_dict(row["holding_period"]) if field in ("ongoing_charge", "entry_cost", "exit_cost") else None
    return lookup_sentence(isin, field, cell, holding), cited(cell)


def _compare(isin_a: str, row_a: dict, isin_b: str, row_b: dict, field: str):
    cell_a = cell_from_dict(row_a[field])
    cell_b = cell_from_dict(row_b[field])
    holding_a = cell_from_dict(row_a["holding_period"])
    holding_b = cell_from_dict(row_b["holding_period"])
    sentence = compare_sentence(isin_a, cell_a, isin_b, cell_b, field, holding_a, holding_b)
    return sentence, cited(cell_a) + cited(cell_b)


def _name_in_chunk(name: str, chunk: Chunk) -> bool:
    folded = name.casefold()
    return folded in chunk.text.casefold() or folded in chunk.title.casefold()


def _titles(chunks: list[Chunk]) -> list[str]:
    titles: list[str] = []
    for chunk in chunks:
        title = chunk.title or chunk.doc_id
        if title not in titles:
            titles.append(title)
    return titles


def _capture(_error: DependencyFailure, children, deps: AskDeps) -> None:
    known = {call for _, call in children}
    if deps.embedder.last_call is not None and deps.embedder.last_call not in known:
        children.append(("embed", deps.embedder.last_call))
    if deps.chat.last_call is not None and deps.chat.last_call not in known:
        children.append((_chat_name(children), deps.chat.last_call))


def _chat_name(children) -> str:
    seen = {name for name, _call in children}
    if "router" not in seen:
        return "router"
    if "grade" not in seen:
        return "grade"
    return "answer"


def _span(envelope, children, pre_grade, reason, started, phase) -> dict:
    elapsed = int((time.perf_counter() - started) * 1000)
    span = root_span(
        request_id=envelope.request_id,
        caller=envelope.caller,
        instrument_ids=envelope.instrument_ids,
        latency_ms=elapsed,
        reason=reason,
        chunk_ids=pre_grade,
        children=children,
    )
    span["route"] = phase["route"]
    span["kept"] = list(phase["kept"])
    span["draft"] = phase["draft"]
    span["retrieval_attempts"] = phase["retrieval_attempts"]
    span["retrieval_ms"] = phase["retrieval_ms"]
    return span
