from datetime import date, datetime, timedelta, timezone

from fin_docs_rag.domain.records import Job
from fin_docs_rag.domain.verify import walk_leaves
from fin_docs_rag.job_history import CAUSES
from fin_docs_rag.ports import DocumentStore, EvalLog, JobStore, ModelCall, UserStore
from fin_docs_rag.trace import cost_usd

_ASKS_KEPT = 100

_CODE_WORDS = frozenset({"rejected", "unavailable", "unexpected", "dead-lettered", "dead_letter"})
_FALLBACKS = {
    "rejected": "The {stage} stage rejected the model output. The exact check was not saved.",
    "unavailable": "The {stage} stage stopped because a service it needs did not respond.",
    "unexpected": "The {stage} stage stopped unexpectedly.",
    "dead_letter": "The job was dead-lettered before it finished.",
    "dead-lettered": "The job was dead-lettered before it finished.",
}


def activity(jobs, failures, q="", status="", stage="", offset=0, limit=5):
    if jobs is None:
        return []
    rows = jobs.activity(failures, q, status, stage, offset, limit)
    for row in rows:
        job = Job(**{key: row[key] for key in Job.__annotations__})
        row.pop("owner")
        row.update(_job_view(job, row["stage"]))
        if row["event_id"] and (failures or job.status == "failed") and row["cause"]:
            row["reason"] = _reason(row["cause"], row["reason"], row)
    return rows


def _reason(cause, fallback, details):
    reason = details.get("check_message") or details.get("check") or CAUSES.get(cause, fallback)
    attempts = int(details.get("model_attempts") or 0)
    if cause in {"schema", "rate_limit", "http", "timeout", "unavailable"} and attempts > 1:
        reason += f" The model request failed after {attempts} attempts."
    return reason or "The exact cause was not recorded."


def _metrics(jobs, kept):
    metrics = jobs.metrics() if hasattr(jobs, "metrics") else {"roles": [], "causes": []}
    for row in metrics["roles"]:
        name = "embed" if row["role"] == "embed" else "chat"
        row["cost"] = _priced(name, row["inputs"], row["outputs"])
        row["completed_cost"] = _priced(name, row["completed_in"] or 0, row["completed_out"] or 0)
    asks = {}
    for ask in kept:
        for child in (ask.get("trace") or {}).get("children") or []:
            role = child.get("name") or child.get("role") or "unknown"
            surface = ask["trace"].get("surface", "ask")
            bucket = asks.setdefault((surface, role), dict(surface=surface, role=role, calls=0, inputs=0, outputs=0, tokens=0, cost=0, missing=0))
            inputs, outputs = child.get("input_tokens") or 0, child.get("output_tokens") or 0
            bucket["calls"] += 1
            bucket["inputs"] += inputs
            bucket["outputs"] += outputs
            bucket["tokens"] += child.get("tokens") or inputs + outputs
            bucket["missing"] += int(not inputs and not outputs)
            bucket["cost"] += _priced("embed" if role == "embed" else "chat", inputs, outputs)
    metrics["ask_roles"] = list(asks.values())
    return metrics


