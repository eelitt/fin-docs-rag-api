import json
import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime

from fin_docs_rag.job_history import CAUSES, History, ObservedModel, check_message, record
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
from fin_docs_rag.domain.scope import SearchScope, index_row
from fin_docs_rag.ingest.parse_pdf import NoTextLayer, parse_pdf
from fin_docs_rag.ingest.upload_pdf import MAX_UPLOAD_CHUNKS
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
_BACKOFF_S = 2
_RENEW_S = 20
_MAX_DELIVERY = 10
_NINTH_DELIVERY = _MAX_DELIVERY - 2
_DEPENDENCY_KINDS = frozenset({"search", "timeout", "schema", "unavailable"})
_TRANSIENT = frozenset({"search", "timeout", "unavailable"})
_ANALYSIS_STAGES = ("research", "analysis", "check", "report")
logger = logging.getLogger(__name__)


class LockLost(Exception):
    pass


class Stopped(Exception):
    pass


def _keep_lock(queue: JobQueue, job_id: str, done: threading.Event, lost: threading.Event) -> None:
    while not done.wait(_RENEW_S):
        try:
            queue.renew(job_id)
        except Exception:
            logger.exception("renew failed")
            lost.set()
            return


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
    history: History | None = None
    parse: Callable = parse_pdf
    capture_scorer: bool = False
    document_chunks: Callable[[SearchScope, int], list[Chunk]] | None = None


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
    record(jobs, job.id, now, "queued", "submitted")
    try:
        queue.send(job.id)
    except Exception:
        record(jobs, job.id, now, "queued", "failed", "enqueue")
        _logger(job).exception("enqueue send failed")
        return document
    if jobs.queue_if_unclaimed(job.id, now) is None:
        return documents.load(document.id) or document
    queued = replace(document, status="queued", stage=stage, updated=now)
    documents.add(queued)
    return queued


def _delete_blob(blobs, name: str) -> None:
    try:
        blobs.delete(name)
    except Exception as error:
        if error.__class__.__name__ != "ResourceNotFoundError":
            raise


def _delete_report_blob(deps: WorkerDeps, document_id: str) -> None:
    rows = deps.jobs.analyses(document_id)
    if not rows:
        return
    version = max(row.version for row in rows)
    _delete_blob(deps.blobs, f"reports/{document_id}/{version}.json")


def _clear_stage(deps: WorkerDeps, document_id: str, name: str) -> None:
    if name == "index":
        deps.index.replace_document(document_id, [])
    elif name == "report":
        _delete_report_blob(deps, document_id)


def _release_deleted(job: Job, deps: WorkerDeps) -> bool:
    row = deps.documents.load(job.document_id)
    if row is not None and row.status != "deleted":
        return False
    deps.index.replace_document(job.document_id, [])
    _delete_report_blob(deps, job.document_id)
    if job.status not in ("completed", "stopped"):
        deps.jobs.add(stop_job(job, deps.clock()))
        record(deps.jobs, job.id, deps.clock(), row.stage if row else "", "stopped", "deleted")
    return True


def _restart_analysis(deps: WorkerDeps, job: Job) -> bool:
    if job.type != "analyse":
        return False
    if not stage_finished(deps.jobs.stages(job.document_id), "report"):
        return False
    return all(row.job_id != job.id for row in deps.jobs.analyses(job.document_id))


def _require_document(deps: WorkerDeps, document_id: str) -> None:
    row = deps.documents.load(document_id)
    if row is None or row.status == "deleted":
        raise Stopped()


def handle(delivery: Delivery, deps: WorkerDeps, worker_id: str = "worker") -> None:
    job = deps.jobs.get(delivery.job_id)
    if job is None:
        return
    if job.type == "delete":
        if job.status != "completed":
            _cleanup_document(job, deps)
        return
    if _release_deleted(job, deps):
        return
    if delivery.dead or delivery.delivery_count >= _NINTH_DELIVERY:
        if job.status not in ("completed", "stopped"):
            _dead_letter(job, deps)
        return
    run_document(delivery.job_id, deps, worker_id, delivery.delivery_count > 0)


