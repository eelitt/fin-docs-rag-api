import json

from fin_docs_rag.domain.models import GROUNDING_VERSION, REPORT_FIELDS
from fin_docs_rag.domain.records import Analysis, Document, Report, RoleCall
from fin_docs_rag.domain.scope import document_scope
from fin_docs_rag.domain.verify import checked_report, kept_sentences, stated_quotes, walk_leaves
from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.steps.grade import grade

EXTRA_SEARCHES = 2
_EMPTY_TRIES = 3
_QUERY = "costs risks scenarios ongoing charge entry cost exit cost transaction cost performance fee risk indicator holding period"
_GAP_TERMS = {
    "product_name": "tuote product",
    "manufacturer": "valmistaja manufacturer",
    "isin": "ISIN",
    "kid_date": "avaimetietoasiakirja",
    "share_class": "osuuslaji",
    "benchmark": "vertailuindeksi",
    "intended_investor": "sijoittajatyyppi",
    "depositary": "säilytysyhteisö",
    "investor_compensation": "sijoittajien korvausrahasto",
    "minimum_return": "vähimmäistuotto",
    "sri": "riski-indikaattori",
    "holding_period": "suositeltu sijoitusaika",
    "ongoing_charge": "hallinnolliset maksut",
    "entry_cost": "osallistumiskulut",
    "exit_cost": "irtautumiskulut",
    "transaction_cost": "liiketoimikulut",
    "performance_fee": "tulosperusteiset palkkiot",
}


def _halt(stop) -> None:
    if stop is not None and stop():
        from fin_docs_rag.worker import LockLost

        raise LockLost()


def run_analysis(document: Document, deps, job_id: str, children: list[dict], on_progress=None, stop=None) -> int:
    version = _next_version(deps, document.id)
    passes = 0
    beats = 0
    ceiling = (1 + EXTRA_SEARCHES) * 3
    dropped: list[dict] = []
    held: list = []
    stored = None
    rejected: list[dict] = []
    empty = 0

    def noted(*args) -> None:
        nonlocal beats
        _wrote(*args)
        beats += 1
        if on_progress is not None:
            on_progress(beats / ceiling)

    while passes < 1 + EXTRA_SEARCHES:
        query = _QUERY if stored is None else _gap_query(stored)
        history = getattr(deps, "history", None)
        if history:
            history.number = passes + 1
        fresh, call = _research(document, deps, query)
        _halt(stop)
        embed_call = deps.embedder.last_call
        if history and fresh:
            history.event("evidence", count=len(fresh))
        if not fresh and stored is None:
            if history:
                history.event("no_evidence", "empty_search")
            empty += 1
            if embed_call is not None:
                _wrote(deps, job_id, children, "embed", embed_call.prompt_id, embed_call, [], empty)
            if history:
                history.flush()
            if empty == _EMPTY_TRIES:
                if history:
                    history.cause = "empty_search"
                raise DependencyFailure("search")
            deps.sleep(1)
            continue
        passes += 1
        if embed_call is not None:
            _wrote(deps, job_id, children, "embed", embed_call.prompt_id, embed_call, [], passes)
        if call is not None:
            noted(deps, job_id, children, "research", call.prompt_id, call, [chunk.id for chunk in fresh], passes)
        if not fresh:
            break
        chunks = _union(held, fresh)
        held = chunks
        calls = []

        def once(found, prior):
            if calls:
                raise ValueError("Analysis called the model twice in one pass.")
            calls.append(True)
            return _analyse(found, deps, prior)

        data, call = once(chunks, rejected)
        _halt(stop)
        noted(deps, job_id, children, "analysis", call.prompt_id, call, _claim_ids(data), passes)
        if history:
            history.role = "validation"
        stored, rejected = checked_report(data, chunks)
        if history:
            history.event("validated", dropped=len(rejected))
        dropped = dropped + rejected
        if getattr(deps, "capture_scorer", False):
            deps.jobs.save_scorer(job_id, {"analysis": data, "dropped": dropped})
        deps.jobs.save_analysis(Analysis(document.id, version, "checked", {**stored, "_grounding_version": GROUNDING_VERSION}, deps.clock(), job_id))
        evidence = _stated_ids(data, stored)
        if not _gaps(stored) or passes == 1 + EXTRA_SEARCHES:
            noted(deps, job_id, children, "check", "", None, evidence, passes)
            break
        _halt(stop)
        data = deps.chat.complete("check_v1", {"fields": _states(stored)})
        _halt(stop)
        call = deps.chat.last_call
        if call is None:
            raise DependencyFailure("check")
        noted(deps, job_id, children, "check", call.prompt_id, call, evidence, passes)
        if history and data.get("search"):
            history.event("more_evidence")
        if not data.get("search"):
            break
    return passes


