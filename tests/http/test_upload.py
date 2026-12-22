import asyncio
import subprocess
from dataclasses import replace
from datetime import datetime, timezone

import pymupdf
import pytest
from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Document, User, document_for_caller
from fin_docs_rag.http.app import create_app
from fin_docs_rag.http.upload import _FORM_OVERHEAD, _upload_part
from fin_docs_rag.ingest.upload_pdf import MAX_PDF_BYTES, parse_upload, upload_error

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
_HEADERS = {"x-subject": "user-a", "x-email": "a@example.com"}


def _sign_in(headers):
    subject = headers.get("x-subject")
    if not subject:
        return None
    return subject, headers.get("x-email") or ""


class MemoryUserStore:
    def __init__(self) -> None:
        self.users: dict[str, User] = {}

    def add(self, user: User) -> None:
        self.users[user.subject] = user

    def get(self, subject: str) -> User | None:
        return self.users.get(subject)


class MemoryBlob:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class MemoryDocumentStore:
    def __init__(self) -> None:
        self.documents: dict[str, Document] = {}

    def add(self, document: Document) -> None:
        self.documents[document.id] = document

    def get(self, document_id: str, caller_id: str | None) -> Document | None:
        found = self.documents.get(document_id)
        if found is None:
            return None
        return document_for_caller(found, caller_id)

    def delete_and_enqueue(self, document_id, caller_id, now):
        document = self.get(document_id, caller_id)
        if document.status != "deleted":
            self.add(replace(document, status="deleted", updated=now))
        return f"delete:{document_id}"

    def owned(self, caller_id: str) -> list[Document]:
        return [
            document
            for document in self.documents.values()
            if document.owner == caller_id and not document.predefined
        ]

def _pdf() -> bytes:
    document = pymupdf.open()
    document.new_page()
    document[0].insert_text((72, 72), "public synthetic")
    data = document.tobytes()
    document.close()
    return data


def _locked() -> bytes:
    document = pymupdf.open()
    document.new_page()
    document[0].insert_text((72, 72), "closed")
    data = document.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
    document.close()
    return data


def _app(users, documents, uploads, events, jobs=None, queue=None):
    asked = {"n": 0}

    def ask(envelope):
        asked["n"] += 1
        return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})

    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=ask,
        sign_in=_sign_in,
        users=users,
        documents=documents,
        clock=lambda: WHEN,
        uploads=uploads,
        check_pdf=upload_error,
        jobs=jobs,
        queue=queue,
        static_dir=None,
    )
    return app, asked


class RecordingBlob(MemoryBlob):
    def __init__(self, events: list, documents: MemoryDocumentStore) -> None:
        super().__init__()
        self.events = events
        self.documents = documents

    def delete(self, name: str) -> None:
        document_id = name[: -len(".pdf")]
        self.events.append(("pdf", document_id, self.documents.documents[document_id].status))
        super().delete(name)


class RecordingDocuments(MemoryDocumentStore):
    def __init__(self, events: list) -> None:
        super().__init__()
        self.events = events

    def add(self, document: Document) -> None:
        self.events.append(("row", document.status))
        super().add(document)


class RecordingJobs:
    def __init__(self) -> None:
        self.added: list = []

    def add(self, job) -> None:
        self.added.append(job)


class RecordingQueue:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, job_id: str) -> None:
        self.sent.append(job_id)

    def renew(self, job_id: str) -> None:
        return None


def test_a_bad_upload_is_refused_before_a_document_row():
    users = MemoryUserStore()
    events: list = []
    documents = RecordingDocuments(events)
    uploads = RecordingBlob(events, documents)
    jobs = RecordingJobs()
    queue = RecordingQueue()
    app, asked = _app(users, documents, uploads, events, jobs, queue)
    files = {
        "too_large": b"%PDF" + b"0" * MAX_PDF_BYTES,
        "not_pdf": b"hello",
    }
    with TestClient(app) as client:
        for code, data in files.items():
            response = client.post("/upload", headers=_HEADERS, files={"file": ("bad.pdf", data, "application/pdf")})
            assert response.status_code == 400
            assert response.json() == {"error": code}
    assert documents.documents == {}
    assert uploads.files == {}
    assert jobs.added == []
    assert queue.sent == []
    assert events == []
    assert asked["n"] == 0
    assert users.get("user-a") == User("user-a", "a@example.com", WHEN)


def test_full_pdf_validation_runs_after_upload():
    app, _ = _app(MemoryUserStore(), MemoryDocumentStore(), MemoryBlob(), [])
    with TestClient(app) as client:
        for pdf in (_locked(), b"%PDF-1.4 garbage"):
            result = client.post("/upload", headers=_HEADERS, files={"file": ("sample.pdf", pdf)})
            assert result.status_code == 200
    with pytest.raises(ValueError, match="password protected"):
        parse_upload(_locked())
    with pytest.raises(ValueError, match="damaged"):
        parse_upload(b"%PDF-1.4 garbage")


def test_pdf_parser_timeout_fails_without_extracted_pages(monkeypatch):
    def timeout(*_args, **kwargs):
        raise subprocess.TimeoutExpired("parser", kwargs["timeout"])

    monkeypatch.setattr("fin_docs_rag.ingest.upload_pdf.subprocess.run", timeout)
    with pytest.raises(ValueError, match="too long"):
        parse_upload(_pdf())


