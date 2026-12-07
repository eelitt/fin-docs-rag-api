import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from fin_docs_rag.domain.chunking import chunk_document
from fin_docs_rag.domain.isin import isins_in
from fin_docs_rag.domain.jobs import (
    complete_job,
    extraction_assist,
    fail_job,
    intake,
    stage_finished,
    stop_job,
)
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.records import Document, Job, Stage
from fin_docs_rag.domain.records import RoleCall
from fin_docs_rag.domain.scope import index_row
from fin_docs_rag.ingest.parse_pdf import NoTextLayer, parse_pdf
from fin_docs_rag.ports import (
    BlobStore,
    Chat,
    Delivery,
    DependencyFailure,
    DocumentStore,
    Embedder,
    Index,
    JobQueue,
    JobStore,
    Searcher,
)
from fin_docs_rag.steps.roles import EXTRA_SEARCHES, run_analysis, write_report

_ATTEMPTS = 3
_BACKOFF_S = 0.2
_RENEW_S = 20
_MAX_DELIVERY = 10
_DEPENDENCY_KINDS = frozenset({"search", "timeout", "schema", "unavailable"})
_ANALYSIS_STAGES = ("research", "analysis", "check", "report")
logger = logging.getLogger(__name__)


def _keep_lock(queue: JobQueue, job_id: str, done: threading.Event) -> None:
    while not done.wait(_RENEW_S):
        try:
            queue.renew(job_id)
        except Exception:
            logger.exception("renew failed")


@dataclass
class WorkerDeps:
    documents: DocumentStore
    jobs: JobStore
    blobs: BlobStore
    embedder: Embedder
    index: Index
    queue: JobQueue
    clock: Callable[[], datetime]
    sleep: Callable[[float], None]
    write_trace: Callable[[dict], None]
    search: Searcher
    chat: Chat


def enqueue_upload(
    document: Document,
    jobs: JobStore,
    queue: JobQueue,
    documents: DocumentStore,
    now: datetime,
    write_trace: Callable[[dict], None],
    job_id: str,
    trace_id: str,
) -> Document:
    job = _held_job(job_id, document.id, "index", now, trace_id)
    jobs.add(job)
    holding = replace(document, status="failed", stage="queued", updated=now)
    documents.add(holding)
    return _after_send(job, holding, jobs, queue, documents, now, write_trace, trace_id)


def enqueue_analysis(
    document: Document,
    jobs: JobStore,
    queue: JobQueue,
    documents: DocumentStore,
    now: datetime,
    write_trace: Callable[[dict], None],
    job_id: str,
    trace_id: str,
) -> Document:
    job = _held_job(job_id, document.id, "analyse", now, trace_id)
    jobs.add(job)
    return _after_send(job, document, jobs, queue, documents, now, write_trace, trace_id, "analysis")


def _held_job(job_id: str, document_id: str, job_type: str, now: datetime, trace_id: str) -> Job:
    return Job(
        id=job_id,
        document_id=document_id,
        type=job_type,
        status="failed",
        retry_count=0,
        created=now,
        updated=now,
        error_code="unavailable",
        error_message="unavailable",
        owner="",
        trace_id=trace_id,
    )


def _after_send(
    job: Job,
    document: Document,
    jobs: JobStore,
    queue: JobQueue,
    documents: DocumentStore,
    now: datetime,
    write_trace: Callable[[dict], None],
    trace_id: str,
    stage: str = "queued",
) -> Document:
    write_trace({"trace_id": trace_id, "job_id": job.id, "name": "enqueue"})
    try:
        queue.send(job.id)
    except Exception:
        _logger(job).exception("enqueue send failed")
        return document
    if jobs.queue_if_unclaimed(job.id, now) is None:
        return documents.load(document.id) or document
    queued = replace(document, status="queued", stage=stage, updated=now)
    documents.add(queued)
    return queued


