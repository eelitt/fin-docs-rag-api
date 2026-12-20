import json
import uuid
from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.records import Document, User
from fin_docs_rag.domain.report_chat import known_context
from fin_docs_rag.http.ask import public_trace, record_failure
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.ports import BlobStore, DependencyFailure, DocumentStore, JobStore
from fin_docs_rag.report_chat import ChatAsk, ChatRejected, ChatResult

_FIELDS = {"question", "history"}
_HISTORY = {"question", "answer"}
_LIMIT = 20
_WINDOW_S = 600
_HISTORY_LIMIT = 6
_HISTORY_QUESTION = 1000
_HISTORY_ANSWER = 2000


def register_chat(
    app: FastAPI,
    *,
    chat_document: Callable[[ChatAsk], ChatResult] | None,
    now: Callable[[], float],
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    jobs: JobStore | None,
    uploads: BlobStore | None,
    read_sheet: Callable[[], dict],
    record: Callable[[dict], None],
) -> None:
    accepted: list[float] = []

    @app.post("/documents/{document_id}/chat")
    async def chat_route(document_id: str, request: Request):
        if not _safe_document_id(document_id):
            return JSONResponse(status_code=400, content={"error": "unknown_field"})
        body = await _body(request)
        failure = _reject(body)
        if failure is not None:
            return JSONResponse(status_code=400, content={"error": failure})
        user = signed_in(request)
        if user is None:
            return unauthorized()
        found = _owned_upload(documents, document_id, user)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        try:
            report = _stored_report(jobs, uploads, found.id)
            if report is None:
                return JSONResponse(status_code=404, content={"error": "not_found"})
            known = _known(found, report, user.subject, documents, jobs, uploads, read_sheet)
        except DependencyFailure as error:
            record_failure(record, error)
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if chat_document is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if not _allow(accepted, now):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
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
            return JSONResponse(status_code=400, content={"error": error.code})
        except DependencyFailure as error:
            record_failure(record, error)
            return JSONResponse(
                status_code=503,
                content={"error": "unavailable", "request_id": ask.request_id},
            )
        public = public_trace(result.answer.trace)
        record(public)
        payload = result.answer.to_dict()
        payload["trace"] = public
        if result.source:
            payload["source"] = result.source
        return payload


async def _body(request: Request):
    try:
        return await request.json()
    except Exception:
        return None


def _reject(body) -> str | None:
    if not isinstance(body, dict) or any(key not in _FIELDS for key in body):
        return "unknown_field"
    if "question" in body and not isinstance(body["question"], str):
        return "unknown_field"
    if "question" not in body or not body["question"].strip():
        return "empty_question"
    if len(body["question"].strip()) > 1000:
        return "question_too_long"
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


def _stored_report(jobs: JobStore | None, uploads: BlobStore | None, document_id: str) -> dict | None:
    if jobs is None or uploads is None:
        return None
    rows = jobs.reports(document_id)
    if not rows:
        return None
    latest = max(rows, key=lambda row: row.version)
    try:
        data = json.loads(uploads.get(latest.blob_location))
    except DependencyFailure:
        raise
    except (KeyError, json.JSONDecodeError, TypeError):
        return None
    except Exception as error:
        if error.__class__.__name__ == "ResourceNotFoundError":
            return None
        raise
    if not isinstance(data, dict):
        return None
    return data


def _known(document, report, owner, documents, jobs, uploads, read_sheet) -> dict:
    others = []
    if documents is not None:
        for row in documents.owned(owner):
            if row.id == document.id or row.status == "deleted":
                continue
            other_report = _stored_report(jobs, uploads, row.id) or {}
            fields = other_report.get("fields") or {}
            others.append(
                {
                    "id": row.id,
                    "name": row.name,
                    "isin": _stated(fields.get("isin")),
                    "product_name": _stated(fields.get("product_name")),
                }
            )
    shelf = []
    try:
        sheet = read_sheet()
    except Exception:
        sheet = {"funds": []}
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


def _allow(accepted: list[float], now: Callable[[], float]) -> bool:
    current = now()
    accepted[:] = [stamp for stamp in accepted if current - stamp < _WINDOW_S]
    if len(accepted) >= _LIMIT:
        return False
    accepted.append(current)
    return True
