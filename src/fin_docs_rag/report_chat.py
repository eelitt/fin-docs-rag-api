import time
from dataclasses import dataclass

from fin_docs_rag.domain.models import GROUNDING_VERSION, Answer, RequestEnvelope
from fin_docs_rag.domain.report_chat import (
    contextual_lookup,
    map_report_field,
    out_of_context,
    report_answer,
    stated_cell,
    sure_advice,
)
from fin_docs_rag.domain.verify import one_figure_matches, quote_has_unit
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.steps.rewrite import rewrite_followup
from fin_docs_rag.trace import root_span

OUT_OF_CONTEXT = "out_of_context"


class ChatRejected(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        self.trace: dict | None = None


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
        if sure_advice(ask.question):
            return _done(ask, None, [], "advice_refused", [], children, started, None)
        if ask.history:
            rewritten, call = rewrite_followup(ask.question, ask.history, deps.chat)
            children.append(("rewrite", call))
            rewritten = rewritten.strip()
            if not rewritten:
                raise ChatRejected("empty_question")
            if len(rewritten) > 1000:
                raise ChatRejected("question_too_long")
            if contextual_lookup(ask.question):
                previous = ask.history[-1]["question"]
                prior_field = map_report_field(previous, ask.known)
                if prior_field and prior_field == map_report_field(rewritten, ask.known):
                    question = previous
        if sure_advice(question):
            return _done(ask, None, [], "advice_refused", [], children, started, None)
        if out_of_context(ask.question, ask.known) or out_of_context(question, ask.known):
            return _done(ask, None, [], OUT_OF_CONTEXT, [], children, started, None)
        path = map_report_field(ask.question, ask.known)
        if path is None and contextual_lookup(ask.question):
            path = map_report_field(question, ask.known)
        fields = ask.report.get("fields") or {}
        cell = stated_cell(fields, path) if path and ask.report.get("grounding_version") == GROUNDING_VERSION else None
        if cell:
            citation = cell.get("citation")
            quote = cell["quote"]
            number = cell.get("number")
            if (
                not isinstance(citation, dict) or citation.get("source_id") != ask.document_id
                or not isinstance(quote, str) or citation.get("quote") != quote
                or not quote_has_unit(path, quote)
                or (number is not None and (
                    type(number) not in (int, float) or not one_figure_matches(quote, number)
                ))
            ):
                cell = None
        if "suitable for me" in ask.question.casefold():
            question = ask.question
        elif cell is not None and "suitable for me" not in question.casefold():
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
    except ChatRejected as error:
        error.trace = _span(ask, children, [], error.code, started)
        raise
    except DependencyFailure as error:
        if ask.history and not children and deps.chat.last_call is not None:
            children.append(("rewrite", deps.chat.last_call))
        if children and error.trace is None:
            error.trace = _span(ask, children, [], None, started)
        elif children and error.trace is not None:
            rewrite_span = _span(ask, children, [], error.trace.get("reason"), started)
            error.trace = dict(error.trace)
            error.trace["children"] = rewrite_span["children"] + list(error.trace.get("children") or [])
            error.trace["total_tokens"] = rewrite_span["total_tokens"] + int(error.trace.get("total_tokens") or 0)
            error.trace["cost_usd"] = rewrite_span["cost_usd"] + float(error.trace.get("cost_usd") or 0)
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