def write_report(document: Document, deps, job_id: str, children: list[dict], stop=None) -> None:
    analysis = _latest(deps, document.id)
    quotes = stated_quotes(analysis.structured_result)
    data = deps.chat.complete("report_v1", {"quotes": quotes})
    _halt(stop)
    call = deps.chat.last_call
    if call is None:
        raise DependencyFailure("report")
    from fin_docs_rag.worker import Stopped, _delete_blob

    row = deps.documents.load(document.id)
    if row is None or row.status == "deleted":
        raise Stopped()
    sentences = data.get("sentences")
    if not isinstance(sentences, list) or any(not isinstance(item, str) for item in sentences):
        raise ValueError("The model did not return a list of sentences.")
    kept = kept_sentences(sentences, quotes)
    fields = dict(analysis.structured_result)
    grounding_version = fields.pop("_grounding_version", None)
    body = {"fields": fields, "summary": kept}
    if grounding_version == GROUNDING_VERSION:
        body["grounding_version"] = grounding_version
    location = f"reports/{document.id}/{analysis.version}.json"
    deps.blobs.put(location, json.dumps(body).encode())
    row = deps.documents.load(document.id)
    if row is None or row.status == "deleted":
        _delete_blob(deps.blobs, location)
        raise Stopped()
    deps.jobs.save_report(Report(document.id, analysis.version, location, analysis.version, deps.clock()))
    row = deps.documents.load(document.id)
    if row is None or row.status == "deleted":
        _delete_blob(deps.blobs, location)
        raise Stopped()
    _wrote(deps, job_id, children, "report", call.prompt_id, call, [], None)


def _gap_query(stored: dict) -> str:
    missing = {path.split(".")[0] for path, cell in walk_leaves(stored) if cell.get("state") != "stated"}
    words = [_GAP_TERMS[name] for name in REPORT_FIELDS if name in missing]
    if "performance_scenarios" in missing:
        words.append("tuottoskenaariot")
    return " ".join(words) or _QUERY


def _union(prior, fresh):
    seen = {chunk.id for chunk in prior}
    return list(prior) + [chunk for chunk in fresh if chunk.id not in seen]


def _research(document: Document, deps, query: str | None = None):
    query = _QUERY if query is None else query
    vector = deps.embedder.embed(query)
    if getattr(deps, "history", None):
        deps.history.role = "search"
    try:
        chunks = deps.search.hybrid(
            query,
            vector,
            None,
            [document.id],
            document_scope(document.owner, document.id),
        )
    except DependencyFailure:
        raise
    except Exception as error:
        raise DependencyFailure("search") from error
    if not chunks:
        return [], None
    return grade(query, [], chunks, deps.chat)


def _analyse(chunks, deps, rejected: list[dict] | None = None):
    payload = {
        "fields": list(REPORT_FIELDS),
        "chunks": [{"id": chunk.id, "text": chunk.text} for chunk in chunks],
    }
    prior = [
        {"field": claim["field"], "quote": claim["quote"], "reason": claim["reason"]}
        for claim in rejected or []
        if claim.get("field") and claim.get("quote") and claim.get("reason")
    ]
    if prior:
        payload["rejected"] = prior
    data = deps.chat.complete("analysis_v1", payload)
    call = deps.chat.last_call
    if call is None:
        raise DependencyFailure("analysis")
    if not isinstance(data.get("fields"), list):
        raise ValueError("The model did not return a list of fields.")
    return data, call


def _next_version(deps, document_id: str) -> int:
    rows = deps.jobs.analyses(document_id)
    if not rows:
        return 1
    return max(row.version for row in rows) + 1


def _latest(deps, document_id: str) -> Analysis:
    rows = deps.jobs.analyses(document_id)
    if not rows:
        raise ValueError("The report stopped because there is no checked analysis.")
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
    deps.jobs.save_role(
        job_id,
        RoleCall(
            role,
            prompt_id,
            tokens,
            tuple(evidence) if getattr(deps, "capture_scorer", False) else (),
            "ok",
            latency,
            pass_number,
            "" if call is None else call.deployment,
            "" if call is None else call.model_version,
            0 if call is None else call.input_tokens,
            0 if call is None else call.output_tokens,
        ),
    )
    if getattr(deps, "history", None):
        deps.history.pending.pop(role, None)
    child = {
        "role": role,
        "prompt_id": prompt_id,
        "latency_ms": latency,
        "tokens": tokens,
        "evidence_count": len(evidence),
    }
    if pass_number is not None:
        child["pass"] = pass_number
    if getattr(deps, "capture_scorer", False):
        child["evidence_ids"] = list(evidence)
    children.append(child)