def overview(
    documents: DocumentStore | None,
    jobs: JobStore | None,
    eval_log: EvalLog | None,
    users: UserStore | None = None,
) -> dict:
    if hasattr(jobs, "activity"):
        failures = activity(jobs, True)
        recent = activity(jobs, False, limit=25)
    else:
        failures = [] if jobs is None else [_named(job, documents, users) for job in jobs.failed(5)]
        recent = [] if jobs is None else [_named(job, documents, users) for job in jobs.recent(25)]
    _attach_models(failures, recent, jobs)
    asks = [] if eval_log is None else [_ask_view(row, users) for row in eval_log.asks(40)]
    kept = [] if eval_log is None else eval_log.asks(_ASKS_KEPT)
    runs = [] if eval_log is None else [run_summary(row) for row in eval_log.runs(40)]
    return {
        "metrics": _metrics(jobs, kept),
        "documents": {} if documents is None else documents.status_counts(),
        "jobs": {} if jobs is None else jobs.status_counts(),
        "tokens": {} if jobs is None else jobs.token_totals(),
        "fields": {"stated": 0, "not_stated": 0, "not_extracted": 0} if jobs is None else jobs.field_states(),
        "usage": _usage([] if jobs is None else jobs.usage_rows(), kept, users),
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
    events = jobs.history(job.id) if hasattr(jobs, "history") else []
    snapshot = found is not None and found.updated == job.updated and found.status == job.status
    stage = events[-1]["stage"] if events else found.stage if snapshot else ""
    calls = sum(1 for call in roles if call.role == "analysis")
    body = _job_view(job, stage, calls)
    for event in events:
        event["reason"] = _reason(event["cause"], "", event["details"]) if event["cause"] else ""
    if events and events[-1]["kind"] == "failed" and job.status == "failed":
        body["reason"] = events[-1]["reason"] or body["reason"]
    return {
        "job": body,
        "events": events,
        "name": job.document_id if found is None else found.name,
        "actor": _who("" if found is None else found.owner, users),
        "cost_usd": _job_cost(roles),
        "stages": [_stage_view(row) for row in jobs.stages(job.document_id)] if snapshot and not events else [],
        "roles": [_role_view(call) for call in roles],
        "scorer": jobs.scorer(job.id),
        "fields": fields,
    }


def run_view(row: dict) -> dict:
    body = run_summary(row)
    body["report"] = row["report"]
    return body


def _attach_models(failures: list[dict], recent: list[dict], jobs: JobStore | None) -> None:
    ids = [row["id"] for row in failures]
    ids.extend(row["id"] for row in recent if row["id"] not in ids)
    found = {} if jobs is None else jobs.models_for(ids)
    for row in failures:
        row["models"] = found.get(row["id"], [])
    for row in recent:
        row["models"] = found.get(row["id"], [])


def _usage(rows: list[dict], asks: list[dict], users: UserStore | None) -> dict:
    days: dict[date, dict] = {}
    people: dict[tuple[date, str], dict] = {}
    for row in rows:
        day = _utc_day(row.get("day"))
        if day is None:
            continue
        name = "embed" if row.get("role") == "embed" else "chat"
        _add(
            days,
            people,
            day,
            _person(row.get("subject") or ""),
            name,
            int(row.get("input_tokens") or 0),
            int(row.get("output_tokens") or 0),
            int(row.get("calls") or 0),
            "job",
        )
    for ask in asks:
        day = _utc_day(ask.get("time"))
        if day is None:
            continue
        trace = ask.get("trace") or {}
        subject = _person(trace.get("actor") or "")
        for child in trace.get("children") or []:
            name = "embed" if (child.get("name") or child.get("role")) == "embed" else "chat"
            _add(
                days,
                people,
                day,
                subject,
                name,
                int(child.get("input_tokens") or 0),
                int(child.get("output_tokens") or 0),
                1,
                "ask",
            )
    return {
        "days": [_day_view(day, days.get(day)) for day in _span(days)],
        "users": [_user_view(day, subject, bucket, users) for day, subject, bucket in _user_rows(people)],
        "asks_retained": _ASKS_KEPT,
    }


def _add(days, people, day, subject, name, inputs, outputs, calls, source) -> None:
    for bucket in (days.setdefault(day, _bucket()), people.setdefault((day, subject), _bucket())):
        tokens = inputs + outputs
        bucket["input_tokens"] += inputs
        bucket["output_tokens"] += outputs
        bucket["calls"] += calls
        bucket["cost_usd"] += _priced(name, inputs, outputs)
        bucket["embed_tokens" if name == "embed" else "chat_tokens"] += tokens
        bucket["job_tokens" if source == "job" else "ask_tokens"] += tokens


def _bucket() -> dict:
    return {
        "input_tokens": 0,
        "output_tokens": 0,
        "calls": 0,
        "job_tokens": 0,
        "ask_tokens": 0,
        "embed_tokens": 0,
        "chat_tokens": 0,
        "cost_usd": 0.0,
    }


def _span(days: dict[date, dict]) -> list[date]:
    if not days:
        return []
    start = min(days)
    end = max(days)
    found = []
    cursor = start
    while cursor <= end:
        found.append(cursor)
        cursor += timedelta(days=1)
    return found


def _day_view(day: date, bucket: dict | None) -> dict:
    body = _bucket() if bucket is None else bucket
    return {
        "day": day.isoformat(),
        "input_tokens": body["input_tokens"],
        "output_tokens": body["output_tokens"],
        "tokens": body["input_tokens"] + body["output_tokens"],
        "cost_usd": body["cost_usd"],
        "calls": body["calls"],
        "job_tokens": body["job_tokens"],
        "ask_tokens": body["ask_tokens"],
        "embed_tokens": body["embed_tokens"],
        "chat_tokens": body["chat_tokens"],
    }


def _user_rows(people: dict[tuple[date, str], dict]) -> list[tuple[date, str, dict]]:
    ordered = sorted(people, key=lambda key: (key[0].isoformat(), key[1]))
    return [(day, subject, people[(day, subject)]) for day, subject in ordered]


def _user_view(day: date, subject: str, bucket: dict, users: UserStore | None) -> dict:
    return {
        "day": day.isoformat(),
        "actor": _who(subject, users),
        "tokens": bucket["input_tokens"] + bucket["output_tokens"],
        "input_tokens": bucket["input_tokens"],
        "output_tokens": bucket["output_tokens"],
        "cost_usd": bucket["cost_usd"],
        "job_tokens": bucket["job_tokens"],
        "ask_tokens": bucket["ask_tokens"],
    }


def _person(subject: str) -> str:
    if subject == "" or subject == "public":
        return "public"
    return subject


def _priced(name: str, inputs: int, outputs: int) -> float:
    if not inputs and not outputs:
        return 0.0
    return cost_usd([(name, ModelCall(name, "", "", 0, inputs, outputs))])


def _utc_day(value) -> date | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).date()
    if isinstance(value, date):
        return value
    text = str(value)
    if "T" in text or " " in text:
        return _utc_day(datetime.fromisoformat(text.replace("Z", "+00:00")))
    return date.fromisoformat(text[:10])


def _named(job: Job, documents: DocumentStore | None, users: UserStore | None) -> dict:
    found = None if documents is None else documents.load(job.document_id)
    stage = found.stage if found and found.updated == job.updated and found.status == job.status else ""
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
    if code in {"dead_letter", "dead-lettered"}:
        return _FALLBACKS[code]
    if not stage and code in _FALLBACKS:
        return "The job failed. The exact stage and cause were not recorded."
    if code == "rejected" and stage not in {"analysis","report"}:
        return f"The {stage} stage rejected the document. The exact check was not saved."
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
        "stage": stage,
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
        "surface": trace.get("surface", "ask"),
        "http_status": trace.get("http_status"),
        "source": trace.get("source"),
        "retrieved_count": trace.get("retrieved_count"),
        "kept_count": trace.get("kept_count"),
        "retrieval_attempts": trace.get("retrieval_attempts"),
        "retrieval_ms": trace.get("retrieval_ms"),
        "rewritten": trace.get("rewritten"),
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


def run_summary(row: dict) -> dict:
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
