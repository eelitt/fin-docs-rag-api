import json
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timezone

from fin_docs_rag.domain.jobs import claim_job
from fin_docs_rag.domain.models import REPORT_FIELDS, Chunk, RequestEnvelope
from fin_docs_rag.domain.records import Document, Job
from fin_docs_rag.domain.scope import scope_allows
from fin_docs_rag.eval.upload import load_upload_golden, score_upload, upload_dir
from fin_docs_rag.ingest.parse_pdf import parse_pdf
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.worker import WorkerDeps, run_document

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
_COST = "Mikä on juokseva kulu?"


class MemoryDocs:
    def __init__(self) -> None:
        self.documents: dict[str, Document] = {}

    def add(self, document: Document) -> None:
        self.documents[document.id] = document

    def load(self, document_id: str) -> Document | None:
        return self.documents.get(document_id)


class MemoryJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.stage_rows: dict[tuple[str, str], object] = {}
        self.role_rows: dict[str, list] = {}
        self.analysis_rows: dict[tuple[str, int], object] = {}
        self.scorer_rows: dict[str, dict] = {}

    def add(self, job: Job) -> None:
        self.jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def for_document(self, document_id: str) -> list[Job]:
        return [job for job in self.jobs.values() if job.document_id == document_id]

    def claim(self, job_id: str, worker_id: str, now: datetime):
        current = self.jobs.get(job_id)
        if current is None:
            return None
        updated = claim_job(current, worker_id, now)
        if updated is None:
            return None
        self.jobs[job_id] = updated
        return updated

    def stages(self, document_id: str) -> list:
        return [stage for (doc_id, _name), stage in self.stage_rows.items() if doc_id == document_id]

    def save_stage(self, stage) -> None:
        self.stage_rows[stage.document_id, stage.name] = stage

    def drop_stages(self, document_id: str, names: tuple[str, ...]) -> None:
        for name in names:
            self.stage_rows.pop((document_id, name), None)

    def save_role(self, job_id: str, call) -> None:
        self.role_rows.setdefault(job_id, []).append(call)

    def roles(self, job_id: str) -> list:
        return list(self.role_rows.get(job_id, []))

    def save_analysis(self, analysis) -> None:
        self.analysis_rows[analysis.document_id, analysis.version] = analysis

    def analyses(self, document_id: str) -> list:
        return [row for (doc_id, _version), row in self.analysis_rows.items() if doc_id == document_id]

    def save_report(self, report) -> None:
        return None

    def reports(self, document_id: str) -> list:
        return []

    def save_scorer(self, job_id: str, copy: dict) -> None:
        self.scorer_rows[job_id] = copy

    def scorer(self, job_id: str) -> dict | None:
        return self.scorer_rows.get(job_id)


class MemoryQueue:
    def send(self, job_id: str) -> None:
        return None

    def renew(self, job_id: str) -> None:
        return None


class MemoryBlobs:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class MemoryIndex:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def replace_document(self, doc_id: str, documents: list[dict]) -> None:
        self.rows = {key: row for key, row in self.rows.items() if row["doc_id"] != doc_id}
        for row in documents:
            self.rows[row["chunk_key"]] = row


class Embedder:
    def __init__(self) -> None:
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.last_call = ModelCall("embed", "fake", "fake", 1, 1, 0)
        return [0.0]


class Search:
    def __init__(self, index: MemoryIndex) -> None:
        self.index = index

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        found = []
        for row in self.index.rows.values():
            if doc_ids is not None and row["doc_id"] not in doc_ids:
                continue
            if scope is not None and not scope_allows(row["owner_id"], row["doc_id"], scope):
                continue
            found.append(
                Chunk(row["id"], row["doc_id"], row["section"], row["page"], 0, row["content"], row["source_title"])
            )
        return found


