import json
import logging
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient

from fin_docs_rag.domain.jobs import claim_job, mark_queued
from fin_docs_rag.domain.models import REPORT_FIELDS, Answer, Chunk
from fin_docs_rag.domain.records import Document, User, document_for_caller
from fin_docs_rag.domain.scope import chunk_index_key
from fin_docs_rag.http.app import create_app
from fin_docs_rag.ingest.upload_pdf import upload_error
from fin_docs_rag.ports import Delivery, DependencyFailure, ModelCall
from fin_docs_rag.worker import WorkerDeps, enqueue_analysis, handle

_QUOTE = "0,30 %"
_ROW = "Hallinnolliset maksut ja muut hallinto- tai toimintakulut 0,30 %."
_BAD = "holding period is 99 years"

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
_HEADERS = {"x-subject": "user-a", "x-email": "a@example.com"}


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


class MemoryDocs:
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


class MemoryJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, object] = {}
        self.stage_rows: dict[tuple[str, str], object] = {}
        self.role_rows: dict[str, list] = {}
        self.analysis_rows: dict[tuple[str, int], object] = {}
        self.report_rows: dict[tuple[str, int], object] = {}
        self.scorer_rows: dict[str, dict] = {}
        self.on_stage = None

    def add(self, job) -> None:
        self.jobs[job.id] = job

    def get(self, job_id: str):
        return self.jobs.get(job_id)

    def for_document(self, document_id: str) -> list:
        return [job for job in self.jobs.values() if job.document_id == document_id]

    def claim(self, job_id: str, worker_id: str, now: datetime, redelivered: bool = False):
        current = self.jobs.get(job_id)
        if current is None:
            return None
        updated = claim_job(current, worker_id, now, redelivered)
        if updated is None:
            return None
        stored = self.jobs[job_id]
        if stored.status != current.status or stored.owner != current.owner:
            return None
        self.jobs[job_id] = updated
        return updated

    def queue_if_unclaimed(self, job_id: str, now: datetime):
        current = self.jobs.get(job_id)
        if current is None:
            return None
        updated = mark_queued(current, now)
        if updated is None:
            return None
        self.jobs[job_id] = updated
        return updated

    def stages(self, document_id: str) -> list:
        return [stage for (doc_id, _name), stage in self.stage_rows.items() if doc_id == document_id]

    def save_stage(self, stage) -> None:
        self.stage_rows[stage.document_id, stage.name] = stage
        if self.on_stage is not None:
            self.on_stage(stage)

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
        self.report_rows[report.document_id, report.version] = report

    def reports(self, document_id: str) -> list:
        return [row for (doc_id, _version), row in self.report_rows.items() if doc_id == document_id]

    def save_scorer(self, job_id: str, copy: dict) -> None:
        self.scorer_rows[job_id] = copy

    def scorer(self, job_id: str) -> dict | None:
        return self.scorer_rows.get(job_id)


class MemoryQueue:
    def __init__(self) -> None:
        self.sent: list[str] = []
        self.renewed: list[str] = []
        self.fail_send = False

    def send(self, job_id: str) -> None:
        if self.fail_send:
            raise RuntimeError("bus")
        self.sent.append(job_id)

    def renew(self, job_id: str) -> None:
        self.renewed.append(job_id)


class MemoryBlobs:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}
        self.gets = 0

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        self.gets += 1
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class MemoryIndex:
    def __init__(self, always_fail: bool = False) -> None:
        self.rows: dict[str, dict] = {}
        self.calls = 0
        self.fail_times = 0
        self.always_fail = always_fail

    def replace_document(self, doc_id: str, documents: list[dict]) -> None:
        self.calls += 1
        self.rows = {key: row for key, row in self.rows.items() if row["doc_id"] != doc_id}
        if self.calls == 1 and self.fail_times:
            self.rows[f"{doc_id}_stale"] = {"doc_id": doc_id, "chunk_key": f"{doc_id}_stale"}
        for row in documents:
            self.rows[row["chunk_key"]] = row
        if self.always_fail or self.fail_times:
            if self.fail_times:
                self.fail_times -= 1
            raise DependencyFailure("search")


