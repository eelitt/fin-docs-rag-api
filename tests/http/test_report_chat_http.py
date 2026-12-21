import json
from datetime import datetime, timezone

from azure.core.exceptions import ResourceNotFoundError
from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Document, Report, User, document_for_caller
from fin_docs_rag.http.app import create_app
from fin_docs_rag.pipeline import AskDeps
from fin_docs_rag.ports import DependencyFailure, ModelCall
from fin_docs_rag.report_chat import ChatResult, answer_report_chat

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
_A = {"x-subject": "user-a", "x-email": "a@example.com"}
_B = {"x-subject": "user-b", "x-email": "b@example.com"}
_REPORT = {"fields": {"ongoing_charge": {"state": "stated", "quote": "0,30 %", "number": 0.3}}, "summary": ["0,30 %"]}


def _sign_in(headers):
    subject = headers.get("x-subject")
    if not subject:
        return None
    return subject, headers.get("x-email") or ""


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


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
        return [row for row in self.documents.values() if row.owner == caller_id and not row.predefined]


class MemoryBlobs:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.down = False

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        if self.down:
            raise DependencyFailure("unavailable")
        if name not in self.files:
            raise ResourceNotFoundError()
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class MemoryJobs:
    def __init__(self) -> None:
        self.report_rows: list[Report] = []

    def reports(self, document_id: str) -> list[Report]:
        return [row for row in self.report_rows if row.document_id == document_id]

    def analyses(self, document_id: str) -> list:
        return []

    def for_document(self, document_id: str) -> list:
        return []

    def stages(self, document_id: str) -> list:
        return []


def _document(document_id: str, owner: str, predefined: bool = False, status: str = "completed") -> Document:
    return Document(document_id, owner, f"{document_id}.pdf", f"{document_id}.pdf", "pdf", 1, predefined, status, "report", WHEN, WHEN)


def _answer() -> Answer:
    return Answer("11111111-1111-1111-1111-111111111111", None, "The ongoing cost is 0.3 (0,30 %).", (), (), (), {"children": []})


def _client(documents, jobs, blobs, chat=None, now=None, ask=None, read_sheet=None, record=None, eval_log=None):
    calls = {"n": 0}

    def default_chat(ask_body):
        calls["n"] += 1
        return ChatResult(_answer(), "report")

    def default_ask(envelope):
        return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})

    app = create_app(
        read_sheet=read_sheet or (lambda: {"funds": []}),
        ping=lambda: None,
        ask=ask or default_ask,
        chat_document=chat or default_chat,
        now=now or Clock(),
        sign_in=_sign_in,
        users=MemoryUsers(),
        documents=documents,
        jobs=jobs,
        uploads=blobs,
        clock=lambda: WHEN,
        static_dir=None,
        write_trace=record,
        eval_log=eval_log,
    )
    return app, calls


def _ready():
    documents = MemoryDocuments()
    jobs = MemoryJobs()
    blobs = MemoryBlobs()
    documents.add(_document("doc-1", "user-a"))
    documents.add(_document("doc-2", "user-b"))
    documents.add(_document("shelf-1", "", predefined=True))
    blobs.put("reports/doc-1/1.json", json.dumps(_REPORT).encode())
    jobs.report_rows.append(Report("doc-1", 1, "reports/doc-1/1.json", 1, WHEN))
    return documents, jobs, blobs


