import logging
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.board import document_view, failure_view, stale_running, system_retrying
from fin_docs_rag.domain.jobs import fail_job
from fin_docs_rag.domain.records import Document, Stage, User, role_of
from fin_docs_rag.job_history import preserve_failure, record as job_event
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.http.stored_report import stored_report
from fin_docs_rag.ports import BlobStore, DependencyFailure, DocumentStore, JobQueue, JobStore
from fin_docs_rag.worker import _failure_line, enqueue_analysis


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
) -> None:
    @app.get("/board")
    def board(request: Request):
        user = signed_in(request)
        if user is None:
            return unauthorized()
        rows = [] if documents is None else documents.owned(user.subject)
        visible = [row for row in rows if row.status != "deleted"]
        return {"documents": [_view(row, role_of(user.subject) == "admin") for row in visible]}

    @app.get("/documents/{document_id}")
    def read_document(document_id: str, request: Request):
        user = signed_in(request)
        found = _visible_document(documents, document_id, user)
        if found is not None:
            return _view(found, user is not None and role_of(user.subject) == "admin")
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
            return JSONResponse(status_code=404, content={"error": "not_found"})
        if jobs is None or queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if _retry_in_progress(found, jobs):
            return JSONResponse(status_code=409, content={"error": "not_failed"})
        failed = [job for job in jobs.for_document(found.id) if job.status == "failed"]
        if found.status != "failed" or not failed:
            return JSONResponse(status_code=409, content={"error": "not_failed"})
        job = max(failed, key=lambda item: item.updated)
        now = clock()
        preserve_failure(jobs, job, found.stage)
        job_event(jobs, job.id, now, found.stage, "manual_retry")
        try:
            queue.send(job.id)
        except Exception:
            job_event(jobs, job.id, now, found.stage, "retry_send_failed", "enqueue")
            return _view(found, user is not None and role_of(user.subject) == "admin")
        if jobs.queue_if_unclaimed(job.id, now) is None:
            current = documents.load(found.id)
            return _view(current or found, role_of(user.subject) == "admin")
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
            return JSONResponse(status_code=404, content={"error": "not_found"})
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
        found = None if documents is None else documents.get(document_id, user.subject)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        if found.predefined or found.owner != user.subject:
            return JSONResponse(status_code=403, content={"error": "forbidden"})
        if queue is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        try:
            job_id = documents.delete_and_enqueue(found.id, user.subject, clock())
        except DependencyFailure:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if job_id is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        try:
            queue.send(job_id)
        except Exception:
            logging.getLogger(__name__).warning("Could not send document cleanup job")
        return {"id": found.id, "status": "deleted"}

    def _view(document: Document, admin: bool = False) -> dict:
        document = _fail_stale(document)
        job_rows = [] if jobs is None else jobs.for_document(document.id)
        stage_rows = [] if jobs is None else jobs.stages(document.id)
        current = stored_report(jobs, uploads, document.id)
        body = document_view(document, stage_rows, _fields(document.id), current)
        if document.status == "failed":
            failed = [job for job in job_rows if job.status == "failed"]
            job = max(failed, key=lambda job: job.updated, default=None)
            cause = ""
            if job:
                if admin:
                    body["failed_job_id"] = job.id
                body["error"] = job.error_code or "unexpected"
                if hasattr(jobs, "history"):
                    try:
                        events = jobs.history(job.id)
                        last = next((e for e in reversed(events) if e["kind"] == "failed"), None)
                        if last and last["time"] >= job.updated:
                            cause = last["cause"]
                    except Exception:
                        logging.getLogger(__name__).warning("Could not read failure history for %s", job.id)
            can_retry = bool(
                job and queue is not None and document.owner and not document.predefined
                and not any(row.status in {"running", "queued"} for row in job_rows)
            )
            body["failure"] = failure_view(document, job, cause, can_retry)
        return body

    def _fail_stale(document: Document) -> Document:
        if jobs is None or documents is None:
            return document
        rows = jobs.for_document(document.id)
        if not rows:
            return document
        latest = max(rows, key=lambda job: job.updated)
        stage_rows = jobs.stages(document.id)
        now = clock()
        if not stale_running(document, latest, stage_rows, now):
            return document
        failed = fail_job(latest, "unavailable", "The job stopped updating.", now)
        jobs.add(failed)
        matched = [stage.measured_progress for stage in stage_rows if stage.name == document.stage]
        progress = matched[-1] if matched else None
        jobs.save_stage(Stage(document.id, document.stage, "failed", progress, now, now))
        updated = replace(document, status="failed", updated=now)
        documents.add(updated)
        job_event(jobs, latest.id, now, document.stage, "failed", "stale")
        _failure_line(failed, "stale")
        return updated

    def _fields(document_id: str) -> dict | None:
        if jobs is None:
            return None
        rows = jobs.analyses(document_id)
        if not rows:
            return None
        return max(rows, key=lambda row: row.version).structured_result

def _retry_in_progress(document: Document, jobs: JobStore) -> bool:
    if any(job.status in {"running", "queued"} for job in jobs.for_document(document.id)):
        return True
    return system_retrying(document, jobs.stages(document.id))


def _visible_document(
    documents: DocumentStore | None,
    document_id: str,
    user: User | None,
) -> Document | None:
    if documents is None:
        return None
    found = documents.get(document_id, None if user is None else user.subject)
    return found if found is not None and found.status != "deleted" else None


def _owned_upload(
    documents: DocumentStore | None,
    document_id: str,
    user: User,
) -> Document | None:
    found = _visible_document(documents, document_id, user)
    if found is None or found.predefined or found.owner == "":
        return None
    return found
