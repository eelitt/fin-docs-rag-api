from datetime import datetime

from fin_docs_rag.domain.records import Job
from fin_docs_rag.domain.verify import walk_leaves
from fin_docs_rag.ports import DocumentStore, EvalLog, JobStore, ModelCall, UserStore
from fin_docs_rag.trace import cost_usd

_CODE_WORDS = frozenset({"rejected", "unavailable", "unexpected", "dead-lettered", "dead_letter"})
_FALLBACKS = {
    "rejected": "The {stage} stage rejected the model output. The exact check was not saved.",
    "unavailable": "The {stage} stage stopped because a service it needs did not respond.",
    "unexpected": "The {stage} stage stopped unexpectedly.",
    "dead_letter": "The job was dead-lettered before it finished.",
    "dead-lettered": "The job was dead-lettered before it finished.",
}


def overview(
    documents: DocumentStore | None,
    jobs: JobStore | None,
    eval_log: EvalLog | None,
    users: UserStore | None = None,
) -> dict:
    failures = [] if jobs is None else [_named(job, documents, users) for job in jobs.failed(20)]
    recent = [] if jobs is None else [_named(job, documents, users) for job in jobs.recent(40)]
    asks = [] if eval_log is None else [_ask_view(row, users) for row in eval_log.asks(40)]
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


def job_detail(
    job: Job,
    documents: DocumentStore | None,
    jobs: JobStore,
    users: UserStore | None = None,
) -> dict:
    matched = [row for row in jobs.analyses(job.document_id) if row.job_id == job.id]
    latest = max(matched, key=lambda row: row.version) if matched else None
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
        "actor": _who("" if found is None else found.owner, users),
        "cost_usd": _job_cost(roles),
        "stages": [_stage_view(stage_row) for stage_row in jobs.stages(job.document_id)],
        "roles": [_role_view(call) for call in roles],
        "scorer": jobs.scorer(job.id),
        "fields": fields,
    }


def run_view(row: dict) -> dict:
    body = _run_summary(row)
    body["report"] = row["report"]
    return body


def _named(job: Job, documents: DocumentStore | None, users: UserStore | None) -> dict:
    found = None if documents is None else documents.load(job.document_id)
    stage = "" if found is None else found.stage
    body = _job_view(job, stage)
    body["name"] = job.document_id if found is None else found.name
    body["actor"] = _who("" if found is None else found.owner, users)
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
        "deployment": call.deployment,
        "model_version": call.model_version,
        "input_tokens": call.input_tokens,
        "output_tokens": call.output_tokens,
        "cost_usd": _role_cost(call),
    }


def _ask_view(row: dict, users: UserStore | None) -> dict:
    trace = row["trace"]
    children = []
    for child in trace.get("children") or []:
        children.append(
            {
                "name": child.get("name") or child.get("role"),
                "prompt_id": child.get("prompt_id") or child.get("prompt_version") or "",
                "deployment": child.get("deployment") or "",
                "model_version": child.get("model_version") or "",
                "latency_ms": child.get("latency_ms"),
                "input_tokens": child.get("input_tokens"),
                "output_tokens": child.get("output_tokens"),
                "tokens": child.get("tokens"),
            }
        )
    return {
        "id": row["id"],
        "time": _stamp(row["time"]),
        "actor": _who(trace.get("actor") or "", users),
        "request_id": trace.get("request_id") or "",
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


def _who(subject: str, users: UserStore | None) -> str:
    if subject == "" or subject == "public":
        return "public"
    found = None if users is None else users.get(subject)
    if found is None:
        return subject
    return found.email


def _role_cost(call) -> float | None:
    if not call.input_tokens and not call.output_tokens:
        return None
    priced = ModelCall(
        call.prompt_version,
        call.deployment,
        call.model_version,
        call.latency_ms,
        call.input_tokens,
        call.output_tokens,
    )
    name = "embed" if call.role == "embed" else "chat"
    return cost_usd([(name, priced)])


def _job_cost(roles) -> float | None:
    amounts = [amount for amount in (_role_cost(call) for call in roles) if amount is not None]
    if not amounts:
        return None
    return sum(amounts)


def _stamp(value) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)