def test_owner_can_ask_and_others_cannot():
    documents, jobs, blobs = _ready()
    app, calls = _client(documents, jobs, blobs)
    with TestClient(app) as client:
        own = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        other = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_B)
        signed_out = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"})
        shelf = client.post("/documents/shelf-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        missing = client.post("/documents/doc-2/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert own.status_code == 200
    assert own.json()["source"] == "report"
    assert own.json()["answer"]
    assert other.status_code == 404
    assert signed_out.status_code == 401
    assert shelf.status_code == 404
    assert missing.status_code == 404
    assert calls["n"] == 1


def test_bad_body_does_not_call_the_model_or_advance_the_cap():
    documents, jobs, blobs = _ready()
    clock = Clock()
    app, calls = _client(documents, jobs, blobs, now=clock)
    with TestClient(app) as client:
        extra = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "hi", "scope": "document"}, headers=_A)
        empty = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "  "}, headers=_A)
        long = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "x" * 1001}, headers=_A)
        history = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "hi", "history": [{"question": "a", "answer": "b", "extra": "c"}]},
            headers=_A,
        )
        comma = client.post("/documents/doc,1/chat", json={"report_version": 1, "question": "hi"}, headers=_A)
        signed_out = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "hi"})
        for _ in range(20):
            assert client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A).status_code == 200
        limited = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        public = client.post("/ask", json={"question": "What is the ongoing cost?"})
    assert extra.status_code == 400
    assert empty.status_code == 400
    assert long.status_code == 400
    assert history.status_code == 400
    assert comma.status_code == 400
    assert signed_out.status_code == 401
    assert limited.status_code == 429
    assert public.status_code == 200
    assert calls["n"] == 20


def test_missing_or_unreadable_report_is_404_and_reanalyse_still_answers():
    documents, jobs, blobs = _ready()
    documents.add(_document("doc-3", "user-a", status="analysing"))
    jobs.report_rows.append(Report("doc-3", 1, "reports/doc-3/1.json", 1, WHEN))
    blobs.put("reports/doc-3/1.json", json.dumps(_REPORT).encode())
    documents.add(_document("doc-4", "user-a"))
    jobs.report_rows.append(Report("doc-4", 1, "reports/doc-4/1.json", 1, WHEN))
    blobs.put("reports/doc-4/1.json", b"not-json")
    documents.add(_document("doc-5", "user-a", status="analysing"))
    app, calls = _client(documents, jobs, blobs)
    with TestClient(app) as client:
        analysing = client.post("/documents/doc-3/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        broken = client.post("/documents/doc-4/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        none = client.post("/documents/doc-5/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        documents.add(_document("doc-1", "user-a", status="deleted"))
        gone = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert analysing.status_code == 200
    assert broken.status_code == 404
    assert none.status_code == 404
    assert gone.status_code == 404
    assert calls["n"] == 1


def test_history_limits_and_apostrophe_ids_are_400():
    documents, jobs, blobs = _ready()
    app, calls = _client(documents, jobs, blobs)
    history = [{"question": "What is the ongoing cost?", "answer": "0.3"}]
    with TestClient(app) as client:
        too_many = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "hi", "history": history * 7},
            headers=_A,
        )
        long_question = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "hi", "history": [{"question": "x" * 1001, "answer": "ok"}]},
            headers=_A,
        )
        long_answer = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "hi", "history": [{"question": "ok", "answer": "x" * 2001}]},
            headers=_A,
        )
        apostrophe = client.post("/documents/doc'1/chat", json={"report_version": 1, "question": "hi"}, headers=_A)
    assert too_many.status_code == 400
    assert long_question.status_code == 400
    assert long_answer.status_code == 400
    assert apostrophe.status_code == 400
    assert calls["n"] == 0


def test_rewrite_empty_or_too_long_is_400():
    documents, jobs, blobs = _ready()

    class Chat:
        def __init__(self, rewritten: str) -> None:
            self.rewritten = rewritten
            self.last_call = None

        def complete(self, prompt_id: str, payload: dict) -> dict:
            self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 1, 1)
            return {"question": self.rewritten}

    class Embedder:
        last_call = None

        def embed(self, text: str) -> list[float]:
            return [0.1]

    class Search:
        def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
            return []

    def chat_for(rewritten: str):
        deps = AskDeps(Chat(rewritten), Embedder(), Search(), {"funds": []})

        def chat_document(ask_body):
            return answer_report_chat(ask_body, deps)

        return chat_document

    history = [{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}]
    empty_app, _empty_calls = _client(documents, jobs, blobs, chat=chat_for("  "))
    long_app, _long_calls = _client(documents, jobs, blobs, chat=chat_for("x" * 1001))
    with TestClient(empty_app) as client:
        empty = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "and the holding period?", "history": history},
            headers=_A,
        )
    with TestClient(long_app) as client:
        long = client.post(
            "/documents/doc-1/chat",
            json={"report_version": 1, "question": "and the holding period?", "history": history},
            headers=_A,
        )
    assert empty.status_code == 400
    assert long.status_code == 400


