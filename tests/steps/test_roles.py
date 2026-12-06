from datetime import datetime, timezone
from types import SimpleNamespace

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.records import Document
from fin_docs_rag.domain.scope import document_scope, scope_allows, shelf_scope
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.steps.roles import _research

WHEN = datetime(2026, 12, 3, tzinfo=timezone.utc)


class Embedder:
    last_call = None

    def embed(self, text: str) -> list[float]:
        return [0.0]


class Chat:
    def __init__(self) -> None:
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 1, 1)
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}


class Search:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        self.scope = None

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        self.scope = scope
        effective = shelf_scope() if scope is None else scope
        found = []
        for row in self.rows:
            if doc_ids is not None and row["doc_id"] not in doc_ids:
                continue
            if not scope_allows(row["owner_id"], row["doc_id"], effective):
                continue
            found.append(row["chunk"])
        return found


def test_research_reads_the_owners_chunks():
    document = Document(
        "doc-1",
        "user-a",
        "kid.pdf",
        "doc-1.pdf",
        "pdf",
        1,
        False,
        "indexing",
        "index",
        WHEN,
        WHEN,
    )
    chunk = Chunk("doc-1:costs:1:0", "doc-1", "costs", 1, 0, "0,30 %")
    search = Search([{"owner_id": "user-a", "doc_id": "doc-1", "chunk": chunk}])
    chunks, call = _research(
        document,
        SimpleNamespace(embedder=Embedder(), search=search, chat=Chat()),
    )
    assert chunks == [chunk]
    assert search.scope == document_scope("user-a", "doc-1")
    assert call.prompt_id == "grade_v2"
