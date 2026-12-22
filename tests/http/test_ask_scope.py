from dataclasses import replace
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Document, User, document_for_caller
from fin_docs_rag.http.app import create_app

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
_A = {"x-subject": "user-a", "x-email": "a@example.com"}


def _sign_in(headers):
    subject = headers.get("x-subject")
    if not subject:
        return None
    return subject, headers.get("x-email") or ""


class MemoryUsers:
    def __init__(self) -> None:
        self.users: dict[str, User] = {}

    def add(self, user: User) -> None:
        self.users[user.subject] = user

    def get(self, subject: str) -> User | None:
        return self.users.get(subject)


class MemoryDocuments:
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
        return []


def _document(document_id: str, owner: str, predefined: bool = False) -> Document:
    return Document(
        document_id,
        owner,
        "doc",
        "blob",
        "pdf",
        1,
        predefined,
        "uploaded",
        "uploaded",
        WHEN,
        WHEN,
    )


def _client(documents: MemoryDocuments):
    seen = []

    def ask(envelope):
        seen.append(envelope)
        return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})

    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=ask,
        sign_in=_sign_in,
        users=MemoryUsers(),
        documents=documents,
        clock=lambda: WHEN,
        static_dir=None,
    )
    return app, seen


def test_a_shelf_question_stays_open_and_a_scope_needs_the_owner():
    documents = MemoryDocuments()
    documents.add(_document("a-1", "user-a"))
    documents.add(_document("b-1", "user-b"))
    documents.add(_document("shelf-1", "", predefined=True))
    app, seen = _client(documents)
    with TestClient(app) as client:
        shelf = client.post("/ask", json={"question": "hi"})
        denied = client.post("/ask", json={"question": "hi", "scope": "owned"})
        owned = client.post("/ask", json={"question": "hi", "scope": "owned"}, headers=_A)
        own = client.post("/ask", json={"question": "hi", "scope": "document", "document_id": "a-1"}, headers=_A)
        other = client.post("/ask", json={"question": "hi", "scope": "document", "document_id": "b-1"}, headers=_A)
        public = client.post(
            "/ask", json={"question": "hi", "scope": "document", "document_id": "shelf-1"}, headers=_A
        )
        mixed = client.post("/ask", json={"question": "hi", "scope": "owned_and_public"}, headers=_A)
        bad = client.post("/ask", json={"question": "hi", "scope": "shelf"}, headers=_A)
        extra = client.post("/ask", json={"question": "hi", "document_id": "a-1"}, headers=_A)
    assert shelf.status_code == 200
    assert denied.status_code == 401 and denied.json() == {"error": "unauthorized"}
    assert owned.status_code == 200
    assert own.status_code == 200
    assert other.status_code == 404 and other.json() == {"error": "not_found"}
    assert public.status_code == 404
    assert mixed.status_code == 200
    assert bad.status_code == 400 and bad.json() == {"error": "invalid_scope"}
    assert extra.status_code == 400 and extra.json() == {"error": "invalid_scope"}
    assert [item.scope_kind for item in seen] == [None, "owned", "document", "owned_and_public"]
    assert seen[1].owner_id == "user-a"
    assert seen[2].scope_document_id == "a-1"
    assert seen[2].owner_id == "user-a"
    assert all(item.owner_id != "user-b" for item in seen)


def test_deleted_document_is_unavailable_to_ask_and_detail():
    documents = MemoryDocuments()
    documents.add(replace(_document("a-1", "user-a"), status="deleted"))
    app, seen = _client(documents)
    with TestClient(app) as client:
        ask = client.post("/ask", json={"question": "hi", "scope": "document", "document_id": "a-1"}, headers=_A)
        detail = client.get("/documents/a-1", headers=_A)
    assert ask.status_code == detail.status_code == 404
    assert not seen
