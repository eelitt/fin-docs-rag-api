import json
import logging
import time
import uuid
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from fin_docs_rag.domain.board import document_view
from fin_docs_rag.domain.calculate import ongoing_comparison
from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import Answer, RequestEnvelope
from fin_docs_rag.domain.records import Document, Job, User, mark_deleted, resolve_user, role_of
from fin_docs_rag.domain.verify import walk_leaves
from fin_docs_rag.ports import (
    BlobStore,
    DependencyFailure,
    DocumentStore,
    EvalLog,
    JobQueue,
    JobStore,
    UserStore,
)
from fin_docs_rag.worker import enqueue_analysis, enqueue_upload

_FIELDS = {"request_id", "caller", "instrument_ids", "question", "scope", "document_id"}
_SCOPES = {"document", "owned", "owned_and_public"}
_PRIVATE_TRACE = {"route", "kept", "draft"}
_LIMIT = 20
_WINDOW_S = 600
_DEPENDENCY_KINDS = frozenset({"search", "timeout", "schema", "unavailable"})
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
    jobs: JobStore | None = None,
    queue: JobQueue | None = None,
    eval_log: EvalLog | None = None,
    entra_client_id: str = "",
    entra_authority: str = "",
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

    @app.get("/sign-in/config")
    def sign_in_config():
        if not entra_client_id or not entra_authority:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return {"client_id": entra_client_id, "authority": entra_authority}

    @app.get("/me")
    def me(request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        return {"email": user.email, "role": role_of(user.email)}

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
        owner = None
        if "scope" in body:
            user = signed_in(request)
            if user is None:
                return _unauthorized()
            if body["scope"] == "document" and not _caller_owns(documents, body["document_id"], user.subject):
                return JSONResponse(status_code=404, content={"error": "not_found"})
            owner = user.subject
        if not _allow(accepted, now):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        envelope = _envelope(body, owner)
        try:
            answer = ask(envelope)
        except DependencyFailure as error:
            _record(record, error)
            _keep_ask(eval_log, error.trace, clock or _clock)
            _dependency_line(envelope.request_id, error)
            return JSONResponse(
                status_code=503,
                content={"error": "unavailable", "request_id": envelope.request_id},
            )
        public = _public_trace(answer.trace)
        record(public)
        _keep_ask(eval_log, answer.trace, clock or _clock)
        body = answer.to_dict()
        body["trace"] = public
        return body

    def signed_in(request: Request) -> User | None:
        return _signed_in(request, sign_in, users, clock or _clock)

    def _admin(request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        if role_of(user.email) != "admin":
            return JSONResponse(status_code=403, content={"error": "forbidden"})
        return None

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
        if jobs is not None and queue is not None:
            document = enqueue_upload(
                document,
                jobs,
                queue,
                documents,
                created,
                record,
                str(uuid.uuid4()),
                str(uuid.uuid4()),
            )
        return {"id": document.id, "status": document.status, "name": document.name}

    @app.get("/board")
    def board(request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        rows = [] if documents is None else documents.owned(user.subject)
        visible = [row for row in rows if row.status != "deleted"]
        return {"documents": [_view(row) for row in visible]}

    @app.get("/eval/overview")
    def eval_overview(request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        return _overview(documents, jobs, eval_log)

    @app.get("/eval/jobs/{job_id}")
    def eval_job(job_id: str, request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        if jobs is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        job = jobs.get(job_id)
        if job is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return _job_detail(job, documents, jobs)

    @app.get("/eval/runs/{run_id}")
    def eval_run(run_id: int, request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        found = None if eval_log is None else eval_log.run(run_id)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return _run_view(found)

    @app.get("/documents/{document_id}")
    def read_document(document_id: str, request: Request):
        user = signed_in(request)
        found = _visible_document(documents, document_id, user)
        if found is not None:
            return _view(found)
        if user is None:
            return _unauthorized()
        return JSONResponse(status_code=404, content={"error": "not_found"})

    @app.post("/documents/{document_id}/retry")
    def retry_document(document_id: str, request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        found = _owned_upload(documents, document_id, user)
        if found is None:
            return _missing_or_forbidden(documents, document_id)
        if jobs is None or queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        failed = [job for job in jobs.for_document(found.id) if job.status == "failed"]
        if found.status != "failed" or not failed:
            return JSONResponse(status_code=409, content={"error": "not_failed"})
        job = max(failed, key=lambda item: item.updated)
        now = (clock or _clock)()
        try:
            queue.send(job.id)
        except Exception:
            return _view(found)
        if jobs.queue_if_unclaimed(job.id, now) is None:
            current = documents.load(found.id)
            return _view(current or found)
        updated = replace(found, status="queued", updated=now)
        documents.add(updated)
        return _view(updated)

    @app.post("/documents/{document_id}/analysis")
    def analyse_again(document_id: str, request: Request):
        user = signed_in(request)
        if user is None:
            return _unauthorized()
        found = _owned_upload(documents, document_id, user)
        if found is None:
            return _missing_or_forbidden(documents, document_id)
        if found.status != "completed":
            return JSONResponse(status_code=409, content={"error": "not_complete"})
        if jobs is None or queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        now = (clock or _clock)()
        updated = enqueue_analysis(
            found,
            jobs,
            queue,
            documents,
            now,
            record,
            str(uuid.uuid4()),
            str(uuid.uuid4()),
        )
        return _view(updated)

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

    def _view(document: Document) -> dict:
        job_rows = [] if jobs is None else jobs.for_document(document.id)
        stage_rows = [] if jobs is None else jobs.stages(document.id)
        return document_view(document, job_rows, stage_rows, _fields(document.id), _stored_report(document.id))

    def _fields(document_id: str) -> dict | None:
        if jobs is None:
            return None
        rows = jobs.analyses(document_id)
        if not rows:
            return None
        return max(rows, key=lambda row: row.version).structured_result

    def _stored_report(document_id: str) -> dict | None:
        if jobs is None or uploads is None:
            return None
        rows = jobs.reports(document_id)
        if not rows:
            return None
        latest = max(rows, key=lambda row: row.version)
        try:
            data = json.loads(uploads.get(latest.blob_location))
        except (KeyError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        return data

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


def _allow(accepted: list[float], now: Callable[[], float]) -> bool:
    current = now()
    accepted[:] = [stamp for stamp in accepted if current - stamp < _WINDOW_S]
    if len(accepted) >= _LIMIT:
        return False
    accepted.append(current)
    return True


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
    return found is not None and not found.predefined and found.owner == caller_id


def _envelope(body: dict, owner_id: str | None = None) -> RequestEnvelope:
    question = body["question"].strip()
    request_id = str(uuid.UUID(body["request_id"])) if "request_id" in body else str(uuid.uuid4())
    caller = body.get("caller", "demo")
    instrument_ids = tuple(body.get("instrument_ids", ()))
    scope = body.get("scope")
    document_id = body.get("document_id") if scope == "document" else None
    return RequestEnvelope(request_id, caller, instrument_ids, question, scope, owner_id, document_id)


def _public_trace(trace: dict) -> dict:
    return {key: value for key, value in trace.items() if key not in _PRIVATE_TRACE}


def _keep_ask(eval_log: EvalLog | None, trace: dict | None, clock: Callable[[], datetime]) -> None:
    if eval_log is None or trace is None:
        return
    eval_log.add_ask({key: value for key, value in trace.items() if key != "question"}, clock())


def _overview(documents: DocumentStore | None, jobs: JobStore | None, eval_log: EvalLog | None) -> dict:
    failures = [] if jobs is None else [_named(job, documents) for job in jobs.failed(20)]
    recent = [] if jobs is None else [_named(job, documents) for job in jobs.recent(40)]
    asks = [] if eval_log is None else [_ask_view(row) for row in eval_log.asks(40)]
    runs = [] if eval_log is None else [_run_summary(row) for row in eval_log.runs(40)]
    return {
        "documents": {} if documents is None else documents.status_counts(),
        "jobs": {} if jobs is None else jobs.status_counts(),
        "tokens": {} if jobs is None else jobs.token_totals(),
        "fields": {"stated": 0, "not_stated": 0, "not_extracted": 0} if jobs is None else jobs.field_states(),
        "failures": failures,
        "recent_jobs": recent,
        "asks": asks,
        "runs": runs,
    }


def _named(job: Job, documents: DocumentStore | None) -> dict:
    body = _job_view(job)
    found = None if documents is None else documents.load(job.document_id)
    body["name"] = job.document_id if found is None else found.name
    return body


def _job_view(job: Job) -> dict:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "type": job.type,
        "status": job.status,
        "retry_count": job.retry_count,
        "created": job.created.isoformat(),
        "updated": job.updated.isoformat(),
        "error_code": job.error_code,
        "error_message": job.error_message,
        "trace_id": job.trace_id,
    }


def _job_detail(job: Job, documents: DocumentStore | None, jobs: JobStore) -> dict:
    analyses = jobs.analyses(job.document_id)
    latest = max(analyses, key=lambda row: row.version) if analyses else None
    fields = []
    if latest is not None:
        fields = [
            {
                "path": path,
                "state": cell.get("state"),
                "quote": cell.get("quote"),
                "number": cell.get("number"),
            }
            for path, cell in walk_leaves(latest.structured_result)
        ]
    found = None if documents is None else documents.load(job.document_id)
    return {
        "job": _job_view(job),
        "name": job.document_id if found is None else found.name,
        "stages": [_stage_view(stage) for stage in jobs.stages(job.document_id)],
        "roles": [_role_view(call) for call in jobs.roles(job.id)],
        "scorer": jobs.scorer(job.id),
        "fields": fields,
    }


def _stage_view(stage) -> dict:
    return {
        "name": stage.name,
        "status": stage.status,
        "measured_progress": stage.measured_progress,
        "created": stage.created.isoformat(),
        "updated": stage.updated.isoformat(),
    }


def _role_view(call) -> dict:
    return {
        "role": call.role,
        "prompt_version": call.prompt_version,
        "tokens": call.tokens,
        "evidence_ids": list(call.evidence_ids),
        "status": call.status,
        "latency_ms": call.latency_ms,
        "pass_number": call.pass_number,
    }


def _ask_view(row: dict) -> dict:
    trace = row["trace"]
    children = []
    for child in trace.get("children") or []:
        children.append(
            {
                "name": child.get("name") or child.get("role"),
                "prompt_id": child.get("prompt_id") or child.get("prompt_version") or "",
                "latency_ms": child.get("latency_ms"),
                "input_tokens": child.get("input_tokens"),
                "output_tokens": child.get("output_tokens"),
                "tokens": child.get("tokens"),
            }
        )
    return {
        "id": row["id"],
        "time": _stamp(row["time"]),
        "reason": trace.get("reason"),
        "latency_ms": trace.get("latency_ms"),
        "total_tokens": trace.get("total_tokens"),
        "cost_usd": trace.get("cost_usd"),
        "route": trace.get("route"),
        "kept": trace.get("kept") or [],
        "chunk_ids": trace.get("chunk_ids") or [],
        "draft": trace.get("draft"),
        "children": children,
    }


def _run_summary(row: dict) -> dict:
    report = row["report"]
    return {
        "id": row["id"],
        "suite": row["suite"],
        "time": _stamp(row["time"]),
        "ok": row["ok"],
        "git_sha": report.get("git_sha", ""),
        "deployment": report.get("deployment", ""),
        "model_version": report.get("model_version", ""),
    }


def _run_view(row: dict) -> dict:
    body = _run_summary(row)
    body["report"] = row["report"]
    return body


def _stamp(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


def _record(write_trace: Callable[[dict], None], error: DependencyFailure) -> None:
    if error.trace is not None:
        write_trace(_public_trace(error.trace))


def _dependency_line(request_id: str, error: DependencyFailure) -> None:
    kind = str(error)
    if kind not in _DEPENDENCY_KINDS:
        kind = "unavailable"
    logger.info(
        "%s",
        json.dumps(
            {"request_id": request_id, "kind": kind, "status": "unavailable"},
            ensure_ascii=False,
        ),
    )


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
    elif email and email.casefold() != user.email.casefold():
        user = replace(user, email=email)
    return user


def _visible_document(
    documents: DocumentStore | None,
    document_id: str,
    user: User | None,
) -> Document | None:
    if documents is None:
        return None
    return documents.get(document_id, None if user is None else user.subject)


def _owned_upload(
    documents: DocumentStore | None,
    document_id: str,
    user: User,
) -> Document | None:
    found = _visible_document(documents, document_id, user)
    if found is None or found.predefined or found.owner == "":
        return None
    return found


def _missing_or_forbidden(documents: DocumentStore | None, document_id: str) -> JSONResponse:
    if documents is not None and documents.load(document_id) is not None:
        return JSONResponse(status_code=403, content={"error": "forbidden"})
    return JSONResponse(status_code=404, content={"error": "not_found"})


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
