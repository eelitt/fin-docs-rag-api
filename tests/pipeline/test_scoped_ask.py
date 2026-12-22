from dataclasses import replace

import pytest

from fin_docs_rag.adapters.search import AuthorizedSearch
from fin_docs_rag.domain.models import Chunk, RequestEnvelope
from fin_docs_rag.domain.scope import (
    document_scope,
    owned_and_public_scope,
    owned_scope,
    scope_allows,
    shelf_scope,
)
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.ports import DependencyFailure, ModelCall

SHEET = {
    "grounding_version": 1,
    "funds": [
        {
            "isin": "FI0008804729",
            "product": {"state": "not_stated"},
            "sri": {"state": "not_stated"},
            "holding_period": {"state": "not_stated"},
            "ongoing_charge": {
                "state": "stated",
                "number": 0.3,
                "quote": "0,30 %",
                "citation": {"source_id": "FI0008804729", "title": "Kid", "quote": "0,30 %"},
            },
            "entry_cost": {"state": "not_stated"},
            "exit_cost": {"state": "not_stated"},
        }
    ]
}


def _chunk(doc_id: str, text: str) -> Chunk:
    return Chunk(f"{doc_id}:s:1:0", doc_id, "s", 1, 0, text, title=doc_id)


ROWS = (
    ("public", "shelf-1", _chunk("shelf-1", "Shelf fact.")),
    (None, "shelf-old", _chunk("shelf-old", "Old shelf.")),
    ("user-a", "a-1", _chunk("a-1", "Alpha fact.")),
    ("user-a", "a-2", _chunk("a-2", "Alpha two.")),
    ("user-b", "b-1", _chunk("b-1", "Beta fact.")),
)


class FilteringSearch:
    def __init__(self, rows=ROWS) -> None:
        self.rows = rows
        self.scopes = []

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        self.scopes.append(scope)
        allowed = scope if scope is not None else shelf_scope()
        found = []
        for owner, doc_id, chunk in self.rows:
            if not scope_allows(owner, doc_id, allowed):
                continue
            if doc_ids is not None and doc_id not in doc_ids:
                continue
            found.append(chunk)
        return found


class Chat:
    def __init__(self, replies: dict) -> None:
        self.replies = replies
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 10, 5)
        reply = self.replies[prompt_id]
        return reply(payload) if callable(reply) else reply


class Embedder:
    def __init__(self) -> None:
        self.calls = 0
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.calls += 1
        self.last_call = ModelCall("", "fake", "fake", 1, 8, 0)
        return [0.1]


def _route() -> dict:
    return {
        "intent": "lookup",
        "advice_confidence": "low",
        "funds": [],
        "comparison_field": "",
        "search_query": "search",
    }


def _ask(search: FilteringSearch, question: str, replies: dict, **envelope):
    chat = Chat(replies)
    embedder = Embedder()
    result = answer_question(
        RequestEnvelope("11111111-1111-1111-1111-111111111111", "demo", (), question, **envelope),
        AskDeps(chat, embedder, search, SHEET),
    )
    return result, embedder


def _visible(scope) -> list[str]:
    return [chunk.id for owner, doc_id, chunk in ROWS if scope_allows(owner, doc_id, scope)]


def test_each_scope_returns_only_its_chunks_and_never_another_owners():
    replies = {"router_v1": _route(), "grade_v2": lambda payload: {"chunks": []}}
    cases = (
        ({}, shelf_scope()),
        ({"scope_kind": "document", "owner_id": "user-a", "scope_document_id": "a-1"}, document_scope("user-a", "a-1")),
        ({"scope_kind": "owned", "owner_id": "user-a"}, owned_scope("user-a")),
        ({"scope_kind": "owned_and_public", "owner_id": "user-a"}, owned_and_public_scope("user-a")),
    )
    for fields, scope in cases:
        search = FilteringSearch()
        result, _embedder = _ask(search, "What was the auditor's middle name?", replies, **fields)
        assert result.trace["chunk_ids"] == _visible(scope)
        assert all(not chunk_id.startswith("b-1:") for chunk_id in result.trace["chunk_ids"])
        assert search.scopes == [None if scope.kind == "shelf" else scope] * 2


def test_a_shelf_question_abstains_when_the_evidence_is_missing():
    search = FilteringSearch((("user-b", "b-1", _chunk("b-1", "Beta fact.")),))
    result, embedder = _ask(search, "What was the auditor's middle name?", {"router_v1": _route()})
    assert result.reason == "not_in_corpus"
    assert result.answer is None
    assert result.citations == ()
    assert result.trace["chunk_ids"] == []
    assert embedder.calls == 2