class Embed:
    last_call = None

    def embed(self, text: str) -> list[float]:
        return [0.0]


class MemorySearch:
    def __init__(self, index: MemoryIndex) -> None:
        self.index = index
        self.calls = 0
        self.doc_ids: list = []

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        self.calls += 1
        self.doc_ids.append(doc_ids)
        rows = [row for row in self.index.rows.values() if doc_ids is None or row["doc_id"] in doc_ids]
        return [
            Chunk(row["id"], row["doc_id"], row["section"], row["page"], 0, row["content"], row["source_title"])
            for row in rows
        ]


class ScriptChat:
    def __init__(self, search: bool = False, fields=None, sentences=None, schema_fail: bool = False) -> None:
        self.search = search
        self.fields = fields
        self.sentences = [] if sentences is None else sentences
        self.schema_fail = schema_fail
        self.ids: list[str] = []
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.ids.append(prompt_id)
        self.last_call = ModelCall(prompt_id, "fake", "v", 4, 2, 3)
        if prompt_id == "analysis_v1" and self.schema_fail:
            raise DependencyFailure("schema")
        if prompt_id == "grade_v2":
            return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
        if prompt_id == "analysis_v1":
            if self.fields is not None:
                return {"fields": self.fields(payload)}
            return {
                "fields": [
                    {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
                    for field in REPORT_FIELDS
                ]
            }
        if prompt_id == "check_v1":
            return {"search": self.search}
        if prompt_id == "report_v1":
            return {"sentences": list(self.sentences)}
        raise AssertionError(prompt_id)


def _section_pdf() -> bytes:
    document = pymupdf.open()
    for text in ("Purpose\nAlpha fund details.", "Product\nBeta fund details."):
        page = document.new_page()
        page.insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def test_index_progress_follows_each_chunk():
    world = _world(pdf=_section_pdf())
    running = []

    def on_stage(stage):
        if stage.name == "index" and stage.status == "running":
            running.append(stage.measured_progress)

    world.jobs.on_stage = on_stage
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    finished = world.jobs.stage_rows[document_id, "index"]
    assert running[0] == 0
    assert any(value is not None and 0 < value < 1 for value in running)
    assert finished.status == "finished"
    assert finished.measured_progress == 1


def _pdf(text: str = "public synthetic") -> bytes:
    document = pymupdf.open()
    document.new_page()
    document[0].insert_text((72, 72), text)
    data = document.tobytes()
    document.close()
    return data


def _world(index: MemoryIndex | None = None, chat: ScriptChat | None = None, pdf: bytes | None = None):
    index = index or MemoryIndex()
    docs = MemoryDocs()
    jobs = MemoryJobs()
    queue = MemoryQueue()
    blobs = MemoryBlobs()
    traces: list[dict] = []
    sleeps: list[float] = []

    def ask(envelope):
        return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})

    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=ask,
        sign_in=_sign_in,
        users=MemoryUsers(),
        documents=docs,
        clock=lambda: WHEN,
        uploads=blobs,
        check_pdf=upload_error,
        jobs=jobs,
        queue=queue,
        write_trace=traces.append,
        static_dir=None,
    )
    deps = WorkerDeps(
        documents=docs,
        jobs=jobs,
        blobs=blobs,
        embedder=Embed(),
        index=index,
        queue=queue,
        clock=lambda: WHEN,
        sleep=sleeps.append,
        write_trace=traces.append,
        search=MemorySearch(index),
        chat=chat or ScriptChat(),
    )
    return SimpleNamespace(
        docs=docs,
        jobs=jobs,
        queue=queue,
        blobs=blobs,
        index=index,
        traces=traces,
        sleeps=sleeps,
        deps=deps,
        app=app,
        pdf=pdf or _pdf(),
        chat=deps.chat,
        search=deps.search,
    )


def _post(world):
    with TestClient(world.app) as client:
        return client.post(
            "/upload",
            headers=_HEADERS,
            files={"file": ("mine.pdf", world.pdf, "application/pdf")},
        )


