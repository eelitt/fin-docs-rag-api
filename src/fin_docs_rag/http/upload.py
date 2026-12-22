import uuid
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.formparsers import MultiPartParser

from fin_docs_rag.domain.records import Document, User
from fin_docs_rag.http.limits import BodyTooLarge, RequestBudget, client_address, limited_stream
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.ingest.upload_pdf import MAX_PDF_BYTES
from fin_docs_rag.ports import BlobStore, DocumentStore, JobQueue, JobStore
from fin_docs_rag.worker import enqueue_upload

_UPLOAD_LIMIT = 20
_FORM_OVERHEAD = 64 * 1024


def register_upload(
    app: FastAPI,
    *,
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    uploads: BlobStore | None,
    check_pdf: Callable[[bytes], str | None] | None,
    early_budget: RequestBudget,
    jobs: JobStore | None,
    queue: JobQueue | None,
    clock: Callable[[], datetime],
    record: Callable[[dict], None],
) -> None:
    @app.post("/upload")
    async def upload(request: Request):
        if not early_budget.allow(client_address(request)):
            return JSONResponse(status_code=429, content={"error": "rate_limited"})
        user = signed_in(request)
        if user is None:
            return unauthorized()
        if check_pdf is None or uploads is None or documents is None:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        if _kept_uploads(documents, user.subject) >= _UPLOAD_LIMIT:
            return JSONResponse(status_code=400, content={"error": "too_many"})
        part = await _upload_part(request)
        if part == "too_large":
            return JSONResponse(status_code=400, content={"error": "too_large"})
        if part is None:
            return JSONResponse(status_code=400, content={"error": "not_pdf"})
        data, name = part
        error = check_pdf(data)
        if error is not None:
            return JSONResponse(status_code=400, content={"error": error})
        document_id = str(uuid.uuid4())
        created = clock()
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


def _kept_uploads(documents: DocumentStore, subject: str) -> int:
    return sum(1 for document in documents.owned(subject) if document.status != "deleted")


async def _upload_part(request: Request) -> tuple[bytes, str] | None | str:
    length = request.headers.get("content-length")
    if length is not None:
        try:
            declared = int(length)
        except ValueError:
            return None
        if declared > MAX_PDF_BYTES + _FORM_OVERHEAD:
            return "too_large"
    try:
        form = await MultiPartParser(
            request.headers, limited_stream(request, MAX_PDF_BYTES + _FORM_OVERHEAD),
            max_files=1, max_fields=1, max_part_size=MAX_PDF_BYTES,
        ).parse()
    except BodyTooLarge:
        return "too_large"
    except Exception as error:
        detail = getattr(error, "message", "")
        if isinstance(detail, str) and "maximum size" in detail.casefold():
            return "too_large"
        return None
    try:
        file = form.get("file")
        read = getattr(file, "read", None)
        if read is None:
            return None
        data = await read(MAX_PDF_BYTES + 1)
        if not isinstance(data, bytes):
            return None
        return data, _file_name(getattr(file, "filename", None))
    finally:
        await form.close()


def _file_name(filename: str | None) -> str:
    name = Path(filename or "").name
    if name in {"", ".", ".."}:
        return "document.pdf"
    return name
