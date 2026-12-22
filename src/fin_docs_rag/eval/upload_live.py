import hashlib
import json
import os
import subprocess
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fin_docs_rag.domain.jobs import claim_job
from fin_docs_rag.domain.models import RequestEnvelope
from fin_docs_rag.domain.records import Document, Job
from fin_docs_rag.eval.run import open_eval_store, prompt_versions, store_report
from fin_docs_rag.eval.staging import FixtureIndex, emit_report, fixture_index
from fin_docs_rag.eval.upload import (
    load_upload_golden,
    score_two_dates,
    score_upload,
    upload_dir,
)
from fin_docs_rag.ingest.parse_pdf import parse_pdf
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.worker import WorkerDeps, run_document

_OWNER = "user-a"
_OTHER = "user-b"
_REQUEST = "11111111-1111-1111-1111-111111111111"
_OTHER_QUESTION = "Mikä on juokseva kulu?"


class _Docs:
    def __init__(self) -> None:
        self.documents: dict[str, Document] = {}

    def add(self, document: Document) -> None:
        self.documents[document.id] = document

    def load(self, document_id: str) -> Document | None:
        return self.documents.get(document_id)


class _Jobs:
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

    def claim(self, job_id: str, worker_id: str, now: datetime, redelivered: bool = False):
        current = self.jobs.get(job_id)
        if current is None:
            return None
        updated = claim_job(current, worker_id, now, redelivered)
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


class _Blobs:
    def __init__(self) -> None:
        self.files: dict[str, bytes] = {}

    def put(self, name: str, data: bytes) -> None:
        self.files[name] = data

    def get(self, name: str) -> bytes:
        return self.files[name]

    def delete(self, name: str) -> None:
        self.files.pop(name, None)


class _Queue:
    def send(self, job_id: str) -> None:
        return None

    def renew(self, job_id: str) -> None:
        return None


class _Recorded:
    def __init__(self, index) -> None:
        self.index = index
        self.rows: dict[str, dict] = {}

    def replace_document(self, doc_id: str, documents: list[dict]) -> None:
        self.index.replace_document(doc_id, documents)
        self.rows = {key: row for key, row in self.rows.items() if row["doc_id"] != doc_id}
        for row in documents:
            self.rows[row["chunk_key"]] = row


def require_clean(status: str, sha: str) -> str:
    if status.strip():
        raise ValueError("git tree is dirty")
    cleaned = sha.strip()
    if not cleaned:
        raise ValueError("git sha is missing")
    return cleaned


def assemble_report(scored: dict, two_date_misses: list[dict], meta: dict, two_date_items: int) -> dict:
    phases = dict(scored["phases"])
    assistant = phases["assistant"]
    phases["assistant"] = {
        "items": assistant["items"] + two_date_items,
        "passed": assistant["passed"] + two_date_items - len(two_date_misses),
        "failures": [*assistant["failures"], *({"id": miss["id"]} for miss in two_date_misses)],
    }
    return {
        "ok": bool(scored["ok"]) and not two_date_misses,
        "version": scored["version"],
        "phases": phases,
        "answered_when_absent": scored["answered_when_absent"],
        "abstained_when_present": scored["abstained_when_present"],
        "misses": [*scored["misses"], *two_date_misses],
        "tokens": scored["tokens"],
        "git_sha": meta["git_sha"],
        "deployment": meta["deployment"],
        "model_version": meta["model_version"],
        "golden_hash": meta["golden_hash"],
        "chunker_version": meta["chunker_version"],
        "prompt_hashes": meta["prompt_hashes"],
    }


