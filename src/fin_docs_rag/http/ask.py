import json
import logging
import uuid
from collections.abc import Callable
from datetime import datetime

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import Answer, RequestEnvelope
from fin_docs_rag.domain.records import User
from fin_docs_rag.http.limits import BodyTooLarge, RequestBudget, client_address, limited_json
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.ports import DependencyFailure, DocumentStore, EvalLog
from fin_docs_rag.trace import operational_trace

_FIELDS = {"request_id", "caller", "instrument_ids", "question", "scope", "document_id"}
_SCOPES = {"document", "owned", "owned_and_public"}
_PRIVATE_TRACE = {"route", "kept", "draft"}
_DEPENDENCY_KINDS = frozenset({"search", "timeout", "schema", "unavailable"})
logger = logging.getLogger(__name__)


def register_ask(
    app: FastAPI,
    *,
    ask: Callable[[RequestEnvelope], Answer],
    early_budget: RequestBudget,
    model_budget: RequestBudget,
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    clock: Callable[[], datetime],
    record: Callable[[dict], None],
    eval_log: EvalLog | None,
) -> None:
    @app.post("/ask")
    async def ask_route(request: Request, background: BackgroundTasks):
        address = client_address(request)
        if not early_budget.allow(address):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        try:
            body = await limited_json(request, 32 * 1024)
        except BodyTooLarge:
            return JSONResponse(status_code=413, content={"error": "too_large"})
        failure = _reject(body)
        if failure is not None:
            status, code = failure
            return JSONResponse(status_code=status, content={"error": code})
        owner = None
        if "scope" in body:
            try:
                user = signed_in(request)
            except DependencyFailure:
                return JSONResponse(status_code=503, content={"error": "unavailable"})
            if user is None:
                return unauthorized()
            if body["scope"] == "document":
                try:
                    allowed = _caller_owns(documents, body["document_id"], user.subject)
                except DependencyFailure:
                    return JSONResponse(status_code=503, content={"error": "unavailable"})
                if not allowed:
                    return JSONResponse(status_code=404, content={"error": "not_found"})
            owner = user.subject
        key = f"user:{owner}" if owner else f"address:{address}"
        if not model_budget.allow(key):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        envelope = _envelope(body, owner)
        try:
            answer = ask(envelope)
        except DependencyFailure as error:
            if error.trace is not None:
                record(operational_trace(error.trace) if owner else public_trace(error.trace))
            background.add_task(_keep_ask, eval_log, error.trace, clock, envelope)
            _dependency_line(envelope.request_id, error)
            return JSONResponse(
                status_code=503,
                content={"error": "unavailable", "request_id": envelope.request_id},
            )
        public = public_trace(answer.trace)
        record(operational_trace(answer.trace) if owner else public)
        background.add_task(_keep_ask, eval_log, answer.trace, clock, envelope)
        body = answer.to_dict()
        body["trace"] = public
        return body


def record_failure(write_trace: Callable[[dict], None], error: DependencyFailure) -> None:
    if error.trace is not None:
        write_trace(public_trace(error.trace))


def public_trace(trace: dict) -> dict:
    return {key: value for key, value in trace.items() if key not in _PRIVATE_TRACE}


def _reject(body) -> tuple[int, str] | None:
    if not isinstance(body, dict) or any(key not in _FIELDS for key in body):
        return 400, "unknown_field"
    if "question" in body and not isinstance(body["question"], str):
        return 400, "unknown_field"
    if "request_id" in body and not isinstance(body["request_id"], str):
        return 400, "unknown_field"
    if "caller" in body and not isinstance(body["caller"], str):
        return 400, "unknown_field"
    if "instrument_ids" in body and not _string_list(body["instrument_ids"]):
        return 400, "unknown_field"
    if "question" not in body or not body["question"].strip():
        return 400, "empty_question"
    if len(body["question"].strip()) > 1000:
        return 400, "question_too_long"
    if "request_id" in body and not _uuid(body["request_id"]):
        return 400, "invalid_request_id"
    if "instrument_ids" in body and not _isins(body["instrument_ids"]):
        return 400, "invalid_instrument_id"
    if "caller" in body and body["caller"] != "demo":
        return 401, "unauthorized"
    if "scope" in body and not isinstance(body["scope"], str):
        return 400, "unknown_field"
    if "document_id" in body and not isinstance(body["document_id"], str):
        return 400, "unknown_field"
    if _bad_scope(body):
        return 400, "invalid_scope"
    return None


def _string_list(value) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


def _isins(values: list[str]) -> bool:
    return len(values) <= 20 and len(values) == len(set(values)) and all(is_isin(item) for item in values)


def _bad_scope(body: dict) -> bool:
    scope = body.get("scope")
    document_id = body.get("document_id")
    if scope is None and document_id is None:
        return False
    if scope not in _SCOPES:
        return True
    if scope == "document":
        return not isinstance(document_id, str) or not _safe_document_id(document_id)
    return document_id is not None


def _safe_document_id(value: str) -> bool:
    return bool(value) and "," not in value and "'" not in value


def _caller_owns(documents: DocumentStore | None, document_id: str, caller_id: str) -> bool:
    if documents is None:
        return False
    found = documents.get(document_id, caller_id)
    return found is not None and not found.predefined and found.owner == caller_id and found.status != "deleted"


def _envelope(body: dict, owner_id: str | None = None) -> RequestEnvelope:
    question = body["question"].strip()
    request_id = str(uuid.UUID(body["request_id"])) if "request_id" in body else str(uuid.uuid4())
    caller = body.get("caller", "demo")
    instrument_ids = tuple(body.get("instrument_ids", ()))
    scope = body.get("scope")
    document_id = body.get("document_id") if scope == "document" else None
    return RequestEnvelope(request_id, caller, instrument_ids, question, scope, owner_id, document_id)


def _keep_ask(eval_log: EvalLog | None, trace: dict | None, clock: Callable[[], datetime], envelope) -> None:
    if eval_log is None or trace is None:
        return
    if envelope.owner_id:
        stored = operational_trace(trace)
        stored["retrieved_count"] = len(trace.get("chunk_ids") or [])
        stored["kept_count"] = len(trace.get("kept") or [])
    else:
        stored = {key: value for key, value in trace.items() if key != "question"}
    stored["surface"] = "ask"
    stored["actor"] = envelope.owner_id or "public"
    try:
        eval_log.add_ask(stored, clock())
    except Exception:
        logger.warning("Ask trace persistence failed")


def _dependency_line(request_id: str, error: DependencyFailure) -> None:
    kind = str(error)
    if kind not in _DEPENDENCY_KINDS:
        kind = "unavailable"
    logger.info(
        "%s",
        json.dumps(
            {"request_id": request_id, "kind": kind, "status": "unavailable", "signal": "ask_unavailable"},
            ensure_ascii=False,
        ),
    )
