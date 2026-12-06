import json

from fin_docs_rag.domain.models import REPORT_FIELDS
from fin_docs_rag.domain.records import Analysis, Document, Report, RoleCall
from fin_docs_rag.domain.scope import document_scope
from fin_docs_rag.domain.verify import checked_report, kept_sentences, stated_quotes, walk_leaves
from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.steps.grade import grade

EXTRA_SEARCHES = 2
_QUERY = "costs risks scenarios ongoing charge entry cost exit cost transaction cost performance fee risk indicator holding period"


def run_analysis(document: Document, deps, job_id: str, children: list[dict]) -> int:
    version = _next_version(deps, document.id)
    passes = 0
    dropped: list[dict] = []
    while passes < 1 + EXTRA_SEARCHES:
        passes += 1
        chunks, call = _research(document, deps)
        _wrote(deps, job_id, children, "research", call.prompt_id, call, [chunk.id for chunk in chunks], passes)
        calls = []

        def once(found):
            if calls:
                raise ValueError("analysis")
            calls.append(True)
            return _analyse(found, deps)

        data, call = once(chunks)
        _wrote(deps, job_id, children, "analysis", call.prompt_id, call, _claim_ids(data), passes)
        stored, rejected = checked_report(data, chunks)
        dropped = dropped + rejected
        deps.jobs.save_scorer(job_id, {"analysis": data, "dropped": dropped})
        deps.jobs.save_analysis(Analysis(document.id, version, "checked", stored, deps.clock()))
        evidence = _stated_ids(data, stored)
        if not _gaps(stored) or passes == 1 + EXTRA_SEARCHES:
            _wrote(deps, job_id, children, "check", "", None, evidence, passes)
            break
        data = deps.chat.complete("check_v1", {"fields": _states(stored)})
        call = deps.chat.last_call
        if call is None:
            raise DependencyFailure("check")
        _wrote(deps, job_id, children, "check", call.prompt_id, call, evidence, passes)
        if not data.get("search"):
            break
    return passes


def write_report(document: Document, deps, job_id: str, children: list[dict]) -> None:
    analysis = _latest(deps, document.id)
    quotes = stated_quotes(analysis.structured_result)
    data = deps.chat.complete("report_v1", {"quotes": quotes})
    call = deps.chat.last_call
    if call is None:
        raise DependencyFailure("report")
    sentences = data.get("sentences")
    if not isinstance(sentences, list) or any(not isinstance(item, str) for item in sentences):
        raise ValueError("report")
    kept = kept_sentences(sentences, quotes)
    body = {"fields": analysis.structured_result, "summary": kept}
    location = f"reports/{document.id}/{analysis.version}.json"
    deps.blobs.put(location, json.dumps(body).encode())
    deps.jobs.save_report(Report(document.id, analysis.version, location, analysis.version, deps.clock()))
    _wrote(deps, job_id, children, "report", call.prompt_id, call, [], None)


def _research(document: Document, deps):
    vector = deps.embedder.embed(_QUERY)
    try:
        chunks = deps.search.hybrid(
            _QUERY,
            vector,
            None,
            [document.id],
            document_scope(document.owner, document.id),
        )
    except DependencyFailure:
        raise
    except Exception as error:
        raise DependencyFailure("search") from error
    return grade(_QUERY, [], chunks, deps.chat)


def _analyse(chunks, deps):
    data = deps.chat.complete(
        "analysis_v1",
        {
            "fields": list(REPORT_FIELDS),
            "chunks": [{"id": chunk.id, "text": chunk.text} for chunk in chunks],
        },
    )
    call = deps.chat.last_call
    if call is None:
        raise DependencyFailure("analysis")
    if not isinstance(data.get("fields"), list):
        raise ValueError("analysis")
    return data, call


def _next_version(deps, document_id: str) -> int:
    rows = deps.jobs.analyses(document_id)
    if not rows:
        return 1
    return max(row.version for row in rows) + 1


def _latest(deps, document_id: str) -> Analysis:
    rows = deps.jobs.analyses(document_id)
    if not rows:
        raise ValueError("report")
    return max(rows, key=lambda row: row.version)


def _states(stored: dict) -> list[dict]:
    return [{"field": path, "state": cell["state"]} for path, cell in walk_leaves(stored)]


def _gaps(stored: dict) -> bool:
    return any(cell["state"] != "stated" for _path, cell in walk_leaves(stored))


def _claim_ids(data: dict) -> list[str]:
    found = []
    for claim in data.get("fields") or []:
        if isinstance(claim.get("chunk_id"), str) and claim["chunk_id"]:
            found.append(claim["chunk_id"])
    for horizon in data.get("performance_scenarios") or []:
        found.extend(_leaf_ids(horizon))
    return found


def _leaf_ids(value) -> list[str]:
    if isinstance(value, dict) and "chunk_id" in value and "status" in value:
        chunk_id = value.get("chunk_id")
        return [chunk_id] if isinstance(chunk_id, str) and chunk_id else []
    if isinstance(value, dict):
        found = []
        for child in value.values():
            found.extend(_leaf_ids(child))
        return found
    return []


def _stated_ids(data: dict, stored: dict) -> list[str]:
    stated = {path for path, cell in walk_leaves(stored) if cell.get("state") == "stated"}
    found = []
    for claim in data.get("fields") or []:
        chunk_id = claim.get("chunk_id")
        if claim.get("field") in stated and isinstance(chunk_id, str) and chunk_id:
            found.append(chunk_id)
    for horizon in data.get("performance_scenarios") or []:
        year = str(horizon.get("year"))
        found.extend(_stated_horizon(horizon, f"performance_scenarios.{year}", stated))
    return found


def _stated_horizon(value, prefix: str, stated: set[str]) -> list[str]:
    if isinstance(value, dict) and "status" in value and "chunk_id" in value:
        chunk_id = value.get("chunk_id")
        if prefix in stated and isinstance(chunk_id, str) and chunk_id:
            return [chunk_id]
        return []
    if not isinstance(value, dict):
        return []
    found = []
    for key, child in value.items():
        if key == "year":
            continue
        found.extend(_stated_horizon(child, f"{prefix}.{key}", stated))
    return found


def _wrote(deps, job_id, children, role, prompt_id, call, evidence, pass_number) -> None:
    tokens = 0 if call is None else call.input_tokens + call.output_tokens
    latency = 0 if call is None else call.latency_ms
    deps.jobs.save_role(job_id, RoleCall(role, prompt_id, tokens, tuple(evidence), "ok"))
    child = {
        "role": role,
        "prompt_id": prompt_id,
        "latency_ms": latency,
        "tokens": tokens,
        "evidence_ids": list(evidence),
    }
    if pass_number is not None:
        child["pass"] = pass_number
    children.append(child)