def _cleanup_document(job: Job, deps: WorkerDeps) -> None:
    row = deps.documents.load(job.document_id)
    if row is None or row.status != "deleted":
        return
    _delete_blob(deps.blobs, row.blob_location)
    deps.index.replace_document(row.id, [])
    locations = {report.blob_location for report in deps.jobs.reports(row.id)}
    locations.update(f"reports/{row.id}/{analysis.version}.json" for analysis in deps.jobs.analyses(row.id))
    for location in sorted(locations):
        _delete_blob(deps.blobs, location)
    deps.jobs.finish_cleanup(job, deps.clock())


def run_document(job_id: str, deps: WorkerDeps, worker_id: str = "worker", redelivered: bool = False) -> None:
    claimed = deps.jobs.claim(job_id, worker_id, deps.clock(), redelivered)
    if claimed is None:
        return
    if _restart_analysis(deps, claimed):
        deps.jobs.drop_stages(claimed.document_id, _ANALYSIS_STAGES)
    history = History(deps, job_id)
    deps = replace(deps, history=history, chat=ObservedModel(deps.chat, history),
                   embedder=ObservedModel(deps.embedder, history))
    history.event("redelivery" if redelivered else "claimed")
    log = _logger(claimed)
    deps.write_trace({"trace_id": claimed.trace_id, "job_id": claimed.id, "name": "worker"})
    document_id = claimed.document_id
    chunks: list[Chunk] | None = None
    children: list[dict] = []
    passes = {"n": 0}
    lost = threading.Event()
    automatic = {"on": redelivered}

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
        history.event("stopped", "deleted")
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
        cause = history.cause or (kind if kind in CAUSES else code)
        if code == "rejected":
            cause = "validation" if name in _ANALYSIS_STAGES else "rejected"
            if message == "The PDF has no text layer, so it could not be read.":
                cause = "no_text"
        history.event("failed", cause, check=check_message(message), model_attempts=history.model_attempts)
        _failure_line(claimed, kind)
        log.info("failed %s", name)

    def finish(name: str) -> None:
        now = deps.clock()
        deps.jobs.save_stage(Stage(document_id, name, "finished", 1, now, now))

    def mark(name: str, fraction: float) -> None:
        now = deps.clock()
        state = "retrying" if automatic["on"] else "running"
        deps.jobs.save_stage(Stage(document_id, name, state, fraction, now, now))

    def hold(name: str, status: str) -> None:
        now = deps.clock()
        try:
            row = document()
            if row is not None and row.status != "deleted":
                deps.documents.add(replace(row, status=status, stage=name, updated=now))
            deps.jobs.save_stage(Stage(document_id, name, "retrying", kept(name), now, now))
        except DependencyFailure:
            log.exception("retry status")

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

            pages = deps.parse(deps.blobs.get(row.blob_location), on_page if report else None)
            chunks = chunk_document(row.id, [(page.number, page.text) for page in pages], "kid")
            if len(chunks) > MAX_UPLOAD_CHUNKS:
                raise ValueError("The PDF produces too many searchable sections.")
        return chunks

    def run(name: str, status: str, work: Callable[[], None]) -> bool:
        if deleted():
            _clear_stage(deps, document_id, name)
            stop()
            return False
        history.start(name, 1)
        if stage_finished(deps.jobs.stages(document_id), name):
            history.event("skipped")
            log.info("skip %s", name)
            return True
        for attempt in range(_ATTEMPTS):
            history.start(name, attempt + 1)
            history.event("started")
            automatic["on"] = redelivered or attempt > 0
            try:
                deps.queue.renew(job_id)
            except Exception:
                history.event("lock_lost", "lock")
                log.exception("renew failed")
                hold(name, status)
                raise LockLost()
            done = threading.Event()
            lost.clear()
            renewer = threading.Thread(target=_keep_lock, args=(deps.queue, job_id, done, lost), daemon=True)
            renewer.start()
            try:
                try:
                    row = document()
                    if row is None or row.status == "deleted":
                        _clear_stage(deps, document_id, name)
                        raise Stopped()
                    if automatic["on"]:
                        hold(name, status)
                    deps.documents.add(replace(row, status=status, stage=name, updated=deps.clock()))
                    if name == "index":
                        mark(name, 0)
                    work()
                    if lost.is_set():
                        raise LockLost()
                except Stopped:
                    stop()
                    return False
                except LockLost:
                    history.event("lock_lost", "lock")
                    hold(name, status)
                    raise
                except DependencyFailure as error:
                    kind = _failure_kind(name, error)
                    if not history.cause:
                        history.cause = str(error) if str(error) in CAUSES else "unavailable"
                    if kind not in _TRANSIENT or attempt + 1 == _ATTEMPTS:
                        message = "unavailable"
                        if kind == "schema":
                            message = "The model reply did not match the required format, including after one retry."
                        fail(name, "unavailable", message, kind)
                        return False
                    hold(name, status)
                    history.event("stage_retry", history.cause)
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
                finish(name)
                history.event("finished")
                log.info("%s", name)
                return True
            finally:
                history.flush()
                done.set()
                renewer.join()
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
        if not run(
            "index",
            "indexing",
            lambda: _index(document(), texts(), deps, lambda fraction: mark("index", fraction), lost.is_set),
        ):
            return

        def analyse() -> None:
            passes["n"] = run_analysis(
                document(),
                deps,
                job_id,
                children,
                on_progress=lambda fraction: mark("analysis", fraction),
                stop=lost.is_set,
            )

        if not run("analysis", "analysing", analyse):
            return
        if not run(
            "report",
            "generating_report",
            lambda: write_report(document(), deps, job_id, children, stop=lost.is_set),
        ):
            return
        if deleted():
            deps.index.replace_document(document_id, [])
            _delete_report_blob(deps, document_id)
            stop()
            return
        now = deps.clock()
        row = document()
        deps.jobs.add(complete_job(current(), now))
        if row is not None and row.status != "deleted":
            deps.documents.add(replace(row, status="completed", stage="report", updated=now))
        history.event("completed")
        log.info("completed")
    finally:
        publish()


