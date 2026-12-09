import asyncio
from datetime import datetime, timezone

import pymupdf
from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Document, User, document_for_caller
from fin_docs_rag.http.app import create_app
from fin_docs_rag.http.upload import _FORM_OVERHEAD, _upload_part
from fin_docs_rag.ingest.upload_pdf import MAX_PDF_BYTES, upload_error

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

    def remove_chunks(document_id: str) -> None:
        events.append(("chunks", document_id, documents.documents[document_id].status))

    def remove_report(document_id: str) -> None:
        events.append(("report", document_id, documents.documents[document_id].status))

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
        remove_chunks=remove_chunks,
        remove_report=remove_report,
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
        "password_protected": _locked(),
        "corrupt": b"%PDF-1.4 garbage",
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


def test_a_pdf_is_stored_and_the_owner_delete_removes_it_after_the_mark():
    users = MemoryUserStore()
    events: list = []
    documents = RecordingDocuments(events)
    uploads = RecordingBlob(events, documents)
    app, asked = _app(users, documents, uploads, events)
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
    assert stored.blob_location not in uploads.files
    assert ("pdf", first.json()["id"], "deleted") in events
    assert ("chunks", first.json()["id"], "deleted") in events
    assert ("report", first.json()["id"], "deleted") in events
    assert events.index(("row", "deleted")) < events.index(("pdf", first.json()["id"], "deleted"))
    assert events.index(("pdf", first.json()["id"], "deleted")) < events.index(("chunks", first.json()["id"], "deleted"))
    assert events.index(("chunks", first.json()["id"], "deleted")) < events.index(("report", first.json()["id"], "deleted"))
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


def test_the_21st_kept_upload_is_refused_and_a_delete_frees_the_slot():
    users = MemoryUserStore()
    documents = MemoryDocumentStore()
    uploads = MemoryBlob()
    app, _asked = _app(users, documents, uploads, [])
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
        assert len(uploads.files) == 20
