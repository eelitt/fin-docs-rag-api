import logging
import uuid
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.records import Document, User
from fin_docs_rag.domain.report_chat import known_context
from fin_docs_rag.http.ask import public_trace
from fin_docs_rag.http.limits import BodyTooLarge, RequestBudget, client_address, limited_json
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.http.stored_report import stored_report
from fin_docs_rag.ports import BlobStore, DependencyFailure, DocumentStore, EvalLog, JobStore
from fin_docs_rag.report_chat import ChatAsk, ChatRejected, ChatResult
from fin_docs_rag.trace import operational_trace

logger = logging.getLogger(__name__)

_FIELDS = {"question", "history", "report_version"}
_HISTORY = {"question", "answer"}
_HISTORY_LIMIT = 6
_HISTORY_QUESTION = 1000
_HISTORY_ANSWER = 2000


def register_chat(
    app: FastAPI,
    *,
    chat_document: Callable[[ChatAsk], ChatResult] | None,
    now: Callable[[], float],
    early_budget: RequestBudget,
    model_budget: RequestBudget,
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    jobs: JobStore | None,
    uploads: BlobStore | None,
    read_sheet: Callable[[], dict],
    record: Callable[[dict], None],
    eval_log: EvalLog | None = None,
    clock=None,
) -> None:
    def record_chat(status, reason, started, trace=None, source=None, request_id=None, kept=0):
        summary = {
            "surface": "report_chat",
            "http_status": status,
            "reason": reason,
            "latency_ms": int((now() - started) * 1000),
        }
        if request_id is not None:
            data = trace or {}
            children = operational_trace(data).get("children", [])
            summary.update(
                request_id=request_id, source=source,
                retrieved_count=len(data.get("chunk_ids") or []), kept_count=kept,
                retrieval_attempts=data.get("retrieval_attempts", 0), retrieval_ms=data.get("retrieval_ms", 0),
                rewritten=any(call.get("name") == "rewrite" for call in children),
                total_tokens=data.get("total_tokens", 0), cost_usd=data.get("cost_usd", 0),
                children=children,
            )
        try:
            record(summary)
        except Exception:
            logger.warning("report chat trace export failed")
        if eval_log is not None and clock is not None and request_id is not None:
            try:
                eval_log.add_ask(summary, clock())
            except Exception:
                logger.warning("report chat trace persistence failed")

    @app.post("/documents/{document_id}/chat")
    async def chat_route(document_id: str, request: Request):
        started = now()
        if not early_budget.allow(client_address(request)):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        if not _safe_document_id(document_id):
            record_chat(400, "unknown_field", started)
            return JSONResponse(status_code=400, content={"error": "unknown_field"})
        try:
            body = await limited_json(request, 256 * 1024)
        except BodyTooLarge:
            return JSONResponse(status_code=413, content={"error": "too_large"})
        failure = _reject(body)
        if failure is not None:
            record_chat(400, failure, started)
            return JSONResponse(status_code=400, content={"error": failure})
        try:
            user = signed_in(request)
            if user is None:
                record_chat(401, "unauthorized", started)
                return unauthorized()
            found = _owned_upload(documents, document_id, user)
            if found is None:
                record_chat(404, "not_found", started)
                return JSONResponse(status_code=404, content={"error": "not_found"})
            current = stored_report(jobs, uploads, found.id)
            if current is None:
                record_chat(404, "not_found", started)
                return JSONResponse(status_code=404, content={"error": "not_found"})
            version, report = current
            if body["report_version"] != version:
                record_chat(409, "report_updated", started)
                return JSONResponse(
                    status_code=409,
                    content={"error": "report_updated", "report_version": version, "report": report},
                )
        except DependencyFailure:
            record_chat(503, "unavailable", started)
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if chat_document is None:
            record_chat(503, "unavailable", started)
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        budget_key = f"user:{user.subject}"
        if not model_budget.allow(budget_key, consume=False):
            record_chat(429, "rate_limited", started)
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        try:
            known = _known(found, report, user.subject, documents, jobs, uploads, read_sheet)
        except DependencyFailure:
            record_chat(503, "unavailable", started)
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        model_budget.allow(budget_key)
        ask = ChatAsk(
            request_id=str(uuid.uuid4()),
            owner_id=user.subject,
            document_id=found.id,
            document_name=found.name,
            question=body["question"].strip(),
            history=_history(body),
            report=report,
            known=known,
        )
        try:
            result = chat_document(ask)
        except ChatRejected as error:
            record_chat(400, error.code, started, error.trace, request_id=ask.request_id)
            return JSONResponse(status_code=400, content={"error": error.code})
        except DependencyFailure as error:
            record_chat(503, "unavailable", started, error.trace, request_id=ask.request_id)
            return JSONResponse(
                status_code=503,
                content={"error": "unavailable", "request_id": ask.request_id},
            )
        public = public_trace(result.answer.trace)
        record_chat(200, result.answer.reason or "answered", started, result.answer.trace,
                    result.source, ask.request_id, len(result.answer.chunk_ids))
        payload = result.answer.to_dict()
        payload["trace"] = public
        if result.source:
            payload["source"] = result.source
        return payload


def _reject(body) -> str | None:
    if not isinstance(body, dict) or any(key not in _FIELDS for key in body):
        return "unknown_field"
    if "question" in body and not isinstance(body["question"], str):
        return "unknown_field"
    if "question" not in body or not body["question"].strip():
        return "empty_question"
    if len(body["question"].strip()) > 1000:
        return "question_too_long"
    version = body.get("report_version")
    if type(version) is not int or version < 1:
        return "invalid_report_version"
    if "history" not in body:
        return None
    history = body["history"]
    if not isinstance(history, list) or len(history) > _HISTORY_LIMIT:
        return "unknown_field"
    for item in history:
        if not isinstance(item, dict) or set(item) != _HISTORY:
            return "unknown_field"
        if not isinstance(item["question"], str) or not isinstance(item["answer"], str):
            return "unknown_field"
        if len(item["question"]) > _HISTORY_QUESTION or len(item["answer"]) > _HISTORY_ANSWER:
            return "unknown_field"
    return None


def _history(body: dict) -> list[dict]:
    rows = body.get("history") or []
    return [{"question": item["question"], "answer": item["answer"]} for item in rows]


def _safe_document_id(value: str) -> bool:
    return bool(value) and "," not in value and "'" not in value


def _owned_upload(documents: DocumentStore | None, document_id: str, user: User) -> Document | None:
    if documents is None:
        return None
    found = documents.get(document_id, user.subject)
    if found is None or found.predefined or found.owner != user.subject or found.status == "deleted":
        return None
    return found


def _known(document, report, owner, documents, jobs, uploads, read_sheet) -> dict:
    others = []
    if documents is not None:
        for row in documents.owned(owner):
            if row.id == document.id or row.status == "deleted":
                continue
            other_report = stored_report(jobs, uploads, row.id)
            fields = other_report[1]["fields"] if other_report else {}
            others.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "product_name": _stated(fields.get("product_name")),
                }
            )
    shelf = []
    sheet = read_sheet()
    for fund in sheet.get("funds") or []:
        product = fund.get("product") or {}
        shelf.append({"isin": fund.get("isin") or "", "product": product.get("quote") or ""})
    return known_context(
        document_id=document.id,
        document_name=document.name,
        report=report,
        others=others,
        shelf=shelf,
    )


def _stated(cell) -> str:
    if isinstance(cell, dict) and cell.get("state") == "stated":
        return cell.get("quote") or ""
    return ""