def _index(document: Document, chunks: list[Chunk], deps: WorkerDeps, mark, stop: Callable[[], bool]) -> None:
    _require_document(deps, document.id)
    total = len(chunks)
    rows = []
    for index, chunk in enumerate(chunks):
        if stop():
            raise LockLost()
        _require_document(deps, document.id)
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
    if stop():
        raise LockLost()
    _require_document(deps, document.id)
    deps.index.replace_document(document.id, rows)
    row = deps.documents.load(document.id)
    if row is None or row.status == "deleted":
        deps.index.replace_document(document.id, [])
        raise Stopped()


def _stage_progress(deps: WorkerDeps, document_id: str, name: str) -> float | None:
    matched = [stage.measured_progress for stage in deps.jobs.stages(document_id) if stage.name == name]
    return matched[-1] if matched else None


def settle_dead_letters(source, deps: WorkerDeps) -> None:
    for job_id in source.dead_letters():
        job = deps.jobs.get(job_id)
        if job is not None and job.type != "delete" and job.status not in ("completed", "stopped"):
            _dead_letter(job, deps)
        source.complete_dead(job_id)


def _dead_letter(job: Job, deps: WorkerDeps) -> None:
    now = deps.clock()
    row = deps.documents.load(job.document_id)
    kind = row.stage if row is not None else "dead_letter"
    if row is not None:
        deps.jobs.save_stage(Stage(row.id, row.stage, "failed", _stage_progress(deps, row.id, row.stage), now, now))
        if row.status != "deleted":
            deps.documents.add(replace(row, status="failed", stage=row.stage, updated=now))
    deps.jobs.add(fail_job(job, "dead_letter", "dead-lettered", now))
    record(deps.jobs, job.id, now, kind, "failed", "dead_letter")
    _failure_line(job, kind, "dead_letter")
    _logger(job).info("dead-lettered")


def _failure_kind(stage: str, error: DependencyFailure) -> str:
    kind = str(error)
    if kind in _DEPENDENCY_KINDS:
        return kind
    return stage


def _failure_line(job: Job, kind: str, signal: str = "job_failed") -> None:
    _logger(job).info(
        "%s",
        json.dumps(
            {
                "trace_id": job.trace_id,
                "job_id": job.id,
                "kind": kind,
                "status": "failed",
                "signal": signal,
            },
            ensure_ascii=False,
        ),
    )


def _logger(job: Job) -> logging.LoggerAdapter:
    return logging.LoggerAdapter(logger, {"job_id": job.id, "trace_id": job.trace_id})