def run_case(case: dict, chat, embedder, search, index, now: datetime, prefix: str = "") -> dict:
    pdf = (upload_dir() / case["file"]).read_bytes()
    docs = _Docs()
    jobs = _Jobs()
    blobs = _Blobs()
    recorded = _Recorded(index)
    traces: list[dict] = []
    doc_id = prefix + case["id"]
    owner = prefix + _OWNER
    _store_pdf(docs, blobs, jobs, doc_id, case["file"], pdf, now, owner)
    deps = _deps(docs, jobs, blobs, embedder, recorded, search, chat, traces, now)
    job_id = f"job-{doc_id}"
    run_document(job_id, deps)
    keys = list(recorded.rows)
    jobs.add(replace(jobs.get(job_id), status="queued", owner=""))
    run_document(job_id, deps)
    pages = parse_pdf(blobs.get(f"{doc_id}.pdf"))
    analysis = dict(jobs.analyses(doc_id)[-1].structured_result)
    analysis.pop("_grounding_version", None)
    stored = json.loads(blobs.files[f"reports/{doc_id}/1.json"])
    children = [
        child
        for item in traces
        if item.get("name") == "run_document"
        for child in item.get("children") or []
    ]
    tokens: dict[str, int] = {}
    for call in jobs.roles(job_id):
        tokens[call.role] = tokens.get(call.role, 0) + call.tokens
    sheet = {"funds": []}
    answers = [
        _answer(chat, embedder, search, owner, question["question"], sheet, "document", doc_id)
        for question in case["questions"]
    ]
    other = _answer(chat, embedder, search, _OTHER, _OTHER_QUESTION, sheet, "document", doc_id)
    return {
        "document_id": doc_id,
        "type": docs.load(doc_id).type,
        "path": docs.load(doc_id).blob_location,
        "text": "\n".join(page.text for page in pages),
        "chunk_count": len(keys),
        "keys": keys,
        "keys_again": list(recorded.rows),
        "research": [child["evidence_ids"] for child in children if child.get("role") == "research"],
        "analysis_passes": [child.get("pass") for child in children if child.get("role") == "analysis"],
        "chunks": {row["id"]: row["content"] for row in recorded.rows.values()},
        "fields": analysis,
        "report_fields": stored["fields"],
        "summary": stored["summary"],
        "dropped_quotes": [claim.get("quote", "") for claim in (jobs.scorer(job_id) or {}).get("dropped") or []],
        "tokens": tokens,
        "answers": answers,
        "other_owner_chunks": sorted(set(other["retrieved_ids"]) | set(other["chunk_ids"])),
        "model_versions": sorted({
            child["model_version"] for child in children if child.get("model_version")
        } | {version for row in [*answers, other] for version in row["model_versions"]}),
    }


def run_two_dates(case: dict, chat, embedder, search, index, now: datetime, prefix: str = "") -> list[dict]:
    docs = _Docs()
    jobs = _Jobs()
    blobs = _Blobs()
    recorded = _Recorded(index)
    owner = prefix + _OWNER
    for copy in case["documents"]:
        pdf = (upload_dir() / copy["file"]).read_bytes()
        doc_id = prefix + copy["id"]
        _store_pdf(docs, blobs, jobs, doc_id, copy["file"], pdf, now, owner)
        run_document(
            f"job-{doc_id}",
            _deps(docs, jobs, blobs, embedder, recorded, search, chat, [], now),
        )
        loaded = docs.load(doc_id)
        if loaded is None or loaded.status != "completed":
            raise RuntimeError(f"{doc_id} did not complete")
    sheet = {"funds": []}
    answers = []
    for question in case["questions"]:
        document_id = prefix + question["source"] if question["scope"] == "document" else None
        answer = _answer(chat, embedder, search, owner, question["question"], sheet, question["scope"], document_id)
        for citation in answer["citations"]:
            citation["source_id"] = citation["source_id"].removeprefix(prefix)
        answers.append(answer)
    return answers


