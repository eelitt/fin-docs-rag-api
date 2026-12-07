from dataclasses import replace
from datetime import datetime

from fin_docs_rag.domain.records import Document, Job, Stage

_RUNNABLE = {"queued", "failed"}


def claim_job(job: Job, worker_id: str, now: datetime, redelivered: bool = False) -> Job | None:
    fresh = not job.owner and job.status in _RUNNABLE
    resumed = redelivered and job.status == "running"
    if not fresh and not resumed:
        return None
    retry_count = job.retry_count + 1 if job.status == "failed" or resumed else job.retry_count
    return replace(job, owner=worker_id, status="running", retry_count=retry_count, updated=now)


def complete_job(job: Job, now: datetime) -> Job:
    return replace(job, owner="", status="completed", error_code="", error_message="", updated=now)


def fail_job(job: Job, code: str, message: str, now: datetime) -> Job:
    return replace(job, owner="", status="failed", error_code=code, error_message=message, updated=now)


def stop_job(job: Job, now: datetime) -> Job:
    return replace(job, owner="", status="stopped", updated=now)


def requeue_job(job: Job, now: datetime) -> Job | None:
    if job.status != "failed":
        return None
    return replace(job, owner="", status="queued", error_code="", error_message="", updated=now)


def mark_queued(job: Job, now: datetime) -> Job | None:
    if job.owner or job.status != "failed":
        return None
    return replace(job, status="queued", error_code="", error_message="", updated=now)


def stage_finished(stages: list[Stage], name: str) -> bool:
    return any(stage.name == name and stage.status == "finished" for stage in stages)


def intake(document: Document) -> None:
    if document.type != "pdf" or document.blob_location == "":
        raise ValueError("Intake stopped because the file is not a stored PDF.")


def extraction_assist(chunk_count: int) -> None:
    if chunk_count < 1:
        raise ValueError("Extraction stopped because the PDF produced no text.")