def handle(delivery: Delivery, deps: WorkerDeps, worker_id: str = "worker") -> None:
    job = deps.jobs.get(delivery.job_id)
    if job is None:
        return
    if delivery.dead or delivery.delivery_count >= _MAX_DELIVERY - 1:
        _dead_letter(job, deps)
        return
    run_document(delivery.job_id, deps, worker_id, delivery.delivery_count > 0)


def run_document(job_id: str, deps: WorkerDeps, worker_id: str = "worker", redelivered: bool = False) -> None:
    claimed = deps.jobs.claim(job_id, worker_id, deps.clock(), redelivered)
    if claimed is None:
        return
    if claimed.type == "analyse":
        deps.jobs.drop_stages(claimed.document_id, _ANALYSIS_STAGES)
    log = _logger(claimed)
    deps.write_trace({"trace_id": claimed.trace_id, "job_id": claimed.id, "name": "worker"})
    document_id = claimed.document_id
    chunks: list[Chunk] | None = None
    children: list[dict] = []
    passes = {"n": 0}

    def publish() -> None:
        deps.write_trace(
            {
                "trace_id": claimed.trace_id,
                "job_id": claimed.id,
                "name": "run_document",
                "cap": EXTRA_SEARCHES,
                "pass": passes["n"],
                "children": children,
            }
        )

    def current() -> Job:
        return deps.jobs.get(job_id) or claimed

    def document() -> Document | None:
        return deps.documents.load(document_id)

    def deleted() -> bool:
        row = document()
        return row is None or row.status == "deleted"

    def stop() -> None:
        deps.jobs.add(stop_job(current(), deps.clock()))
        log.info("stopped")

    def kept(name: str) -> float | None:
        matched = [stage.measured_progress for stage in deps.jobs.stages(document_id) if stage.name == name]
        return matched[-1] if matched else None

    def fail(name: str, code: str, message: str, kind: str) -> None:
        now = deps.clock()
        row = document()
        if row is not None:
            deps.jobs.save_stage(Stage(row.id, name, "failed", kept(name), now, now))
            if row.status != "deleted":
                deps.documents.add(replace(row, status="failed", stage=name, updated=now))
        deps.jobs.add(fail_job(current(), code, message, now))
        _failure_line(claimed, kind)
        log.info("failed %s", name)

    def finish(name: str) -> None:
        now = deps.clock()
        deps.jobs.save_stage(Stage(document_id, name, "finished", 1, now, now))

    def mark(name: str, fraction: float) -> None:
        now = deps.clock()
        deps.jobs.save_stage(Stage(document_id, name, "running", fraction, now, now))

    def wrote(name: str) -> None:
        deps.jobs.save_role(job_id, RoleCall(name, "", 0, (), "ok"))
        children.append(
            {"role": name, "prompt_id": "", "latency_ms": 0, "tokens": 0, "evidence_ids": []}
        )

    def texts(report: bool = False) -> list[Chunk]:
        nonlocal chunks
        if chunks is None:
            row = document()

            def on_page(read: int, total: int) -> None:
                mark("parse", read / total)

            pages = parse_pdf(deps.blobs.get(row.blob_location), on_page if report else None)
            chunks = chunk_document(row.id, [(page.number, page.text) for page in pages], "kid")
        return chunks

    def run(name: str, status: str, work: Callable[[], None]) -> bool:
        if deleted():
            stop()
            return False
        if stage_finished(deps.jobs.stages(document_id), name):
            log.info("skip %s", name)
            return True
        for attempt in range(_ATTEMPTS):
            row = document()
            if row is None or row.status == "deleted":
                stop()
                return False
            deps.queue.renew(job_id)
            deps.documents.add(replace(row, status=status, stage=name, updated=deps.clock()))
            if name == "index":
                mark(name, 0)
            done = threading.Event()
            renewer = threading.Thread(target=_keep_lock, args=(deps.queue, job_id, done), daemon=True)
            renewer.start()
            try:
                work()
            except DependencyFailure as error:
                if attempt + 1 == _ATTEMPTS:
                    kind = _failure_kind(name, error)
                    message = "unavailable"
                    if kind == "schema":
                        message = "The model reply did not match the required format, including after one retry."
                    fail(name, "unavailable", message, kind)
                    return False
                deps.sleep(_BACKOFF_S * 2**attempt)
                continue
            except NoTextLayer:
                fail(name, "rejected", "The PDF has no text layer, so it could not be read.", name)
                return False
            except ValueError as error:
                fail(name, "rejected", str(error), name)
                return False
            except Exception:
                log.exception("unexpected %s", name)
                fail(name, "unexpected", "unexpected", name)
                return False
            finally:
                done.set()
                renewer.join()
            finish(name)
            log.info("%s", name)
            return True
        return False

    try:
        ran_intake = not stage_finished(deps.jobs.stages(document_id), "intake")
        if not run("intake", "extracting", lambda: intake(document())):
            return
        if ran_intake:
            wrote("intake")
        if not run("parse", "extracting", lambda: texts(True)):
            return
        ran_assist = not stage_finished(deps.jobs.stages(document_id), "extraction_assist")
        if not run("extraction_assist", "extracting", lambda: extraction_assist(len(texts()))):
            return
        if ran_assist:
            wrote("extraction_assist")
        if not run("index", "indexing", lambda: _index(document(), texts(), deps, lambda fraction: mark("index", fraction))):
            return

        def analyse() -> None:
            passes["n"] = run_analysis(
                document(),
                deps,
                job_id,
                children,
                on_progress=lambda fraction: mark("analysis", fraction),
            )

        if not run("analysis", "analysing", analyse):
            return
        if not run("report", "generating_report", lambda: write_report(document(), deps, job_id, children)):
            return
        now = deps.clock()
        row = document()
        deps.jobs.add(complete_job(current(), now))
        if row is not None and row.status != "deleted":
            deps.documents.add(replace(row, status="completed", stage="report", updated=now))
        log.info("completed")
    finally:
        publish()