def test_missing_report_blob_is_404():
    documents, jobs, blobs = _ready()
    blobs.delete("reports/doc-1/1.json")
    app, calls = _client(documents, jobs, blobs)
    with TestClient(app) as client:
        missing = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert missing.status_code == 404
    assert calls["n"] == 0


def test_missing_sibling_report_still_answers():
    documents, jobs, blobs = _ready()
    documents.add(_document("doc-6", "user-a"))
    jobs.report_rows.append(Report("doc-6", 1, "reports/doc-6/1.json", 1, WHEN))
    app, calls = _client(documents, jobs, blobs)
    with TestClient(app) as client:
        asked = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert asked.status_code == 200
    assert calls["n"] == 1


def test_invalid_report_encoding_is_404_and_an_unreadable_sibling_is_skipped():
    documents, jobs, blobs = _ready()
    documents.add(_document("doc-6", "user-a"))
    jobs.report_rows.append(Report("doc-6", 1, "reports/doc-6/1.json", 1, WHEN))
    blobs.put("reports/doc-6/1.json", b"\xff")
    app, calls = _client(documents, jobs, blobs)
    body = {"report_version": 1, "question": "What is the ongoing cost?"}
    with TestClient(app) as client:
        assert client.post("/documents/doc-6/chat", json=body, headers=_A).status_code == 404
        assert client.post("/documents/doc-1/chat", json=body, headers=_A).status_code == 200
    assert calls["n"] == 1


def test_report_version_mismatch_is_owner_only_and_does_not_use_quota():
    documents, jobs, blobs = _ready()
    jobs.report_rows.append(Report("doc-1", 2, "reports/doc-1/2.json", 2, WHEN))
    blobs.put("reports/doc-1/2.json", json.dumps(_REPORT).encode())
    fail_sheet = True

    def read_sheet():
        if fail_sheet:
            raise DependencyFailure("sheet")
        return {"funds": []}

    app, calls = _client(documents, jobs, blobs, read_sheet=read_sheet)
    path = "/documents/doc-1/chat"
    question = {"question": "What is the ongoing cost?"}
    with TestClient(app) as client:
        for body in (question, *({**question, "report_version": value} for value in (0, True, 2.0, "2"))):
            rejected = client.post(path, json=body, headers=_A)
            assert rejected.status_code == 400
            assert rejected.json() == {"error": "invalid_report_version"}
        old = {**question, "report_version": 1}
        assert client.post(path, json=old, headers=_B).json() == {"error": "not_found"}
        assert client.post(path, json=old).status_code == 401
        stale = client.post(path, json=old, headers=_A)
        assert stale.status_code == 409
        assert stale.json() == {"error": "report_updated", "report_version": 2, "report": _REPORT}
        assert client.get("/documents/doc-1", headers=_A).json()["report_version"] == 2
        assert client.get("/board", headers=_A).json()["documents"][0]["report_version"] == 2
        assert calls["n"] == 0
        fail_sheet = False
        current = {**question, "report_version": 2}
        for _ in range(20):
            assert client.post(path, json=current, headers=_A).status_code == 200
        assert client.post(path, json=current, headers=_A).status_code == 429
    assert calls["n"] == 20