def test_a_pdf_is_stored_and_the_owner_delete_sends_a_durable_job_after_the_mark():
    users = MemoryUserStore()
    events: list = []
    documents = RecordingDocuments(events)
    uploads = RecordingBlob(events, documents)
    class CleanupQueue(RecordingQueue):
        def send(self, job_id):
            document_id = job_id.removeprefix("delete:")
            assert documents.documents[document_id].status == "deleted"
            super().send(job_id)
            if len(self.sent) == 1:
                raise RuntimeError("queue unavailable")

    queue = CleanupQueue()
    app, asked = _app(users, documents, uploads, events, queue=queue)
    pdf = _pdf()
    shelf = Document(
        id="shelf-doc",
        owner="",
        name="shelf",
        blob_location="shelf.pdf",
        type="pdf",
        size=1,
        predefined=True,
        status="uploaded",
        stage="uploaded",
        created=WHEN,
        updated=WHEN,
    )
    documents.add(shelf)
    uploads.put("shelf.pdf", b"%PDF")
    with TestClient(app) as client:
        page = client.get("/")
        first = client.post(
            "/upload",
            headers=_HEADERS,
            files={"file": ("../notes/mine.pdf", pdf, "application/pdf")},
        )
        second = client.post("/upload", headers=_HEADERS, files={"file": ("mine.pdf", pdf, "application/pdf")})
        other = client.post(
            "/upload",
            headers={"x-subject": "user-b", "x-email": "b@example.com"},
            files={"file": ("theirs.pdf", pdf, "application/pdf")},
        )
        board = client.get("/board", headers=_HEADERS)
        stored = documents.get(first.json()["id"], "user-a")
        kept = None if stored is None else uploads.get(stored.blob_location)
        removed = client.delete(f"/documents/{first.json()['id']}", headers=_HEADERS)
        repeated = client.delete(f"/documents/{first.json()['id']}", headers=_HEADERS)
        hidden = client.delete(f"/documents/{other.json()['id']}", headers=_HEADERS)
        refused = client.delete("/documents/shelf-doc", headers=_HEADERS)
    assert "Upload a public or synthetic PDF." in page.text
    assert first.status_code == 200
    assert first.json()["status"] == "uploaded"
    assert first.json()["name"] == "mine.pdf"
    assert second.json()["id"] != first.json()["id"]
    assert stored is not None
    assert stored.status == "uploaded"
    assert stored.stage == "uploaded"
    assert stored.owner == "user-a"
    assert kept == pdf
    assert asked["n"] == 0
    assert {item["id"] for item in board.json()["documents"]} == {first.json()["id"], second.json()["id"]}
    assert removed.status_code == 200
    assert removed.json() == {"id": first.json()["id"], "status": "deleted"}
    assert documents.get(first.json()["id"], "user-a").status == "deleted"
    assert repeated.json() == removed.json()
    assert stored.blob_location in uploads.files
    assert queue.sent == [f"delete:{stored.id}"] * 2
    assert events.count(("row", "deleted")) == 1
    assert hidden.status_code == 404
    assert uploads.get(f"{other.json()['id']}.pdf") == pdf
    assert refused.status_code == 403
    assert documents.get("shelf-doc", None) == shelf
    assert uploads.get("shelf.pdf") == b"%PDF"


def test_a_declared_body_over_the_cap_is_not_parsed():
    class Request:
        headers = {"content-length": str(MAX_PDF_BYTES + _FORM_OVERHEAD + 1)}

        async def form(self, **_kwargs):
            raise AssertionError("parsed")

    assert asyncio.run(_upload_part(Request())) == "too_large"


def test_multipart_limit_counts_streamed_bytes_when_length_is_missing():
    class Request:
        from starlette.datastructures import Headers

        headers = Headers({"content-type": "multipart/form-data; boundary=part"})

        async def stream(self):
            yield b'--part\r\nContent-Disposition: form-data; name="file"; filename="x.pdf"\r\n\r\n'
            yield b"%PDF" + b"x" * (MAX_PDF_BYTES + _FORM_OVERHEAD)
            raise AssertionError("read past budget")

    assert asyncio.run(_upload_part(Request())) == "too_large"


def test_the_21st_kept_upload_is_refused_and_a_delete_frees_the_slot():
    users = MemoryUserStore()
    documents = MemoryDocumentStore()
    uploads = MemoryBlob()
    app, _asked = _app(users, documents, uploads, [], queue=RecordingQueue())
    pdf = _pdf()
    with TestClient(app) as client:
        ids = []
        for index in range(20):
            response = client.post(
                "/upload",
                headers=_HEADERS,
                files={"file": (f"{index}.pdf", pdf, "application/pdf")},
            )
            assert response.status_code == 200
            ids.append(response.json()["id"])
        refused = client.post(
            "/upload",
            headers=_HEADERS,
            files={"file": ("extra.pdf", pdf, "application/pdf")},
        )
        assert refused.status_code == 400
        assert refused.json() == {"error": "too_many"}
        assert len(uploads.files) == 20
        removed = client.delete(f"/documents/{ids[0]}", headers=_HEADERS)
        assert removed.status_code == 200
        again = client.post(
            "/upload",
            headers=_HEADERS,
            files={"file": ("again.pdf", pdf, "application/pdf")},
        )
        assert again.status_code == 200
        assert len(uploads.files) == 21
