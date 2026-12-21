from datetime import datetime, timedelta

from fin_docs_rag.domain.records import Document, Job, Stage

_STALE = timedelta(minutes=15)
_IDLE = {"failed", "completed", "deleted", "stopped"}

_STATUS_COLUMN = {
    "uploaded": "Uploaded",
    "queued": "Uploaded",
    "extracting": "Extraction",
    "indexing": "Preparation and indexing",
    "analysing": "Analysis",
    "generating_report": "Review",
    "completed": "Completed",
}
_STAGE_COLUMN = {
    "uploaded": "Uploaded",
    "queued": "Uploaded",
    "intake": "Extraction",
    "parse": "Extraction",
    "extraction_assist": "Extraction",
    "index": "Preparation and indexing",
    "analysis": "Analysis",
    "report": "Review",
}


def board_column(status: str, stage: str) -> str:
    if status == "completed":
        return "Completed"
    if status in {"failed", "queued"}:
        return _STAGE_COLUMN.get(stage, "Uploaded")
    return _STATUS_COLUMN.get(status, _STAGE_COLUMN.get(stage, "Uploaded"))


def stale_running(
    document: Document,
    job: Job | None,
    stage_rows: list[Stage],
    now: datetime,
) -> bool:
    if job is None or job.status != "running" or document.status in _IDLE:
        return False
    updated = document.updated
    if stage_rows:
        updated = max(updated, max(stage.updated for stage in stage_rows))
    return now - updated >= _STALE


def system_retrying(document: Document, stage_rows: list[Stage]) -> bool:
    if document.status in {"failed", "completed", "deleted", "stopped"}:
        return False
    matched = [stage for stage in stage_rows if stage.name == document.stage]
    if not matched:
        return False
    latest = max(matched, key=lambda stage: stage.updated)
    return latest.status == "retrying"


def document_view(
    document: Document,
    stage_rows: list[Stage],
    fields: dict | None,
    report: tuple[int, dict] | None,
) -> dict:
    column = board_column(document.status, document.stage)
    body = {
        "id": document.id,
        "owner": document.owner,
        "name": document.name,
        "type": document.type,
        "size": document.size,
        "predefined": document.predefined,
        "status": document.status,
        "stage": document.stage,
        "column": column,
        "operation": column,
        "started": document.created.isoformat(),
        "updated": document.updated.isoformat(),
        "history": [
            {"name": stage.name, "status": stage.status, "updated": stage.updated.isoformat()}
            for stage in sorted(stage_rows, key=lambda item: item.updated)
        ],
    }
    progress = _progress(document, stage_rows)
    if progress is not None:
        body["progress"] = progress
    if system_retrying(document, stage_rows):
        body["retrying"] = True
    if fields is not None:
        body["fields"] = fields
    if report is not None:
        body["report_version"], body["report"] = report
    return body


def _progress(document: Document, stage_rows: list[Stage]) -> float | None:
    current = _number(stage_rows, document.stage)
    if current is not None:
        return current
    if document.stage != "extraction_assist":
        return None
    return _number(stage_rows, "parse")


def _number(stage_rows: list[Stage], name: str) -> float | None:
    matched = [
        stage.measured_progress
        for stage in stage_rows
        if stage.name == name and stage.measured_progress is not None
    ]
    if not matched:
        return None
    return matched[-1]


def failure_view(document: Document, job: Job | None, cause: str, can_retry: bool) -> dict:
    code = job.error_code if job else ""
    message = job.error_message if job else ""
    reason = "unknown"
    if message in {
        "The PDF has no text layer, so it could not be read.",
        "Extraction stopped because the PDF produced no text.",
    } or cause == "no_text":
        reason = "no_text"
    elif message == "The job stopped updating." or cause == "stale":
        reason = "stale"
    elif cause == "enqueue" or (code == "unavailable" and document.stage in {"uploaded", "queued"}):
        reason = "enqueue"
    elif code == "rejected" or cause in {"schema", "validation"} or message.startswith("The model reply did not match"):
        reason = "validation"
    elif code in {"unavailable", "unexpected", "dead_letter"}:
        reason = code
    action = "replace" if reason == "no_text" else "retry" if can_retry else "details"
    return {"reason": reason, "action": action}
