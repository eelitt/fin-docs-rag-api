from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from fin_docs_rag.domain.models import REPORT_FIELDS, Chunk
from fin_docs_rag.domain.records import Document
from fin_docs_rag.domain.scope import document_scope, scope_allows, shelf_scope
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.steps.roles import _QUERY, run_analysis, _research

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


class _Jobs:
    def __init__(self) -> None:
        self.rows = []
        self.calls = []

    def analyses(self, document_id):
        return [row for row in self.rows if row.document_id == document_id]

    def save_analysis(self, analysis) -> None:
        self.rows.append(analysis)

    def save_scorer(self, job_id, copy) -> None:
        return None

    def save_role(self, job_id, call) -> None:
        self.calls.append(call)


class _GapChat:
    def __init__(self) -> None:
        self.last_call = None
        self.payloads = []
        self.checks = 0

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 1, 1)
        self.payloads.append((prompt_id, payload))
        if prompt_id == "grade_v2":
            return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
        if prompt_id == "check_v1":
            self.checks += 1
            return {"search": self.checks == 1}
        if prompt_id == "analysis_v1":
            seen = {item["id"] for item in payload["chunks"]}
            fields = []
            for field in REPORT_FIELDS:
                if field == "isin" and "doc-1:product:1:0" in seen:
                    fields.append(
                        {
                            "field": field,
                            "status": "present",
                            "chunk_id": "doc-1:product:1:0",
                            "quote": "FI0008801733",
                            "number": None,
                        }
                    )
                elif field == "ongoing_charge" and "doc-1:costs:2:0" in seen:
                    fields.append(
                        {
                            "field": field,
                            "status": "present",
                            "chunk_id": "doc-1:costs:2:0",
                            "quote": "0,19 %",
                            "number": 0.19,
                        }
                    )
                else:
                    fields.append(
                        {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
                    )
            return {"fields": fields}
        raise AssertionError(prompt_id)


class _GapSearch:
    def __init__(self, costs: Chunk, product: Chunk) -> None:
        self.costs = costs
        self.product = product
        self.queries = []

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        self.queries.append(query)
        if query == _QUERY:
            return [self.costs]
        return [self.product]


def test_a_follow_up_search_reads_the_section_the_first_pass_missed():
    costs = Chunk("doc-1:costs:2:0", "doc-1", "costs", 2, 0, "Liiketoimikulut 0,19 %")
    product = Chunk("doc-1:product:1:0", "doc-1", "product", 1, 0, "ISIN FI0008801733")
    search = _GapSearch(costs, product)
    chat = _GapChat()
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
    jobs = _Jobs()
    run_analysis(
        document,
        SimpleNamespace(
            embedder=Embedder(),
            search=search,
            chat=chat,
            jobs=jobs,
            clock=lambda: WHEN,
            sleep=lambda _seconds: None,
        ),
        "job-1",
        [],
    )
    assert search.queries[0] == _QUERY
    assert "ISIN" in search.queries[1]
    assert jobs.rows[-1].structured_result["isin"]["state"] == "stated"
    assert jobs.rows[-1].structured_result["isin"]["quote"] == "FI0008801733"
    assert jobs.rows[-1].job_id == "job-1"
    analysis_payloads = [payload for prompt_id, payload in chat.payloads if prompt_id == "analysis_v1"]
    assert analysis_payloads[1]["rejected"][0]["field"] == "ongoing_charge"
    assert analysis_payloads[1]["rejected"][0]["reason"] == "not on that row"
    analysis_calls = [call for call in jobs.calls if call.prompt_version == "analysis_v1"]
    assert analysis_calls[0].latency_ms == 1
    assert analysis_calls[0].pass_number == 1


def test_follow_up_can_add_cost_without_erasing_verified_isin():
    product = Chunk("doc-1:product:1:0", "doc-1", "product", 1, 0, "ISIN FI0008801733")
    costs = Chunk("doc-1:costs:2:0", "doc-1", "costs", 2, 0, "Hallinnolliset maksut 0,19 %")

    class FollowUpChat(_GapChat):
        def complete(self, prompt_id, payload):
            data = super().complete(prompt_id, payload)
            if prompt_id == "analysis_v1" and self.checks:
                claim = next(claim for claim in data["fields"] if claim["field"] == "isin")
                claim.update(status="absent", chunk_id="", quote="", number=None)
            return data

    jobs = _Jobs()
    deps = SimpleNamespace(
        embedder=Embedder(), search=_GapSearch(product, costs), chat=FollowUpChat(),
        jobs=jobs, clock=lambda: WHEN, sleep=lambda _seconds: None,
    )
    document = Document("doc-1", "user-a", "kid.pdf", "doc-1.pdf", "pdf", 1, False, "indexing", "index", WHEN, WHEN)
    run_analysis(document, deps, "job-1", [])
    assert [row.structured_result["isin"]["state"] for row in jobs.rows] == ["stated", "stated"]
    assert jobs.rows[-1].structured_result["ongoing_charge"]["state"] == "stated"


@pytest.mark.parametrize("count", [0, 13, 17])
def test_complete_document_evidence_is_used_only_within_the_limit(count):
    product = Chunk("doc-1:product:1:0", "doc-1", "product", 1, 0, "ISIN FI0008801733")
    chunks = [Chunk(f"doc-1:costs:2:{index}", "doc-1", "costs", 2, index, "Text") for index in range(count - 1)]
    search = _GapSearch(product, product)
    chat = _GapChat()
    jobs = _Jobs()

    def read_document(scope, limit):
        assert scope == document_scope("user-a", "doc-1")
        assert limit == 17
        return [*chunks, product] if count else []

    deps = SimpleNamespace(embedder=Embedder(), search=search, chat=chat, jobs=jobs, clock=lambda: WHEN,
                           sleep=lambda _seconds: None, document_chunks=read_document)
    document = Document("doc-1", "user-a", "kid.pdf", "doc-1.pdf", "pdf", 1, False, "indexing", "index", WHEN, WHEN)
    run_analysis(document, deps, "job-1", [])
    analysis = next(payload for prompt, payload in chat.payloads if prompt == "analysis_v1")
    assert len(analysis["chunks"]) == (13 if count == 13 else 1)
    assert bool(search.queries) == (count != 13)
    assert jobs.rows[-1].structured_result["isin"]["state"] == "stated"


def test_research_stores_the_embed_call_when_the_embedder_recorded_one():
    recorded = ModelCall("", "embed-dep", "embed-model", 4, 20, 0)

    class RecordingEmbedder:
        def __init__(self) -> None:
            self.last_call = None

        def embed(self, text: str) -> list[float]:
            self.last_call = recorded
            return [0.0]

    class OnceChat:
        def __init__(self) -> None:
            self.last_call = None

        def complete(self, prompt_id: str, payload: dict) -> dict:
            self.last_call = ModelCall(prompt_id, "chat-dep", "chat-model", 2, 3, 4)
            if prompt_id == "grade_v2":
                return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
            if prompt_id == "analysis_v1":
                return {
                    "fields": [
                        {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
                        for field in REPORT_FIELDS
                    ]
                }
            if prompt_id == "check_v1":
                return {"search": False}
            raise AssertionError(prompt_id)

    class OnceSearch:
        def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
            return [Chunk("doc-1:costs:1:0", "doc-1", "costs", 1, 0, "0,30 %")]

    document = Document(
        "doc-1", "user-a", "kid.pdf", "doc-1.pdf", "pdf", 1, False, "indexing", "index", WHEN, WHEN
    )
    jobs = _Jobs()
    run_analysis(
        document,
        SimpleNamespace(
            embedder=RecordingEmbedder(),
            search=OnceSearch(),
            chat=OnceChat(),
            jobs=jobs,
            clock=lambda: WHEN,
            sleep=lambda _seconds: None,
        ),
        "job-1",
        [],
    )
    embed_calls = [call for call in jobs.calls if call.role == "embed"]
    assert len(embed_calls) == 1
    assert embed_calls[0].deployment == "embed-dep"
    assert embed_calls[0].model_version == "embed-model"
    assert embed_calls[0].input_tokens == 20
    assert embed_calls[0].output_tokens == 0
    assert embed_calls[0].tokens == 20
    assert embed_calls[0].pass_number == 1
    analysis_calls = [call for call in jobs.calls if call.role == "analysis"]
    assert analysis_calls[0].deployment == "chat-dep"
    assert analysis_calls[0].input_tokens == 3
    assert analysis_calls[0].output_tokens == 4
    assert analysis_calls[0].tokens == 7
    assert jobs.rows[-1].job_id == "job-1"