def test_a_repeated_index_leaves_one_chunk_set():
    index = MemoryIndex()
    index.fail_times = 1
    world = _world(index)
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    assert uploaded.json()["status"] == "queued"
    assert index.calls == 0
    handle(Delivery(world.queue.sent[0]), world.deps)
    keys = set(index.rows)
    assert keys == {chunk_index_key(document_id, item) for item in range(len(keys))}
    assert f"{document_id}_stale" not in keys
    assert index.calls == 2
    assert world.queue.sent[0] in world.queue.renewed
    job = world.jobs.get(world.queue.sent[0])
    world.jobs.add(replace(job, status="failed", owner=""))
    handle(Delivery(job.id), world.deps)
    assert index.calls == 2
    assert set(index.rows) == keys
    assert {stage.name for stage in world.jobs.stages(document_id)} == {
        "intake",
        "parse",
        "extraction_assist",
        "index",
        "analysis",
        "report",
    }


def test_a_second_delivery_does_not_start_an_owned_job():
    world = _world()
    _post(world)
    job = world.jobs.get(world.queue.sent[0])
    world.jobs.add(replace(job, status="running", owner="other"))
    handle(Delivery(job.id), world.deps)
    assert world.index.calls == 0
    assert world.jobs.get(job.id).owner == "other"
    assert world.jobs.get(job.id).status == "running"


def test_a_deleted_document_stops_before_the_next_write():
    world = _world()

    def on_stage(stage) -> None:
        if stage.name == "intake" and stage.status == "finished":
            row = world.docs.load(stage.document_id)
            world.docs.add(replace(row, status="deleted"))

    world.jobs.on_stage = on_stage
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    assert world.index.calls == 0
    assert world.blobs.gets == 0
    assert {stage.name for stage in world.jobs.stages(document_id)} == {"intake"}
    assert world.docs.load(document_id).status == "deleted"
    assert world.jobs.get(world.queue.sent[0]).status == "stopped"