def test_ownership_lookup_failure_does_not_use_quota(monkeypatch):
    documents, jobs, blobs = _ready()
    app, calls = _client(documents, jobs, blobs)
    body = {"report_version": 1, "question": "What is the ongoing cost?"}

    def unavailable(*_args):
        raise DependencyFailure("unavailable")

    with TestClient(app) as client:
        with monkeypatch.context() as patch:
            patch.setattr(documents, "get", unavailable)
            assert client.post("/documents/doc-1/chat", json=body, headers=_A).status_code == 503
        for _ in range(20):
            assert client.post("/documents/doc-1/chat", json=body, headers=_A).status_code == 200
    assert calls["n"] == 20


def test_blob_outage_is_503_and_does_not_advance_the_cap():
    documents, jobs, blobs = _ready()
    app, calls = _client(documents, jobs, blobs)
    blobs.down = True
    with TestClient(app) as client:
        down = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        blobs.down = False
        for _ in range(20):
            assert client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A).status_code == 200
        limited = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert down.status_code == 503
    assert limited.status_code == 429
    assert calls["n"] == 20


def test_sibling_blob_outage_is_503_and_does_not_advance_the_cap():
    documents, jobs, blobs = _ready()
    documents.add(_document("doc-6", "user-a"))
    jobs.report_rows.append(Report("doc-6", 1, "reports/doc-6/1.json", 1, WHEN))
    blobs.put("reports/doc-6/1.json", json.dumps(_REPORT).encode())
    app, calls = _client(documents, jobs, blobs)

    original = blobs.get

    def get(name: str) -> bytes:
        if name == "reports/doc-6/1.json":
            raise DependencyFailure("unavailable")
        return original(name)

    blobs.get = get
    with TestClient(app) as client:
        down = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        blobs.get = original
        ok = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert down.status_code == 503
    assert ok.status_code == 200
    assert calls["n"] == 1


def test_sheet_read_failure_is_503_and_does_not_advance_the_cap():
    documents, jobs, blobs = _ready()
    down = {"on": True}

    def read_sheet():
        if down["on"]:
            raise DependencyFailure("sheet")
        return {"funds": []}

    app, calls = _client(documents, jobs, blobs, read_sheet=read_sheet)
    with TestClient(app) as client:
        failed = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        down["on"] = False
        stated = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
        for _ in range(19):
            assert client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A).status_code == 200
        limited = client.post("/documents/doc-1/chat", json={"report_version": 1, "question": "What is the ongoing cost?"}, headers=_A)
    assert failed.status_code == 503
    assert stated.status_code == 200
    assert stated.json()["source"] == "report"
    assert limited.status_code == 429
    assert calls["n"] == 20


def test_chat_telemetry_filters_content_and_survives_storage_failure():
    documents, jobs, blobs = _ready()
    emitted = []
    stored = []

    class EvalLog:
        def add_ask(self, trace, _when):
            stored.append(trace)
            raise DependencyFailure("unavailable")

    def chat(_ask):
        base = _answer()
        trace = {
            "chunk_ids": ["private-id"], "route": {"search_query": "private text"},
            "draft": {"citations": [{"quote": "private text"}]},
            "children": [{"name": "rewrite", "input_tokens": 2, "text": "private text"}],
        }
        return ChatResult(Answer(base.request_id, None, base.answer, (), (), (), trace), "report")

    app, _ = _client(documents, jobs, blobs, chat=chat, record=emitted.append, eval_log=EvalLog())
    with TestClient(app) as client:
        outdated = client.post("/documents/doc-1/chat", headers=_A, json={"report_version": 2, "question": "private text"})
        response = client.post("/documents/doc-1/chat", headers=_A, json={"report_version": 1, "question": "private text"})
    assert outdated.status_code == 409
    assert response.status_code == 200
    assert len(stored) == 1
    assert [entry["http_status"] for entry in emitted] == [409, 200]
    assert stored[0]["surface"] == "report_chat"
    assert stored[0]["source"] == "report"
    assert stored[0]["rewritten"] is True
    assert stored[0]["retrieved_count"] == 1
    assert "private" not in json.dumps(emitted)
    assert "user-a" not in json.dumps(stored)
