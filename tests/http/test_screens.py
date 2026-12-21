import json
import logging
from dataclasses import replace
from datetime import datetime, timezone

from fastapi.testclient import TestClient

from fin_docs_rag.domain.jobs import mark_queued
from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Analysis, Document, Job, Report, Stage, User, document_for_caller
from fin_docs_rag.http.app import create_app

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 1, 1, tzinfo=timezone.utc)
_HEADERS = {"x-subject": "user-a", "x-email": "a@example.com"}
_FIELDS = {
    "ongoing_charge": {"state": "stated", "quote": "1,25 %", "number": 1.25},
    "sri": {"state": "not_stated"},
    "holding_period": {"state": "not_extracted"},
}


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

    def load(self, document_id: str) -> Document | None:
        return self.documents.get(document_id)

    def owned(self, caller_id: str) -> list[Document]:
        return [
            document
            for document in self.documents.values()
            if document.owner == caller_id and not document.predefined
        ]


class MemoryBlobs:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class MemoryJobs:
    def __init__(self) -> None:
        self.jobs: dict[str, Job] = {}
        self.stage_rows: dict[tuple[str, str], Stage] = {}
        self.analysis_rows: list[Analysis] = []
        self.report_rows: list[Report] = []

    def add(self, job: Job) -> None:
        self.jobs[job.id] = job

    def get(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    def for_document(self, document_id: str) -> list[Job]:
        return [job for job in self.jobs.values() if job.document_id == document_id]

    def claim(self, job_id: str, worker_id: str, now: datetime, redelivered: bool = False) -> Job | None:
        return None

    def queue_if_unclaimed(self, job_id: str, now: datetime) -> Job | None:
        current = self.jobs.get(job_id)
        if current is None:
            return None
        updated = mark_queued(current, now)
        if updated is None:
            return None
        self.jobs[job_id] = updated
        return updated

    def stages(self, document_id: str) -> list[Stage]:
        return [stage for (doc_id, _name), stage in self.stage_rows.items() if doc_id == document_id]

    def save_stage(self, stage: Stage) -> None:
        self.stage_rows[stage.document_id, stage.name] = stage

    def drop_stages(self, document_id: str, names: tuple[str, ...]) -> None:
        for name in names:
            self.stage_rows.pop((document_id, name), None)

    def save_role(self, job_id: str, call) -> None:
        return None

    def roles(self, job_id: str) -> list:
        return []

    def save_analysis(self, analysis: Analysis) -> None:
        self.analysis_rows.append(analysis)

    def analyses(self, document_id: str) -> list[Analysis]:
        return [row for row in self.analysis_rows if row.document_id == document_id]

    def save_report(self, report: Report) -> None:
        self.report_rows.append(report)

    def reports(self, document_id: str) -> list[Report]:
        return [row for row in self.report_rows if row.document_id == document_id]

    def save_scorer(self, job_id: str, copy: dict) -> None:
        return None

    def scorer(self, job_id: str) -> dict | None:
        return None


class MemoryQueue:
    def __init__(self) -> None:
        self.sent: list[str] = []

    def send(self, job_id: str) -> None:
        self.sent.append(job_id)

    def renew(self, job_id: str) -> None:
        return None


def _document(document_id: str, status: str, stage: str) -> Document:
    return Document(
        id=document_id,
        owner="user-a",
        name=f"{document_id}.pdf",
        blob_location=f"{document_id}.pdf",
        type="pdf",
        size=12,
        predefined=False,
        status=status,
        stage=stage,
        created=WHEN,
        updated=LATER,
    )


def _job(job_id: str, document_id: str, status: str, message: str) -> Job:
    return Job(
        id=job_id,
        document_id=document_id,
        type="index",
        status=status,
        retry_count=0,
        created=WHEN,
        updated=LATER,
        error_code="unavailable" if message else "",
        error_message=message,
        owner="",
        trace_id="trace-1",
    )


def _app(documents: MemoryDocuments, jobs: MemoryJobs, blobs: MemoryBlobs, queue: MemoryQueue):
    def ask(envelope):
        return Answer(envelope.request_id, None, "Noted.", (), (), (), {"children": []})

    return create_app(
        read_sheet=lambda: {"funds": [{"isin": "FI0000000000"}]},
        ping=lambda: None,
        ask=ask,
        sign_in=_sign_in,
        users=MemoryUsers(),
        documents=documents,
        clock=lambda: LATER,
        uploads=blobs,
        check_pdf=lambda data: None if data.startswith(b"%PDF") else "not_pdf",
        jobs=jobs,
        queue=queue,
        static_dir=None,
    )


def test_a_silent_running_job_fails_on_the_board_and_a_fresh_one_stays(caplog):
    caplog.set_level(logging.INFO, logger="fin_docs_rag.worker")
    documents = MemoryDocuments()
    jobs = MemoryJobs()
    stale = replace(_document("stale-doc", "indexing", "index"), updated=WHEN)
    fresh = _document("fresh-doc", "indexing", "index")
    documents.add(stale)
    documents.add(fresh)
    jobs.add(_job("job-stale", stale.id, "running", ""))
    jobs.add(_job("job-fresh", fresh.id, "running", ""))
    app = _app(documents, jobs, MemoryBlobs(), MemoryQueue())
    with TestClient(app) as client:
        board = client.get("/board", headers=_HEADERS)
        refused = client.post("/documents/fresh-doc/retry", headers=_HEADERS)
    rows = {row["id"]: row for row in board.json()["documents"]}
    assert rows["stale-doc"]["status"] == "failed"
    assert rows["fresh-doc"]["status"] == "indexing"
    assert refused.status_code == 409
    assert jobs.get("job-stale").status == "failed"
    assert jobs.get("job-fresh").status == "running"
    assert any('"signal": "job_failed"' in record.getMessage() and '"kind": "stale"' in record.getMessage() for record in caplog.records)


def test_a_recent_stage_stays_running_and_an_old_stage_keeps_its_progress():
    documents = MemoryDocuments()
    jobs = MemoryJobs()
    moving = replace(_document("moving-doc", "indexing", "index"), updated=WHEN)
    stuck = replace(_document("stuck-doc", "indexing", "index"), updated=WHEN)
    documents.add(moving)
    documents.add(stuck)
    jobs.add(_job("job-moving", moving.id, "running", ""))
    jobs.add(_job("job-stuck", stuck.id, "running", ""))
    jobs.save_stage(Stage(moving.id, "index", "running", 0.5, WHEN, LATER))
    jobs.save_stage(Stage(stuck.id, "index", "running", 0.4, WHEN, WHEN))
    app = _app(documents, jobs, MemoryBlobs(), MemoryQueue())
    with TestClient(app) as client:
        board = client.get("/board", headers=_HEADERS)
    rows = {row["id"]: row for row in board.json()["documents"]}
    assert rows["moving-doc"]["status"] == "indexing"
    assert rows["stuck-doc"]["status"] == "failed"
    assert rows["stuck-doc"]["progress"] == 0.4
    assert jobs.get("job-moving").status == "running"
    assert jobs.get("job-stuck").status == "failed"
    assert jobs.stage_rows[stuck.id, "index"].measured_progress == 0.4


def test_the_board_shows_the_failed_column_and_a_later_read_sees_the_retry():
    documents = MemoryDocuments()
    jobs = MemoryJobs()
    blobs = MemoryBlobs()
    queue = MemoryQueue()
    failed = _document("failed-doc", "failed", "index")
    moving = _document("moving-doc", "extracting", "parse")
    done = _document("done-doc", "completed", "report")
    gone = _document("gone-doc", "deleted", "uploaded")
    documents.add(failed)
    documents.add(moving)
    documents.add(done)
    documents.add(gone)
    jobs.add(_job("job-failed", failed.id, "failed", "unavailable"))
    jobs.save_stage(Stage(moving.id, "parse", "running", 0.5, WHEN, LATER))
    jobs.save_analysis(Analysis(done.id, 1, "checked", _FIELDS, LATER))
    blobs.put(f"reports/{done.id}/1.json", json.dumps({"fields": _FIELDS, "summary": ["1,25 %"]}).encode())
    jobs.save_report(Report(done.id, 1, f"reports/{done.id}/1.json", 1, LATER))
    app = _app(documents, jobs, blobs, queue)
    with TestClient(app) as client:
        rejected = client.post("/upload", headers=_HEADERS, files={"file": ("a.txt", b"hello", "text/plain")})
        sheet = client.get("/sheet")
        asked = client.post("/ask", json={"caller": "demo", "question": "What is the ongoing cost?"})
        board = client.get("/board", headers=_HEADERS)
        retry = client.post("/documents/failed-doc/retry", headers=_HEADERS)
        again = client.get("/documents/failed-doc", headers=_HEADERS)
        second = client.post("/documents/done-doc/analysis", headers=_HEADERS)
        idle = client.post("/documents/moving-doc/analysis", headers=_HEADERS)
        missing = client.post("/documents/failed-doc/retry")
    rows = {row["id"]: row for row in board.json()["documents"]}
    assert rejected.status_code == 400
    assert rejected.json() == {"error": "not_pdf"}
    assert sheet.status_code == 200
    assert asked.status_code == 200
    assert set(rows) == {"failed-doc", "moving-doc", "done-doc"}
    assert rows["failed-doc"]["failure"] == {"reason": "unavailable", "action": "retry"}
    assert "failed_job_id" not in rows["failed-doc"]
    assert "failure" not in retry.json()
    assert rows["failed-doc"]["type"] == "pdf"
    assert rows["failed-doc"]["size"] == 12
    assert rows["failed-doc"]["column"] == "Preparation and indexing"
    assert rows["failed-doc"]["operation"] == "Preparation and indexing"
    assert rows["failed-doc"]["error"] == "unavailable"
    assert rows["failed-doc"]["started"] == WHEN.isoformat()
    assert rows["failed-doc"]["updated"] == LATER.isoformat()
    assert "progress" not in rows["failed-doc"]
    assert rows["moving-doc"]["column"] == "Extraction"
    assert rows["moving-doc"]["progress"] == 0.5
    assert "error" not in rows["moving-doc"]
    assert rows["done-doc"]["column"] == "Completed"
    assert rows["done-doc"]["fields"]["sri"] == {"state": "not_stated"}
    assert rows["done-doc"]["fields"]["holding_period"] == {"state": "not_extracted"}
    assert rows["done-doc"]["report"]["summary"] == ["1,25 %"]
    assert retry.status_code == 200
    assert retry.json()["status"] == "queued"
    assert retry.json()["stage"] == "index"
    assert retry.json()["column"] == "Preparation and indexing"
    assert "error" not in retry.json()
    assert queue.sent[0] == "job-failed"
    assert jobs.get("job-failed").status == "queued"
    assert again.json()["status"] == "queued"
    assert second.status_code == 200
    assert second.json()["status"] == "queued"
    assert second.json()["stage"] == "analysis"
    assert second.json()["column"] == "Analysis"
    assert jobs.for_document("done-doc")[-1].type == "analyse"
    assert queue.sent[-1] == jobs.for_document("done-doc")[-1].id
    assert queue.sent[-1] != "job-failed"
    assert idle.status_code == 409
    assert missing.status_code == 401


def test_board_failure_guidance_is_safe_with_and_without_history():
    documents, jobs = MemoryDocuments(), MemoryJobs()
    documents.add(_document("doc", "failed", "analysis"))
    job = replace(_job("j", "doc", "failed", "private detail"), error_code="rejected")
    jobs.add(job)
    with TestClient(_app(documents, jobs, MemoryBlobs(), MemoryQueue())) as client:
        def read():
            response = client.get("/documents/doc", headers=_HEADERS)
            assert "private detail" not in response.text
            return response.json()["failure"]

        assert read() == {"reason": "validation", "action": "retry"}
        jobs.history = lambda _: [{"kind": "failed", "time": LATER, "cause": "no_text"}]
        assert read() == {"reason": "no_text", "action": "replace"}
        jobs.history = lambda _: [{"kind": "failed", "time": WHEN, "cause": "no_text"}]
        jobs.add(replace(job, error_code="unexpected"))
        assert read() == {"reason": "unexpected", "action": "retry"}
        jobs.add(_job("other", "doc", "queued", ""))
        assert read()["action"] == "details"