def _repeated_ongoing(_payload):
    rows = []
    for field in REPORT_FIELDS:
        row = {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
        rows.append(row)
        if field == "ongoing_charge":
            rows.append(row)
    return rows


def test_a_repeated_report_field_is_stored_and_the_card_keeps_rejected():
    world = _world(chat=ScriptChat(fields=_repeated_ongoing))
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    job = world.jobs.get(world.queue.sent[0])
    assert job.error_code == "rejected"
    assert job.error_message == "The model sent the field ongoing_charge twice."
    with TestClient(world.app) as client:
        card = client.get(f"/documents/{document_id}", headers=_HEADERS)
    assert card.json()["error"] == "rejected"
    assert card.json()["stage"] == "analysis"


def test_a_schema_failure_names_the_format_and_the_card_stays_unavailable():
    world = _world(chat=ScriptChat(schema_fail=True))
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    job = world.jobs.get(world.queue.sent[0])
    assert job.error_code == "unavailable"
    assert job.error_message == "The model reply did not match the required format, including after one retry."
    with TestClient(world.app) as client:
        card = client.get(f"/documents/{document_id}", headers=_HEADERS)
    assert card.json()["error"] == "unavailable"


def test_a_failed_stage_is_still_failed_after_the_handler_returns():
    world = _world(MemoryIndex(always_fail=True))
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    job = world.jobs.get(world.queue.sent[0])
    assert job.status == "failed"
    assert job.owner == ""
    assert job.error_code == "unavailable"
    assert world.jobs.stage_rows[document_id, "index"].status == "failed"
    assert world.sleeps == [0.2, 0.4]
    assert world.docs.load(document_id).stage == "index"
    world.queue.send(job.id)
    assert world.queue.sent == [job.id, job.id]
    handle(Delivery(job.id), world.deps)
    assert list(world.jobs.jobs) == [job.id]
    assert world.jobs.get(job.id).status == "failed"


def test_the_lock_is_renewed_during_a_stage(monkeypatch):
    monkeypatch.setattr("fin_docs_rag.worker._RENEW_S", 0.01)
    world = _world()
    index = world.index
    original = index.replace_document

    def replace_document(doc_id, documents):
        opened = len(world.queue.renewed)
        deadline = time.monotonic() + 2
        while len(world.queue.renewed) == opened:
            if time.monotonic() > deadline:
                raise AssertionError(opened)
            time.sleep(0.005)
        original(doc_id, documents)

    index.replace_document = replace_document
    _post(world)
    handle(Delivery(world.queue.sent[0]), world.deps)
    assert world.jobs.get(world.queue.sent[0]).status == "completed"


def test_a_first_delivery_does_not_take_a_running_job():
    world = _world()
    _post(world)
    job = world.jobs.get(world.queue.sent[0])
    world.jobs.add(replace(job, status="running", owner="other"))
    handle(Delivery(job.id), world.deps)
    kept = world.jobs.get(job.id)
    assert world.index.calls == 0
    assert kept.owner == "other"
    assert kept.status == "running"
    assert kept.retry_count == job.retry_count


def test_a_repeat_delivery_takes_a_running_job():
    world = _world()
    _post(world)
    job = world.jobs.get(world.queue.sent[0])
    world.jobs.add(replace(job, status="running", owner="other", retry_count=0))
    handle(Delivery(job.id, delivery_count=1), world.deps)
    taken = world.jobs.get(job.id)
    assert world.index.calls > 0
    assert taken.status == "completed"
    assert taken.owner == ""
    assert taken.retry_count == 1


def test_the_last_delivery_fails_the_job_without_running():
    world = _world()
    uploaded = _post(world)
    job = world.jobs.get(world.queue.sent[0])
    handle(Delivery(job.id, delivery_count=9), world.deps)
    failed = world.jobs.get(job.id)
    assert world.index.calls == 0
    assert failed.status == "failed"
    assert failed.error_code == "dead_letter"
    assert world.jobs.stage_rows[uploaded.json()["id"], "queued"].status == "failed"


def test_a_delivery_before_the_last_still_runs():
    world = _world()
    _post(world)
    job = world.jobs.get(world.queue.sent[0])
    handle(Delivery(job.id, delivery_count=8), world.deps)
    assert world.index.calls > 0
    assert world.jobs.get(job.id).status == "completed"


def test_a_failed_send_leaves_the_upload_failed(caplog):
    caplog.set_level(logging.ERROR, logger="fin_docs_rag.worker")
    world = _world()
    world.queue.fail_send = True
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    assert uploaded.json()["status"] == "failed"
    assert "enqueue send failed" in caplog.text
    job = world.jobs.for_document(document_id)[0]
    assert job.status == "failed"
    assert job.owner == ""
    world.queue.fail_send = False
    with TestClient(world.app) as client:
        response = client.post(f"/documents/{document_id}/retry", headers=_HEADERS)
    assert response.json()["status"] == "queued"
    assert world.queue.sent == [job.id]


def test_a_failed_retry_send_leaves_the_document_failed():
    world = _world()
    world.queue.fail_send = True
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    with TestClient(world.app) as client:
        response = client.post(f"/documents/{document_id}/retry", headers=_HEADERS)
    assert response.json()["status"] == "failed"
    assert world.queue.sent == []
    assert world.jobs.for_document(document_id)[0].status == "failed"
    assert world.docs.load(document_id).status == "failed"


def test_a_failed_analysis_send_leaves_the_document_completed():
    world = _world()
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    row = world.docs.load(document_id)
    world.queue.fail_send = True
    enqueue_analysis(row, world.jobs, world.queue, world.docs, WHEN, world.traces.append, "job-2", "trace-2")
    assert world.docs.load(document_id).status == "completed"
    assert world.jobs.stage_rows[document_id, "analysis"].status == "finished"
    assert world.jobs.stage_rows[document_id, "report"].status == "finished"
    failed = world.jobs.get("job-2")
    assert failed.status == "failed"
    assert failed.owner == ""


def test_the_job_stays_failed_until_the_send_returns():
    world = _world()
    seen: dict = {}
    original = world.queue.send

    def send(job_id: str) -> None:
        job = world.jobs.get(job_id)
        row = world.docs.load(job.document_id)
        seen["job"] = job.status
        seen["owner"] = job.owner
        seen["document"] = row.status
        original(job_id)

    world.queue.send = send
    uploaded = _post(world)
    assert seen == {"job": "failed", "owner": "", "document": "failed"}
    assert uploaded.json()["status"] == "queued"
    assert world.jobs.for_document(uploaded.json()["id"])[0].status == "queued"


def test_a_worker_that_takes_the_job_during_send_keeps_it():
    world = _world()
    original = world.queue.send

    def send(job_id: str) -> None:
        original(job_id)
        world.jobs.claim(job_id, "worker", WHEN)

    world.queue.send = send
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    job = world.jobs.for_document(document_id)[0]
    assert job.status == "running"
    assert job.owner == "worker"
    assert uploaded.json()["status"] != "queued"
    assert world.docs.load(document_id).status != "queued"


def test_a_renew_finishes_before_the_next_receiver_call(monkeypatch):
    monkeypatch.setattr("fin_docs_rag.worker._RENEW_S", 0.01)
    world = _world()
    state = {"active": 0, "max": 0}
    lock = threading.Lock()
    original = world.queue.renew

    def renew(job_id: str) -> None:
        with lock:
            state["active"] += 1
            state["max"] = max(state["max"], state["active"])
        try:
            time.sleep(0.05)
            original(job_id)
        finally:
            with lock:
                state["active"] -= 1

    world.queue.renew = renew
    index = world.index
    replace = index.replace_document

    def replace_document(doc_id, documents):
        deadline = time.monotonic() + 2
        while state["active"] == 0:
            if time.monotonic() > deadline:
                raise AssertionError("renew did not start")
            time.sleep(0.005)
        replace(doc_id, documents)

    index.replace_document = replace_document
    _post(world)
    handle(Delivery(world.queue.sent[0]), world.deps)
    assert state["max"] == 1
    assert world.jobs.get(world.queue.sent[0]).status == "completed"


def test_a_dead_letter_fails_the_job_on_that_stage():
    world = _world()
    uploaded = _post(world)
    job = world.jobs.get(world.queue.sent[0])
    world.jobs.add(replace(job, status="running", owner="other"))
    handle(Delivery(job.id, delivery_count=10, dead=True), world.deps)
    failed = world.jobs.get(job.id)
    assert world.index.calls == 0
    assert failed.status == "failed"
    assert failed.error_code == "dead_letter"
    assert failed.owner == ""
    assert world.jobs.stage_rows[uploaded.json()["id"], "queued"].status == "failed"


def _failure_lines(caplog) -> list[dict]:
    lines = []
    for record in caplog.records:
        if record.name != "fin_docs_rag.worker":
            continue
        text = record.getMessage()
        if text.startswith("{"):
            lines.append(json.loads(text))
    return lines


def test_a_failed_stage_writes_one_failure_line(caplog):
    caplog.set_level(logging.INFO, logger="fin_docs_rag.worker")
    world = _world(MemoryIndex(always_fail=True))
    _post(world)
    handle(Delivery(world.queue.sent[0]), world.deps)
    job = world.jobs.get(world.queue.sent[0])
    assert _failure_lines(caplog) == [
        {"trace_id": job.trace_id, "job_id": job.id, "kind": "search", "status": "failed"}
    ]
    assert "public synthetic" not in caplog.text


def test_a_dead_letter_writes_the_stage_name(caplog):
    caplog.set_level(logging.INFO, logger="fin_docs_rag.worker")
    world = _world()
    _post(world)
    job = world.jobs.get(world.queue.sent[0])
    handle(Delivery(job.id, delivery_count=10, dead=True), world.deps)
    assert _failure_lines(caplog) == [
        {"trace_id": job.trace_id, "job_id": job.id, "kind": "queued", "status": "failed"}
    ]


def test_the_worker_log_shares_the_enqueue_trace(caplog):
    caplog.set_level(logging.INFO, logger="fin_docs_rag.worker")
    world = _world()
    uploaded = _post(world)
    assert uploaded.json()["status"] == "queued"
    assert world.index.calls == 0
    handle(Delivery(world.queue.sent[0]), world.deps)
    enqueue = world.traces[0]
    records = [record for record in caplog.records if record.name == "fin_docs_rag.worker"]
    assert enqueue["name"] == "enqueue"
    assert enqueue["job_id"] == world.queue.sent[0]
    assert records
    assert all(record.job_id == enqueue["job_id"] and record.trace_id == enqueue["trace_id"] for record in records)
    assert {stage.name: stage.status for stage in world.jobs.stages(uploaded.json()["id"])}["intake"] == "finished"
    assert world.docs.load(uploaded.json()["id"]).status == "completed"


def _claims(payload):
    chunk_id = payload["chunks"][0]["id"]
    rows = []
    for field in REPORT_FIELDS:
        if field == "ongoing_charge":
            rows.append({"field": field, "status": "present", "chunk_id": chunk_id, "quote": _QUOTE, "number": 0.3})
        elif field == "holding_period":
            rows.append({"field": field, "status": "present", "chunk_id": chunk_id, "quote": _BAD, "number": 99})
        else:
            rows.append({"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None})
    return rows


def _public(world) -> dict:
    return [item for item in world.traces if item.get("name") == "run_document"][-1]


def test_a_report_keeps_a_stated_field_and_drops_a_bad_sentence():
    chat = ScriptChat(fields=_claims, sentences=[_QUOTE, "Buy this fund."])
    world = _world(chat=chat, pdf=_pdf(_ROW))
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    analysis = world.jobs.analyses(document_id)[0].structured_result
    assert analysis["ongoing_charge"]["state"] == "stated"
    assert analysis["ongoing_charge"]["number"] == 0.3
    assert analysis["ongoing_charge"]["quote"] == _QUOTE
    assert analysis["sri"] == {"state": "not_stated"}
    assert analysis["holding_period"] == {"state": "not_extracted"}
    assert _BAD not in json.dumps(analysis)
    stored = json.loads(world.blobs.files[f"reports/{document_id}/1.json"])
    assert stored["fields"] == analysis
    assert stored["summary"] == [_QUOTE]
    scorer = world.jobs.scorer(world.queue.sent[0])
    assert scorer["dropped"][0]["quote"] == _BAD
    assert scorer["dropped"][0]["number"] == 99
    public = json.dumps(_public(world))
    assert _BAD not in public
    assert "Buy this fund." not in public
    assert _QUOTE not in public
    assert "dropped" not in _public(world)
    roles = {call.role: call for call in world.jobs.roles(world.queue.sent[0])}
    assert roles["intake"].prompt_version == "" and roles["intake"].tokens == 0
    assert roles["extraction_assist"].prompt_version == "" and roles["extraction_assist"].tokens == 0
    assert chat.ids[0] == "grade_v2"
    assert "answer_v2" not in chat.ids and "router_v1" not in chat.ids
    assert world.search.doc_ids == [[document_id]]


def test_a_search_past_the_two_extra_does_not_run():
    world = _world(chat=ScriptChat(search=True))
    _post(world)
    handle(Delivery(world.queue.sent[0]), world.deps)
    assert world.search.calls == 3
    assert world.chat.ids.count("check_v1") == 2
    public = _public(world)
    assert public["cap"] == 2
    assert public["pass"] == 3
    assert [child["role"] for child in public["children"]].count("research") == 3


def test_a_second_analysis_does_not_reindex():
    world = _world()
    uploaded = _post(world)
    document_id = uploaded.json()["id"]
    handle(Delivery(world.queue.sent[0]), world.deps)
    indexed = world.index.calls
    searched = world.search.calls
    row = world.docs.load(document_id)
    enqueue_analysis(row, world.jobs, world.queue, world.docs, WHEN, world.traces.append, "job-2", "trace-2")
    handle(Delivery("job-2"), world.deps)
    assert world.index.calls == indexed
    assert world.search.calls == searched + 1
    assert {row.version for row in world.jobs.analyses(document_id)} == {1, 2}
    assert world.docs.load(document_id).status == "completed"
