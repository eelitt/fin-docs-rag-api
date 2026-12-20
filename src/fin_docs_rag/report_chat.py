import time
from dataclasses import dataclass

from fin_docs_rag.domain.models import Answer, RequestEnvelope
from fin_docs_rag.domain.report_chat import (
    map_report_field,
    named_report_fields,
    out_of_context,
    report_answer,
    stated_cell,
    sure_advice,
)
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.steps.rewrite import rewrite_followup
from fin_docs_rag.trace import root_span

OUT_OF_CONTEXT = "out_of_context"


class ChatRejected(Exception):
    def __init__(self, code: str) -> None:
        self.code = code


@dataclass(frozen=True)
class ChatAsk:
    request_id: str
    owner_id: str
    document_id: str
    document_name: str
    question: str
    history: list[dict]
    report: dict
    known: dict


@dataclass(frozen=True)
class ChatResult:
    answer: Answer
    source: str | None


def answer_report_chat(ask: ChatAsk, deps: AskDeps) -> ChatResult:
    started = time.perf_counter()
    children = []
    question = ask.question
    deps.chat.last_call = None
    deps.embedder.last_call = None
    try:
        if ask.history:
            rewritten, call = rewrite_followup(ask.question, ask.history, deps.chat)
            children.append(("rewrite", call))
            question = rewritten.strip()
            if not question:
                raise ChatRejected("empty_question")
            if len(question) > 1000:
                raise ChatRejected("question_too_long")
        if sure_advice(question):
            return _done(ask, None, [], "advice_refused", [], children, started, None)
        if out_of_context(question, ask.known):
            return _done(ask, None, [], OUT_OF_CONTEXT, [], children, started, None)
        named = named_report_fields(ask.question)
        if len(named) == 1:
            path = named[0]
        elif not named:
            path = map_report_field(question)
        else:
            path = None
        fields = ask.report.get("fields") or {}
        cell = stated_cell(fields, path) if path else None
        if cell is not None:
            prose, citation = report_answer(path, cell)
            return _done(ask, prose, [citation], None, [], children, started, "report")
        found = answer_question(
            RequestEnvelope(
                ask.request_id,
                "demo",
                (),
                question,
                "document",
                ask.owner_id,
                ask.document_id,
            ),
            deps,
        )
    except ChatRejected:
        raise
    except DependencyFailure as error:
        if children and error.trace is None:
            error.trace = _span(ask, children, [], None, started)
        raise
    source = "document" if found.answer else None
    merged = _merge(found, children, started, ask)
    return ChatResult(merged, source)


def _done(ask, prose, citations, reason, kept, children, started, source) -> ChatResult:
    answer = Answer(
        request_id=ask.request_id,
        reason=reason,
        answer=prose,
        citations=tuple(citations),
        chunk_ids=tuple(kept),
        documents_searched=(),
        trace=_span(ask, children, kept, reason, started),
    )
    return ChatResult(answer, source)


def _merge(found: Answer, rewrite_children, started, ask: ChatAsk) -> Answer:
    if not rewrite_children:
        return found
    trace = dict(found.trace)
    rewrite_span = _span(ask, rewrite_children, [], found.reason, started)
    trace["children"] = rewrite_span["children"] + list(found.trace.get("children") or [])
    trace["total_tokens"] = rewrite_span["total_tokens"] + int(found.trace.get("total_tokens") or 0)
    trace["cost_usd"] = rewrite_span["cost_usd"] + float(found.trace.get("cost_usd") or 0)
    trace["latency_ms"] = int((time.perf_counter() - started) * 1000)
    return Answer(
        found.request_id,
        found.reason,
        found.answer,
        found.citations,
        found.chunk_ids,
        found.documents_searched,
        trace,
    )


def _span(ask: ChatAsk, children, chunk_ids, reason, started) -> dict:
    return root_span(
        request_id=ask.request_id,
        caller="demo",
        instrument_ids=(),
        latency_ms=int((time.perf_counter() - started) * 1000),
        reason=reason,
        chunk_ids=list(chunk_ids),
        children=children,
    )
