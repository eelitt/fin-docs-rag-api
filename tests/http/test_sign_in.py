from datetime import datetime, timedelta, timezone

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from fin_docs_rag.adapters.entra import entra_sign_in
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

    def load(self, document_id: str) -> Document | None:
        return self.documents.get(document_id)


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


def test_another_user_cannot_delete_retry_or_analyse():
    documents = MemoryDocumentStore()
    other = _document("other-doc", "user-b", False)
    shelf = _document("shelf-doc", "", True)
    documents.add(other)
    documents.add(shelf)
    headers = {"x-subject": "user-a", "x-email": "a@example.com"}
    with TestClient(_app(MemoryUserStore(), documents)) as client:
        deleted = client.delete("/documents/other-doc", headers=headers)
        retry = client.post("/documents/other-doc/retry", headers=headers)
        analysis = client.post("/documents/other-doc/analysis", headers=headers)
        shelf_retry = client.post("/documents/shelf-doc/retry", headers=headers)
    assert deleted.status_code == 404
    assert retry.status_code == 404
    assert analysis.status_code == 404
    assert shelf_retry.status_code == 404
    assert documents.load("other-doc") == other


def test_sign_in_config_is_public_and_missing_when_unset():
    app = _app(MemoryUserStore(), MemoryDocumentStore())
    with TestClient(app) as client:
        missing = client.get("/sign-in/config")
        sheet = client.get("/sheet")
    assert missing.status_code == 404
    assert sheet.status_code == 200
    configured = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=_ask,
        static_dir=None,
        entra_client_id="client-id",
        entra_authority="https://contoso.ciamlogin.com/tenant",
        entra_api_scope="api://api-client-id/documents.access",
    )
    with TestClient(configured) as client:
        found = client.get("/sign-in/config")
        sheet = client.get("/sheet")
    assert found.status_code == 200
    assert found.json() == {
        "client_id": "client-id",
        "authority": "https://contoso.ciamlogin.com/tenant",
        "api_scope": "api://api-client-id/documents.access",
    }
    assert sheet.status_code == 200


def test_a_live_token_is_accepted_once_and_a_header_subject_is_not(monkeypatch):
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    issuer = "https://tenant-id.ciamlogin.com/tenant-id/v2.0"
    monkeypatch.setattr(
        "fin_docs_rag.adapters.entra._metadata",
        lambda authority: (issuer, "https://keys.example/jwks"),
    )
    monkeypatch.setattr(
        "fin_docs_rag.adapters.entra._key",
        lambda jwks_uri, token: private.public_key(),
    )
    token = jwt.encode(
        {
            "oid": "oid-1",
            "email": "a@example.com",
            "aud": "api-client-id",
            "scp": "documents.access",
            "iss": issuer,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        private,
        algorithm="RS256",
    )
    users = MemoryUserStore()
    documents = MemoryDocumentStore()
    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=_ask,
        sign_in=lambda headers: entra_sign_in(
            headers, "api-client-id", "https://contoso.ciamlogin.com/tenant", "api://api-client-id/documents.access"
        ),
        users=users,
        documents=documents,
        clock=lambda: WHEN,
        uploads=MemoryBlob(),
        check_pdf=lambda _data: None,
        static_dir=None,
    )
    pdf = {"file": ("a.pdf", b"%PDF-1.4", "application/pdf")}
    with TestClient(app) as client:
        missing = client.post("/upload")
        header = client.post(
            "/upload",
            headers={"x-subject": "s11-live", "x-email": "live@example.com"},
            files=pdf,
        )
        accepted = client.post("/upload", headers={"Authorization": f"Bearer {token}"}, files=pdf)
        claims = {
            "oid": "oid-1", "aud": "api-client-id", "scp": "documents.access", "iss": issuer,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        }
        no_email = jwt.encode(claims, private, algorithm="RS256")
        again = client.post("/upload", headers={"Authorization": f"Bearer {no_email}"}, files=pdf)
        unknown = jwt.encode({**claims, "oid": "new-oid"}, private, algorithm="RS256")
        missing_email = client.get("/me", headers={"Authorization": f"Bearer {unknown}"})
        sheet = client.get("/sheet")
    assert missing.status_code == 401
    assert header.status_code == 401
    assert users.get("s11-live") is None
    assert accepted.status_code == 200
    assert again.status_code == 200
    assert missing_email.status_code == 401
    assert users.get("oid-1") == User("oid-1", "a@example.com", WHEN)
    assert sheet.status_code == 200
    assert sheet.json() == {"funds": []}