def main() -> None:
    from fin_docs_rag.adapters.mlflow_log import log_upload_run
    from fin_docs_rag.composition import build_chat, build_ingest
    from fin_docs_rag.config import load_env_file, settings_from_env

    root = Path(__file__).resolve().parents[3]
    load_env_file(root / ".env")
    status, sha = _git_state(root)
    git_sha = require_clean(status, sha)
    settings = settings_from_env()
    index_name = fixture_index(os.environ.get("UPLOAD_EVAL_INDEX", ""), settings.index_name, "upload")
    _blob, embedder, search = build_ingest(replace(settings, index_name=index_name))
    index = FixtureIndex(search)
    prefix = f"eval-{uuid4().hex}-"
    chat = build_chat(settings)
    golden = load_upload_golden()
    try:
        now = datetime.now(timezone.utc)
        observed = [run_case(case, chat, embedder, search, index, now, prefix) for case in golden["fixtures"]]
        scored = score_upload(golden, observed)
        answers = run_two_dates(golden["two_dates"], chat, embedder, search, index, now, prefix)
        report = assemble_report(
            scored,
            score_two_dates(golden["two_dates"], answers),
            _meta(root, chat, git_sha),
            len(answers),
        )
    finally:
        index.cleanup()
    fixtures = [*golden["fixtures"], *golden["two_dates"]["documents"]]
    report.update(
        index_name=index_name,
        model_versions=sorted({
            version for row in [*observed, *answers] for version in row["model_versions"]
        }),
        pdf_hashes={item["file"]: hashlib.sha256((upload_dir() / item["file"]).read_bytes()).hexdigest() for item in fixtures},
    )
    log_upload_run(report, os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns"))
    store_report("upload", report, open_eval_store(settings), datetime.now(timezone.utc))
    emit_report("upload", report)
    if not report["ok"]:
        raise SystemExit(1)


def _store_pdf(docs, blobs, jobs, doc_id: str, name: str, pdf: bytes, now: datetime, owner: str) -> None:
    docs.add(
        Document(doc_id, owner, name, f"{doc_id}.pdf", "pdf", len(pdf), False, "queued", "queued", now, now)
    )
    blobs.put(f"{doc_id}.pdf", pdf)
    jobs.add(Job(f"job-{doc_id}", doc_id, "index", "queued", 0, now, now, "", "", "", f"trace-{doc_id}"))


def _deps(docs, jobs, blobs, embedder, index, search, chat, traces: list[dict], now: datetime) -> WorkerDeps:
    return WorkerDeps(
        docs,
        jobs,
        blobs,
        embedder,
        index,
        _Queue(),
        lambda: now,
        lambda _seconds: None,
        traces.append,
        search,
        chat,
        capture_scorer=True,
        document_chunks=getattr(search, "document_chunks", None),
    )


class _AnswerSearch:
    def __init__(self, search):
        self.search = search
        self.retrieved = set()

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        rows = self.search.hybrid(query, vector, isin_filter, doc_ids, scope)
        self.retrieved.update(row.id for row in rows)
        return rows


def _answer(chat, embedder, search, owner: str, question: str, sheet: dict, scope: str, document_id) -> dict:
    observed_search = _AnswerSearch(search)
    result = answer_question(
        RequestEnvelope(_REQUEST, owner, (), question, scope, owner, document_id),
        AskDeps(chat, embedder, observed_search, sheet),
    )
    return {
        "reason": result.reason,
        "answer": result.answer,
        "quotes": [citation.quote for citation in result.citations],
        "citations": [citation.to_dict() for citation in result.citations],
        "chunk_ids": list(result.chunk_ids),
        "retrieved_ids": sorted(observed_search.retrieved),
        "model_versions": sorted({
            child["model_version"] for child in result.trace["children"] if child.get("model_version")
        }),
    }


def _meta(root: Path, chat, git_sha: str) -> dict:
    call = chat.last_call
    chunker = Path(__file__).resolve().parents[1] / "domain" / "chunking.py"
    return {
        "git_sha": git_sha,
        "deployment": "" if call is None else call.deployment,
        "model_version": "" if call is None else call.model_version,
        "golden_hash": hashlib.sha256((upload_dir() / "golden.json").read_bytes()).hexdigest(),
        "chunker_version": hashlib.sha256(chunker.read_bytes()).hexdigest()[:12],
        "prompt_hashes": prompt_versions(root / "prompts"),
    }


def _git_state(root: Path) -> tuple[str, str]:
    return _git(root, "status", "--porcelain"), _git(root, "rev-parse", "HEAD")


def _git(root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout


if __name__ == "__main__":
    main()