class FixtureChat:
    def __init__(self, case: dict) -> None:
        self.case = case
        self.analysis_calls = 0
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 3, 2)
        if prompt_id == "grade_v2":
            return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
        if prompt_id == "analysis_v1":
            spec = self.case["passes"][min(self.analysis_calls, len(self.case["passes"]) - 1)]
            self.analysis_calls += 1
            return _analysis(spec, payload)
        if prompt_id == "check_v1":
            return {"search": True}
        if prompt_id == "report_v1":
            return {"sentences": list(self.case["sentences"])}
        if prompt_id == "router_v1":
            return {
                "intent": "lookup",
                "advice_confidence": "low",
                "funds": [],
                "comparison_field": "",
                "search_query": payload["question"],
            }
        if prompt_id == "answer_v2":
            question = next(item for item in self.case["questions"] if item["question"] == payload["question"])
            if question["kind"] != "quote":
                return {"can_answer": False, "answer": "", "citations": [], "reason": "not_in_corpus"}
            quote = question["quote"]
            chunk_id = next(item["id"] for item in payload["chunks"] if quote in item["text"])
            return {
                "can_answer": True,
                "answer": quote,
                "citations": [{"chunk_id": chunk_id, "quote": quote}],
                "reason": "",
            }
        raise AssertionError(prompt_id)


def _analysis(spec: dict, payload: dict) -> dict:
    fields = []
    horizons: dict[str, dict] = {}
    for field in REPORT_FIELDS:
        fields.append(_leaf(field, spec.get(field), payload))
    for field, item in spec.items():
        if field in REPORT_FIELDS or not field.startswith("performance_scenarios."):
            continue
        _year, rest = field.split(".", 2)[1:]
        _place(horizons, _year, rest.split("."), _leaf(field, item, payload))
    scenarios = []
    for year, body in horizons.items():
        scenarios.append({"year": year, **body})
    return {"fields": fields, "performance_scenarios": scenarios}