def test_an_owned_question_does_not_answer_from_the_public_sheet():
    search = FilteringSearch()
    result, embedder = _ask(
        search,
        "What is the risk indicator of FI0008804729?",
        {"router_v1": _route(), "grade_v2": lambda payload: {"chunks": []}},
        scope_kind="owned",
        owner_id="user-a",
    )
    assert embedder.calls == 2
    assert result.reason == "not_in_corpus"
    assert result.answer is None

    mixed, mixed_embedder = _ask(
        FilteringSearch(),
        "What is the risk indicator of FI0008804729?",
        {"router_v1": _route()},
        scope_kind="owned_and_public",
        owner_id="user-a",
    )
    assert mixed_embedder.calls == 0
    assert mixed.answer is not None


def test_a_document_question_keeps_a_quote_and_drops_one_that_is_not_in_the_chunk():
    def grade(payload: dict) -> dict:
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}

    def answer(payload: dict) -> dict:
        return {
            "can_answer": True,
            "answer": "Alpha fact.",
            "citations": [{"chunk_id": payload["chunks"][0]["id"], "quote": "Alpha fact."}],
            "reason": "",
        }

    kept, _embedder = _ask(
        FilteringSearch(),
        "What does the note say?",
        {"router_v1": _route(), "grade_v2": grade, "answer_v3": answer},
        scope_kind="document",
        owner_id="user-a",
        scope_document_id="a-1",
    )
    assert kept.reason is None
    assert kept.answer == "Alpha fact."
    assert kept.citations[0].quote == "Alpha fact."
    assert kept.chunk_ids == ("a-1:s:1:0",)

    dropped, _embedder = _ask(
        FilteringSearch(),
        "What does the note say?",
        {
            "router_v1": _route(),
            "grade_v2": grade,
            "answer_v3": {
                "can_answer": True,
                "answer": "Beta fact.",
                "citations": [{"chunk_id": "a-1:s:1:0", "quote": "Beta fact."}],
                "reason": "",
            },
        },
        scope_kind="document",
        owner_id="user-a",
        scope_document_id="a-1",
    )
    assert dropped.reason == "ungrounded"
    assert dropped.answer is None
    assert dropped.citations == ()


@pytest.mark.parametrize(
    "kind, document_id, titles",
    [("document", "a-2", []), ("owned", None, ["a-1"]), ("owned_and_public", None, ["shelf-1", "a-1"])],
)
def test_stale_private_hits_never_reach_fee_followup_grading_or_trace(kind, document_id, titles):
    followups = []

    class UnfilteredSearch:
        def hybrid(self, _query, _vector, _isins, doc_ids, _scope):
            if doc_ids is not None:
                followups.append(doc_ids)
                assert doc_ids == ["a-1"]
                return [replace(_chunk("a-1", "Hallinnolliset maksut 1 %"), owner_id="user-b")]
            return [replace(chunk, owner_id=owner) for owner, _id, chunk in ROWS]

    class Documents:
        def active_ids(self, owner, ids):
            assert owner == "user-a"
            assert ids <= {"a-1", "a-2"}
            return ids & {"a-1"}

    def grade(payload):
        assert [item["id"].split(":")[0] for item in payload["chunks"]] == titles
        assert all("Hallinnolliset maksut" not in item["text"] for item in payload["chunks"])
        return {"chunks": []}

    search = AuthorizedSearch(UnfilteredSearch(), Documents())
    result, _ = _ask(
        search, "What is the ongoing cost of a-1?", {"router_v1": _route(), "grade_v2": grade},
        scope_kind=kind, owner_id="user-a", scope_document_id=document_id,
    )
    assert list(result.documents_searched) == titles
    assert [chunk_id.split(":")[0] for chunk_id in result.trace["chunk_ids"]] == titles
    assert not result.citations
    assert followups == ([["a-1"]] if document_id is None else [])


def test_shelf_needs_no_postgres_and_mixed_search_drops_private_hits_during_an_outage():
    class Search:
        def hybrid(self, *_args):
            return [replace(chunk, owner_id=owner) for owner, _id, chunk in ROWS]

    class Unavailable:
        def active_ids(self, _owner, _ids):
            raise DependencyFailure("unavailable")

    search = AuthorizedSearch(Search(), Unavailable())
    for scope in (None, owned_and_public_scope("user-a")):
        assert [hit.doc_id for hit in search.hybrid("fund", [0.1], None, scope=scope)] == ["shelf-1"]
    with pytest.raises(DependencyFailure, match="unavailable"):
        search.hybrid("fund", [0.1], None, scope=owned_scope("user-a"))
