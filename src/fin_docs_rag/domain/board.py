from fin_docs_rag.domain.records import Document, Job, Stage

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


def document_view(
    document: Document,
    job_rows: list[Job],
    stage_rows: list[Stage],
    fields: dict | None,
    report: dict | None,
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
    error = _error(document, job_rows)
    if error:
        body["error"] = error
    if fields is not None:
        body["fields"] = fields
    if report is not None:
        body["report"] = report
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


def _error(document: Document, job_rows: list[Job]) -> str:
    if document.status != "failed":
        return ""
    failed = [job for job in job_rows if job.status == "failed" and job.error_message]
    if not failed:
        return ""
    latest = max(failed, key=lambda job: job.updated)
    return latest.error_code or latest.error_message