def _index(document: Document, chunks: list[Chunk], deps: WorkerDeps, mark) -> None:
    total = len(chunks)
    rows = []
    for index, chunk in enumerate(chunks):
        rows.append(
            index_row(
                chunk,
                deps.embedder.embed(chunk.text),
                document.name,
                isins_in(chunk.text),
                "",
                index,
                document.owner,
            )
        )
        if total:
            mark((index + 1) / total)
    deps.index.replace_document(document.id, rows)


def _stage_progress(deps: WorkerDeps, document_id: str, name: str) -> float | None:
    matched = [stage.measured_progress for stage in deps.jobs.stages(document_id) if stage.name == name]
    return matched[-1] if matched else None


def _dead_letter(job: Job, deps: WorkerDeps) -> None:
    now = deps.clock()
    row = deps.documents.load(job.document_id)
    if row is not None:
        deps.jobs.save_stage(Stage(row.id, row.stage, "failed", _stage_progress(deps, row.id, row.stage), now, now))
        if row.status != "deleted":
            deps.documents.add(replace(row, status="failed", stage=row.stage, updated=now))
        _failure_line(job, row.stage)
    deps.jobs.add(fail_job(job, "dead_letter", "dead-lettered", now))
    _logger(job).info("dead-lettered")


def _failure_kind(stage: str, error: DependencyFailure) -> str:
    kind = str(error)
    if kind in _DEPENDENCY_KINDS:
        return kind
    return stage


def _failure_line(job: Job, kind: str) -> None:
    _logger(job).info(
        "%s",
        json.dumps(
            {"trace_id": job.trace_id, "job_id": job.id, "kind": kind, "status": "failed"},
            ensure_ascii=False,
        ),
    )


def _logger(job: Job) -> logging.LoggerAdapter:
    return logging.LoggerAdapter(logger, {"job_id": job.id, "trace_id": job.trace_id})