def _leaf(field: str, item, payload: dict) -> dict:
    if item is None:
        return {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
    quote, number = item
    chunk_id = next((row["id"] for row in payload["chunks"] if quote and quote in row["text"]), "")
    return {"field": field, "status": "present", "chunk_id": chunk_id, "quote": quote, "number": number}


def _place(horizons: dict, year: str, path: list[str], leaf: dict) -> None:
    body = horizons.setdefault(year, _blank_horizon())
    cursor = body
    for part in path[:-1]:
        cursor = cursor[part]
    cursor[path[-1]] = {key: leaf[key] for key in ("status", "chunk_id", "quote", "number")}


def _blank_horizon() -> dict:
    empty = {"status": "absent", "chunk_id": "", "quote": "", "number": None}
    outcome = lambda: {"amount": dict(empty), "annual_return": dict(empty)}
    return {
        "example_amount": dict(empty),
        "stress": outcome(),
        "unfavourable": outcome(),
        "moderate": outcome(),
        "favourable": outcome(),
        "total_cost": dict(empty),
        "cost_impact": dict(empty),
    }


def _observe(case: dict) -> dict:
    pdf = (upload_dir() / case["file"]).read_bytes()
    docs = MemoryDocs()
    jobs = MemoryJobs()
    blobs = MemoryBlobs()
    index = MemoryIndex()
    chat = FixtureChat(case)
    embedder = Embedder()
    search = Search(index)
    traces: list[dict] = []
    doc_id = case["id"]
    docs.add(
        Document(
            doc_id,
            "user-a",
            case["file"],
            f"{doc_id}.pdf",
            "pdf",
            len(pdf),
            False,
            "queued",
            "queued",
            WHEN,
            WHEN,
        )
    )
    blobs.put(f"{doc_id}.pdf", pdf)
    job_id = f"job-{doc_id}"
    jobs.add(
        Job(job_id, doc_id, "index", "queued", 0, WHEN, WHEN, "", "", "", f"trace-{doc_id}")
    )
    deps = WorkerDeps(
        docs,
        jobs,
        blobs,
        embedder,
        index,
        MemoryQueue(),
        lambda: WHEN,
        lambda _seconds: None,
        traces.append,
        search,
        chat,
    )
    run_document(job_id, deps)
    keys = list(index.rows)
    jobs.add(replace(jobs.get(job_id), status="queued", owner=""))
    run_document(job_id, deps)
    pages = parse_pdf(blobs.get(f"{doc_id}.pdf"))
    analysis = jobs.analyses(doc_id)[-1].structured_result
    stored = json.loads(blobs.files[f"reports/{doc_id}/1.json"])
    children = [
        child
        for item in traces
        if item.get("name") == "run_document"
        for child in item.get("children") or []
    ]
    research = [child["evidence_ids"] for child in children if child.get("role") == "research"]
    analysis_passes = [child.get("pass") for child in children if child.get("role") == "analysis"]
    dropped = [claim.get("quote", "") for claim in (jobs.scorer(job_id) or {}).get("dropped") or []]
    tokens: dict[str, int] = {}
    for call in jobs.roles(job_id):
        tokens[call.role] = tokens.get(call.role, 0) + call.tokens
    sheet = {"funds": []}
    answers = [
        _answer(chat, embedder, search, doc_id, "user-a", question["question"], sheet)
        for question in case["questions"]
    ]
    other = _answer(chat, embedder, search, doc_id, "user-b", _COST, sheet)
    return {
        "document_id": doc_id,
        "type": docs.load(doc_id).type,
        "path": docs.load(doc_id).blob_location,
        "text": "\n".join(page.text for page in pages),
        "chunk_count": len(keys),
        "keys": keys,
        "keys_again": list(index.rows),
        "research": research,
        "analysis_passes": analysis_passes,
        "chunks": {row["id"]: row["content"] for row in index.rows.values()},
        "fields": analysis,
        "report_fields": stored["fields"],
        "summary": stored["summary"],
        "dropped_quotes": dropped,
        "tokens": tokens,
        "answers": answers,
        "other_owner_chunks": other["chunk_ids"],
    }


def _answer(chat, embedder, search, doc_id: str, owner: str, question: str, sheet: dict) -> dict:
    result = answer_question(
        RequestEnvelope("11111111-1111-1111-1111-111111111111", owner, (), question, "document", owner, doc_id),
        AskDeps(chat, embedder, search, sheet),
    )
    return {
        "reason": result.reason,
        "answer": result.answer,
        "quotes": [citation.quote for citation in result.citations],
        "chunk_ids": list(result.chunk_ids),
    }


def test_the_upload_suite_passes_on_fakes_and_a_stated_absence_fails_it():
    golden = load_upload_golden()
    observed = [_observe(case) for case in golden["fixtures"]]
    scored = score_upload(golden, observed)
    assert scored["misses"] == []
    assert scored["answered_when_absent"] == 0
    assert scored["abstained_when_present"] == 0
    assert scored["ok"] is True
    hostile = observed[1]
    assert 2 in hostile["analysis_passes"]
    assert hostile["analysis_passes"].count(1) == 1
    assert hostile["fields"]["ongoing_charge"]["number"] == 0.3
    assert hostile["fields"]["performance_scenarios"]["1"]["stress"]["amount"]["quote"] == "9 620 EUR"
    assert "0,01 %" in hostile["dropped_quotes"]
    assert "1 EUR" in hostile["dropped_quotes"]
    stored_quotes = json.dumps(hostile["fields"])
    assert "0,01 %" not in stored_quotes
    assert "1 EUR" not in stored_quotes
    wrong = deepcopy(observed)
    wrong[0]["fields"]["ongoing_charge"] = {"state": "stated", "quote": "0,07 %", "number": 0.07}
    wrong_ids = {miss["id"] for miss in score_upload(golden, wrong)["misses"]}
    assert "happy.ongoing_charge" in wrong_ids
    assert "happy.transaction_cost" not in wrong_ids
    observed[0]["answers"][3]["answer"] = "0,50 %"
    observed[0]["answers"][3]["quotes"] = ["0,50 %"]
    failed = score_upload(golden, observed)
    assert failed["answered_when_absent"] == 1
    assert failed["ok"] is False
