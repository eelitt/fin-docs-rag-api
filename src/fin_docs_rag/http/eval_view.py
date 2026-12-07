from datetime import datetime

from fin_docs_rag.domain.records import Job
from fin_docs_rag.domain.verify import walk_leaves
from fin_docs_rag.ports import DocumentStore, EvalLog, JobStore

_CODE_WORDS = frozenset({"rejected", "unavailable", "unexpected", "dead-lettered", "dead_letter"})
_FALLBACKS = {
    "rejected": "The {stage} stage rejected the model output. The exact check was not saved.",
    "unavailable": "The {stage} stage stopped because a service it needs did not respond.",
    "unexpected": "The {stage} stage stopped unexpectedly.",
    "dead_letter": "The job was dead-lettered before it finished.",
    "dead-lettered": "The job was dead-lettered before it finished.",
}


def overview(documents: DocumentStore | None, jobs: JobStore | None, eval_log: EvalLog | None) -> dict:
    failures = [] if jobs is None else [_named(job, documents) for job in jobs.failed(20)]
    recent = [] if jobs is None else [_named(job, documents) for job in jobs.recent(40)]
    asks = [] if eval_log is None else [_ask_view(row) for row in eval_log.asks(40)]
    runs = [] if eval_log is None else [_run_summary(row) for row in eval_log.runs(40)]
    return {
        "documents": {} if documents is None else documents.status_counts(),
        "jobs": {} if jobs is None else jobs.status_counts(),
        "tokens": {} if jobs is None else jobs.token_totals(),
        "fields": {"stated": 0, "not_stated": 0, "not_extracted": 0} if jobs is None else jobs.field_states(),
        "failures": failures,
        "recent_jobs": recent,
        "asks": asks,
        "runs": runs,
    }


def job_detail(job: Job, documents: DocumentStore | None, jobs: JobStore) -> dict:
    analyses = jobs.analyses(job.document_id)
    latest = max(analyses, key=lambda row: row.version) if analyses else None
    fields = []
    if latest is not None:
        fields = [
            {
                "path": path,
                "state": cell.get("state"),
                "quote": cell.get("quote"),
                "number": cell.get("number"),
            }
            for path, cell in walk_leaves(latest.structured_result)
        ]
    found = None if documents is None else documents.load(job.document_id)
    roles = jobs.roles(job.id)
    stage = "" if found is None else found.stage
    calls = sum(1 for call in roles if call.role == "analysis")
    return {
        "job": _job_view(job, stage, calls),
        "name": job.document_id if found is None else found.name,
        "stages": [_stage_view(stage_row) for stage_row in jobs.stages(job.document_id)],
        "roles": [_role_view(call) for call in roles],
        "scorer": jobs.scorer(job.id),
        "fields": fields,
    }


def run_view(row: dict) -> dict:
    body = _run_summary(row)
    body["report"] = row["report"]
    return body


def _named(job: Job, documents: DocumentStore | None) -> dict:
    found = None if documents is None else documents.load(job.document_id)
    stage = "" if found is None else found.stage
    body = _job_view(job, stage)
    body["name"] = job.document_id if found is None else found.name
    return body


def failure_reason(job: Job, stage: str, analysis_calls: int = 0) -> str:
    if job.status != "failed":
        return ""
    message = job.error_message or ""
    code = job.error_code or ""
    if message and message not in _CODE_WORDS and message != code:
        return message
    if code == "rejected" and message in {"", "rejected"} and stage == "analysis" and analysis_calls:
        return (
            f"The analysis stage rejected the model output after analysis call {analysis_calls}. "
            "The exact check was not saved."
        )
    key = code if code in _FALLBACKS else message
    template = _FALLBACKS.get(key, "")
    if not template:
        return message
    if "{stage}" not in template:
        return template
    return template.format(stage=stage or "this")


def _job_view(job: Job, stage: str = "", analysis_calls: int = 0) -> dict:
    return {
        "id": job.id,
        "document_id": job.document_id,
        "type": job.type,
        "status": job.status,
        "retry_count": job.retry_count,
        "created": job.created.isoformat(),
        "updated": job.updated.isoformat(),
        "error_code": job.error_code,
        "error_message": job.error_message,
        "trace_id": job.trace_id,
        "reason": failure_reason(job, stage, analysis_calls),
    }


def _stage_view(stage) -> dict:
    return {
        "name": stage.name,
        "status": stage.status,
        "measured_progress": stage.measured_progress,
        "created": stage.created.isoformat(),
        "updated": stage.updated.isoformat(),
    }


def _role_view(call) -> dict:
    return {
        "role": call.role,
        "prompt_version": call.prompt_version,
        "tokens": call.tokens,
        "evidence_ids": list(call.evidence_ids),
        "status": call.status,
        "latency_ms": call.latency_ms,
        "pass_number": call.pass_number,
    }


def _ask_view(row: dict) -> dict:
    trace = row["trace"]
    children = []
    for child in trace.get("children") or []:
        children.append(
            {
                "name": child.get("name") or child.get("role"),
                "prompt_id": child.get("prompt_id") or child.get("prompt_version") or "",
                "latency_ms": child.get("latency_ms"),
                "input_tokens": child.get("input_tokens"),
                "output_tokens": child.get("output_tokens"),
                "tokens": child.get("tokens"),
            }
        )
    return {
        "id": row["id"],
        "time": _stamp(row["time"]),
        "reason": trace.get("reason"),
        "latency_ms": trace.get("latency_ms"),
        "total_tokens": trace.get("total_tokens"),
        "cost_usd": trace.get("cost_usd"),
        "route": trace.get("route"),
        "kept": trace.get("kept") or [],
        "chunk_ids": trace.get("chunk_ids") or [],
        "draft": trace.get("draft"),
        "children": children,
    }


def _run_summary(row: dict) -> dict:
    report = row["report"]
    body = {
        "id": row["id"],
        "suite": row["suite"],
        "time": _stamp(row["time"]),
        "ok": row["ok"],
        "git_sha": report.get("git_sha", ""),
        "deployment": report.get("deployment", ""),
        "model_version": report.get("model_version", ""),
    }
    if "answered_when_absent" in report:
        body["answered_when_absent"] = report["answered_when_absent"]
    if "abstained_when_present" in report:
        body["abstained_when_present"] = report["abstained_when_present"]
    miss = _first_miss(report)
    if miss:
        body["first_miss"] = miss
    return body


def _first_miss(report: dict) -> str:
    for key in ("misses", "failures"):
        rows = report.get(key) or []
        if rows and isinstance(rows[0], dict) and rows[0].get("id"):
            return str(rows[0]["id"])
    retrieval = report.get("retrieval_misses") or []
    if retrieval:
        return str(retrieval[0])
    return ""


def _stamp(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)
