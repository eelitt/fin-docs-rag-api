from datetime import datetime, timezone

from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Document, User, document_for_caller
from fin_docs_rag.http.app import create_app

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)


class MemoryUserStore:
    def __init__(self) -> None:
        self.users: dict[str, User] = {}

    def add(self, user: User) -> None:
        self.users[user.subject] = user

    def get(self, subject: str) -> User | None:
        return self.users.get(subject)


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


class MemoryBlob:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


def _document(document_id: str, owner: str, predefined: bool) -> Document:
    return Document(
        id=document_id,
        owner=owner,
        name="doc",
        blob_location="blob",
        type="pdf",
        size=1,
        predefined=predefined,
        status="uploaded",
        stage="uploaded",
        created=WHEN,
        updated=WHEN,
    )


def _sign_in(headers):
    subject = headers.get("x-subject")
    if not subject:
        return None
    return subject, headers.get("x-email") or ""


def _ask(envelope):
    return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})


def _app(users: MemoryUserStore, documents: MemoryDocumentStore):
    return create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=_ask,
        sign_in=_sign_in,
        users=users,
        documents=documents,
        clock=lambda: WHEN,
        uploads=MemoryBlob(),
        check_pdf=lambda _data: None,
        static_dir=None,
    )


def test_a_signed_in_subject_is_accepted_and_the_sheet_stays_public():
    users = MemoryUserStore()
    documents = MemoryDocumentStore()
    with TestClient(_app(users, documents)) as client:
        missing = client.post("/upload")
        sheet = client.get("/sheet")
        compare = client.get("/compare")
        ask = client.post("/ask", json={"question": "hi"})
        pdf = {"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}
        accepted = client.post(
            "/upload",
            headers={"x-subject": "user-a", "x-email": "a@example.com"},
            files=pdf,
        )
        again = client.post("/upload", headers={"x-subject": "user-a"}, files=pdf)
    assert missing.status_code == 401
    assert missing.json() == {"error": "unauthorized"}
    assert sheet.status_code == 200
    assert sheet.json() == {"funds": []}
    assert compare.status_code == 400
    assert ask.status_code == 200
    assert accepted.status_code == 200
    assert accepted.json()["status"] == "uploaded"
    assert "password" not in accepted.text
    assert users.get("user-a") == User("user-a", "a@example.com", WHEN)
    assert again.status_code == 200
    assert users.get("user-a") == User("user-a", "a@example.com", WHEN)


def test_board_delete_and_another_users_document_require_a_subject():
    users = MemoryUserStore()
    documents = MemoryDocumentStore()
    own = _document("own-doc", "user-a", False)
    other = _document("other-doc", "user-b", False)
    shelf = _document("shelf-doc", "", True)
    documents.add(own)
    documents.add(other)
    documents.add(shelf)
    headers = {"x-subject": "user-a", "x-email": "a@example.com"}
    with TestClient(_app(users, documents)) as client:
        assert client.get("/board").status_code == 401
        assert client.delete("/documents/own-doc").status_code == 401
        assert client.get("/documents/other-doc").status_code == 401
        assert client.get("/documents/shelf-doc").json()["id"] == "shelf-doc"
        board = client.get("/board", headers=headers)
        own_read = client.get("/documents/own-doc", headers=headers)
        other_read = client.get("/documents/other-doc", headers=headers)
        shelf_delete = client.delete("/documents/shelf-doc", headers=headers)
        missing_delete = client.delete("/documents/missing", headers=headers)
    assert board.status_code == 200
    assert [item["id"] for item in board.json()["documents"]] == ["own-doc"]
    assert own_read.status_code == 200
    assert own_read.json()["owner"] == "user-a"
    assert other_read.status_code == 404
    assert shelf_delete.status_code == 403
    assert missing_delete.status_code == 404
    assert documents.get("own-doc", "user-a") == own
    assert documents.get("shelf-doc", None) == shelf
