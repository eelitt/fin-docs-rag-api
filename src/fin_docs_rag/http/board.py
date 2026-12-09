import json
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.board import document_view
from fin_docs_rag.domain.records import Document, User, mark_deleted
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.ports import BlobStore, DocumentStore, JobQueue, JobStore
from fin_docs_rag.worker import enqueue_analysis


def register_board(
    app: FastAPI,
    *,
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    jobs: JobStore | None,
    uploads: BlobStore | None,
    queue: JobQueue | None,
    clock: Callable[[], datetime],
    record: Callable[[dict], None],
    remove_chunks: Callable[[str], None] | None,
    remove_report: Callable[[str], None] | None,
) -> None:
    @app.get("/board")
    def board(request: Request):
        user = signed_in(request)
        if user is None:
            return unauthorized()
        rows = [] if documents is None else documents.owned(user.subject)
        visible = [row for row in rows if row.status != "deleted"]
        return {"documents": [_view(row) for row in visible]}

    @app.get("/documents/{document_id}")
    def read_document(document_id: str, request: Request):
        user = signed_in(request)
        found = _visible_document(documents, document_id, user)
        if found is not None:
            return _view(found)
        if user is None:
            return unauthorized()
        return JSONResponse(status_code=404, content={"error": "not_found"})

    @app.post("/documents/{document_id}/retry")
    def retry_document(document_id: str, request: Request):
        user = signed_in(request)
        if user is None:
            return unauthorized()
        found = _owned_upload(documents, document_id, user)
        if found is None:
            return _missing_or_forbidden(documents, document_id)
        if jobs is None or queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        failed = [job for job in jobs.for_document(found.id) if job.status == "failed"]
        if found.status != "failed" or not failed:
            return JSONResponse(status_code=409, content={"error": "not_failed"})
        job = max(failed, key=lambda item: item.updated)
        now = clock()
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
            return unauthorized()
        found = _owned_upload(documents, document_id, user)
        if found is None:
            return _missing_or_forbidden(documents, document_id)
        if found.status != "completed":
            return JSONResponse(status_code=409, content={"error": "not_complete"})
        if jobs is None or queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        now = clock()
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
            return unauthorized()
        found = _visible_document(documents, document_id, user)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        marked = mark_deleted(found, clock())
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
