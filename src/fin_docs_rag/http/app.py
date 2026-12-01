import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from fin_docs_rag.domain.calculate import ongoing_comparison
from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import Answer, RequestEnvelope
from fin_docs_rag.domain.records import Document, User, mark_deleted, resolve_user
from fin_docs_rag.ports import BlobStore, DependencyFailure, DocumentStore, UserStore

_FIELDS = {"request_id", "caller", "instrument_ids", "question"}
_PRIVATE_TRACE = {"route", "kept", "draft"}
_LIMIT = 20
_WINDOW_S = 600
logger = logging.getLogger(__name__)
_AUTO = object()
_PAGE = """<!doctype html>
<meta charset="utf-8">
<title>fin-docs-rag</title>
<p>Research aid over public fund documents. Not investment advice, and not a product of any bank or fund company.</p>
<p>Upload a public or synthetic PDF.</p>
<p>The fact sheet page is not here yet.</p>
"""


def create_app(
    *,
    read_sheet: Callable[[], dict],
    ping: Callable[[], None],
    ask: Callable[[RequestEnvelope], Answer],
    now: Callable[[], float] = time.monotonic,
    write_trace: Callable[[dict], None] | None = None,
    static_dir: Path | None | object = _AUTO,
    sign_in: Callable[[Mapping[str, str]], tuple[str, str] | None] | None = None,
    users: UserStore | None = None,
    documents: DocumentStore | None = None,
    clock: Callable[[], datetime] | None = None,
    uploads: BlobStore | None = None,
    check_pdf: Callable[[bytes], str | None] | None = None,
    remove_chunks: Callable[[str], None] | None = None,
    remove_report: Callable[[str], None] | None = None,
) -> FastAPI:
    record = write_trace or _log_trace
    app = FastAPI()
    accepted: list[float] = []
    page = _built_page() if static_dir is _AUTO else static_dir

    if isinstance(page, Path) and (page / "index.html").is_file():
        index = page / "index.html"

        @app.get("/")
        def home() -> FileResponse:
            return FileResponse(index)

        assets = page / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")
    else:

        @app.get("/")
        def home() -> HTMLResponse:
            return HTMLResponse(_PAGE)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            read_sheet()
            ping()
        except DependencyFailure:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        return {"status": "ok"}

    @app.get("/sheet")
    def sheet():
        try:
            return read_sheet()
        except DependencyFailure as error:
            _record(record, error)
            return JSONResponse(status_code=503, content={"error": "unavailable"})

    @app.get("/compare")
    def compare(isin_a: str | None = None, isin_b: str | None = None):
        if not isin_a or not isin_b or isin_a == isin_b or not is_isin(isin_a) or not is_isin(isin_b):
            return JSONResponse(status_code=400, content={"error": "invalid_instrument_id"})
        try:
            document = read_sheet()
            return ongoing_comparison(document, isin_a, isin_b)
        except DependencyFailure as error:
            _record(record, error)
            return JSONResponse(status_code=503, content={"error": "unavailable"})

    @app.post("/ask")
    async def ask_route(request: Request):
        body = await _body(request)
        failure = _reject(body)
        if failure is not None:
            status, code = failure
            return JSONResponse(status_code=status, content={"error": code})
        if not _allow(accepted, now):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        envelope = _envelope(body)
        try:
            answer = ask(envelope)
        except DependencyFailure as error:
            _record(record, error)
            return JSONResponse(
                status_code=503,
                content={"error": "unavailable", "request_id": envelope.request_id},
            )
        public = _public_trace(answer.trace)
        record(public)
        body = answer.to_dict()
        body["trace"] = public
        return body

    def signed_in(request: Request) -> User | None:
        return _signed_in(request, sign_in, users, clock or _clock)

    @app.post("/upload")
    async def upload(request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        part = await _upload_part(request)
        if part is None:
            return JSONResponse(status_code=400, content={"error": "not_pdf"})
        data, name = part
        if check_pdf is None or uploads is None or documents is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        error = check_pdf(data)
        if error is not None:
            return JSONResponse(status_code=400, content={"error": error})
        document_id = str(uuid.uuid4())
        created = (clock or _clock)()
        document = Document(
            id=document_id,
            owner=user.subject,
            name=name,
            blob_location=f"{document_id}.pdf",
            type="pdf",
            size=len(data),
            predefined=False,
            status="uploaded",
            stage="uploaded",
            created=created,
            updated=created,
        )
        uploads.put(document.blob_location, data)
        documents.add(document)
        return {"id": document.id, "status": document.status, "name": document.name}

    @app.get("/board")
    def board(request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        rows = [] if documents is None else documents.owned(user.subject)
        return {"documents": [_document_body(row) for row in rows]}

    @app.get("/documents/{document_id}")
    def read_document(document_id: str, request: Request):
        user = signed_in(request)
        found = _visible_document(documents, document_id, user)
        if found is not None:
            return _document_body(found)
        if user is None:
            return _unauthorized()
        return JSONResponse(status_code=404, content={"error": "not_found"})

    @app.delete("/documents/{document_id}")
    def delete_document(document_id: str, request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        found = _visible_document(documents, document_id, user)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        marked = mark_deleted(found, (clock or _clock)())
        if marked is None or documents is None:
            return JSONResponse(status_code=403, content={"error": "forbidden"})
        documents.add(marked)
        if uploads is not None:
            uploads.delete(found.blob_location)
        (remove_chunks or _skip)(found.id)
        (remove_report or _skip)(found.id)
        return {"id": found.id, "status": "deleted"}

    return app


async def _body(request: Request):
    try:
        return await request.json()
    except Exception:
        return None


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


def _allow(accepted: list[float], now: Callable[[], float]) -> bool:
    current = now()
    accepted[:] = [stamp for stamp in accepted if current - stamp < _WINDOW_S]
    if len(accepted) >= _LIMIT:
        return False
    accepted.append(current)
    return True


def _envelope(body: dict) -> RequestEnvelope:
    question = body["question"].strip()
    request_id = str(uuid.UUID(body["request_id"])) if "request_id" in body else str(uuid.uuid4())
    caller = body.get("caller", "demo")
    instrument_ids = tuple(body.get("instrument_ids", ()))
    return RequestEnvelope(request_id, caller, instrument_ids, question)


def _public_trace(trace: dict) -> dict:
    return {key: value for key, value in trace.items() if key not in _PRIVATE_TRACE}


def _record(write_trace: Callable[[dict], None], error: DependencyFailure) -> None:
    if error.trace is not None:
        write_trace(_public_trace(error.trace))


def _built_page() -> Path | None:
    page = Path(__file__).resolve().parents[3] / "frontend" / "dist"
    if (page / "index.html").is_file():
        return page
    return None


def _log_trace(trace: dict) -> None:
    logger.info("%s", json.dumps(trace, ensure_ascii=False))


def _clock() -> datetime:
    return datetime.now(timezone.utc)


def _unauthorized() -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": "unauthorized"})


def _signed_in(
    request: Request,
    sign_in: Callable[[Mapping[str, str]], tuple[str, str] | None] | None,
    users: UserStore | None,
    clock: Callable[[], datetime],
) -> User | None:
    if sign_in is None or users is None:
        return None
    pair = sign_in(request.headers)
    if pair is None:
        return None
    subject, email = pair
    if subject is None or subject == "":
        return None
    existing = users.get(subject)
    user = resolve_user(existing, subject, email, clock())
    if user is None:
        return None
    if existing is None:
        users.add(user)
    return user


def _visible_document(
    documents: DocumentStore | None,
    document_id: str,
    user: User | None,
) -> Document | None:
    if documents is None:
        return None
    return documents.get(document_id, None if user is None else user.subject)


def _document_body(document: Document) -> dict:
    return {
        "id": document.id,
        "owner": document.owner,
        "name": document.name,
        "predefined": document.predefined,
        "status": document.status,
    }


def _skip(_document_id: str) -> None:
    return None


async def _upload_part(request: Request) -> tuple[bytes, str] | None:
    try:
        form = await request.form()
    except Exception:
        return None
    file = form.get("file")
    read = getattr(file, "read", None)
    if read is None:
        return None
    data = await read()
    if not isinstance(data, bytes):
        return None
    return data, _file_name(getattr(file, "filename", None))


def _file_name(filename: str | None) -> str:
    name = Path(filename or "").name
    if name in {"", ".", ".."}:
        return "document.pdf"
    return name
