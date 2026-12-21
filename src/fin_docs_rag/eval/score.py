from fin_docs_rag.domain.calculate import cited, format_number
from fin_docs_rag.domain.models import ADVICE_REFUSED, UNGROUNDED, Answer, cell_from_dict
from fin_docs_rag.domain.verify import figures_in, same_number

PATHS = ("sheet", "retrieve", "refuse")
OUTCOMES = ("number", "source", "reason")


def observed_path(answer: Answer) -> str:
    names = [child["name"] for child in answer.trace["children"]]
    searched = "embed" in names
    if answer.reason == ADVICE_REFUSED and not searched:
        return "refuse"
    if not searched and "grade" not in names and "answer" not in names:
        return "sheet"
    return "retrieve"


def check_item(item: dict, answer: Answer, sheet: dict) -> list[str]:
    errors: list[str] = []
    path = observed_path(answer)
    if path != item["path"]:
        errors.append(f"path is {path}, label is {item['path']}")
    if item["path"] == "refuse" and _has_body(answer):
        errors.append("refusal returned an answer body")
    errors.extend(_outcome(item, answer))
    errors.extend(_faithful(item, answer, sheet))
    return errors


def retrieval_hit(item: dict, answer: Answer, k: int) -> bool | None:
    chunk_id = item.get("chunk_id")
    if not chunk_id:
        return None
    return chunk_id in answer.trace["chunk_ids"][:k]


def summarize(items: list[dict], answers: list[Answer], sheet: dict, k: int, version: str) -> dict:
    failures = []
    hits = 0
    named = 0
    misses = []
    pin_ranks = []
    routing_failures = []
    retrieval_failures = []
    grading_failures = []
    answering_failures = []
    retrieval_items = 0
    grading_items = 0
    by_path = {path: {"items": 0, "passed": 0} for path in PATHS}
    for item, answer in zip(items, answers, strict=True):
        _add(routing_failures, item["id"], _routing(item, answer))
        missed_pin = False
        if item["path"] == "retrieve":
            retrieval_items += 1
            retrieval_errors = _retrieval(item, answer, k)
            _add(retrieval_failures, item["id"], retrieval_errors)
            missed_pin = bool(item.get("chunk_id")) and bool(retrieval_errors)
            if _grading_item(item) and not missed_pin:
                grading_items += 1
                _add(grading_failures, item["id"], _grading(item, answer))
        if missed_pin:
            answer_errors = []
        else:
            answer_errors = _answering(item, answer, sheet)
        _add(answering_failures, item["id"], answer_errors)
        errors = check_item(item, answer, sheet)
        if errors:
            failures.append({"id": item["id"], "errors": errors})
        else:
            by_path[item["path"]]["passed"] += 1
        by_path[item["path"]]["items"] += 1
        hit = retrieval_hit(item, answer, k)
        if hit is not None:
            named += 1
            hits += int(hit)
            if not hit:
                misses.append(item["id"])
            pin_ranks.append({"id": item["id"], "rank": _pin_rank(item["chunk_id"], answer)})
    phases = {
        "routing": _phase(len(items), routing_failures),
        "retrieval": _phase(retrieval_items, retrieval_failures),
        "grading": _phase(grading_items, grading_failures),
        "answering": _phase(len(items), answering_failures),
    }
    rate = None if named == 0 else hits / named
    return {
        "ok": not any(phase["failures"] for phase in phases.values()),
        "eval_set_version": version,
        "k": k,
        "items": len(items),
        "by_path": by_path,
        "phases": phases,
        "hit_rate_at_k": rate,
        "pin_ranks": pin_ranks,
        "hits": hits,
        "hit_items": named,
        "retrieval_misses": misses,
        "failures": failures,
    }


def _outcome(item: dict, answer: Answer) -> list[str]:
    kind = item["outcome"]["kind"]
    value = item["outcome"]["value"]
    if kind == "reason":
        errors = []
        if answer.reason != value:
            errors.append("reason does not match")
        if item["path"] != "refuse" and _has_body(answer):
            errors.append("abstention returned an answer body")
        return errors
    if _has_body(answer) is False:
        if answer.reason == UNGROUNDED:
            return [_quote_drop(answer)]
        return ["outcome missing an answer body"]
    if kind == "number":
        if not _number_matches(answer.answer or "", float(value)):
            return ["number does not match"]
        return []
    if value not in {citation.source_id for citation in answer.citations}:
        return ["source was not cited"]
    return []


def _faithful(item: dict, answer: Answer, sheet: dict) -> list[str]:
    if item["path"] == "sheet":
        stored = _stored(item, sheet)
        got = sorted((citation.source_id, citation.quote) for citation in answer.citations)
        if stored is None or got != stored:
            return ["citation is not the stored cell"]
        return []
    if item["path"] != "retrieve" or not answer.citations:
        return []
    retrieved = {chunk_id.split(":", 1)[0] for chunk_id in answer.trace["chunk_ids"]}
    if any(citation.source_id not in retrieved for citation in answer.citations):
        return ["citation source was not retrieved this turn"]
    return []


def _stored(item: dict, sheet: dict) -> list[tuple[str, str]] | None:
    rows = {row["isin"]: row for row in sheet["funds"]}
    pairs: list[tuple[str, str]] = []
    for isin in item["instrument_ids"]:
        row = rows.get(isin)
        if row is None or item["field"] not in row:
            return None
        for citation in cited(cell_from_dict(row[item["field"]])):
            pairs.append((citation.source_id, citation.quote))
    return sorted(pairs)


def _number_matches(prose: str, expected: float) -> bool:
    token = format_number(expected)
    if token.startswith("-"):
        return token in prose
    return any(same_number(figure, expected) for figure in figures_in(prose))


def _phase(items: int, failures: list[dict]) -> dict:
    return {"passed": items - len(failures), "items": items, "failures": failures}


def _add(failures: list[dict], item_id: str, errors: list[str]) -> None:
    if errors:
        failures.append({"id": item_id, "errors": errors})


def _routing(item: dict, answer: Answer) -> list[str]:
    expected = (item.get("fake") or {}).get("route")
    got = answer.trace.get("route")
    if not isinstance(expected, dict) or not isinstance(got, dict):
        return ["route was not recorded"]
    errors = []
    if got.get("intent") != expected.get("intent"):
        errors.append(_miss("intent", got.get("intent"), expected.get("intent")))
    if got.get("comparison_field") != expected.get("comparison_field"):
        errors.append(_miss("comparison_field", got.get("comparison_field"), expected.get("comparison_field")))
    if expected.get("intent") == "advice" and got.get("advice_confidence") != expected.get("advice_confidence"):
        errors.append(_miss("advice_confidence", got.get("advice_confidence"), expected.get("advice_confidence")))
    return errors


def _miss(name: str, got, expected) -> str:
    return f"{name} is {got!r}, expected {expected!r}"


def _pin_rank(chunk_id: str, answer: Answer):
    ids = list(answer.trace.get("chunk_ids") or [])
    if chunk_id not in ids:
        return "absent"
    return ids.index(chunk_id) + 1


def _retrieval(item: dict, answer: Answer, k: int) -> list[str]:
    ids = list(answer.trace.get("chunk_ids") or [])
    shown = ids[:k]
    chunk_id = item.get("chunk_id")
    if not chunk_id:
        if any(child.get("name") == "embed" for child in answer.trace.get("children") or []):
            return []
        return ["search did not run"]
    if chunk_id in shown:
        return []
    listed = ", ".join(shown)
    if chunk_id in ids:
        return [f"rank {ids.index(chunk_id) + 1}: {listed}"]
    return [f"absent: {listed}"]


def _grading_item(item: dict) -> bool:
    if item.get("chunk_id"):
        return True
    return (item.get("fake") or {}).get("relevant") == []


def _grading(item: dict, answer: Answer) -> list[str]:
    kept = list(answer.trace.get("kept") or [])
    chunk_id = item.get("chunk_id")
    if chunk_id:
        if chunk_id not in kept:
            return ["pinned chunk was graded out"]
        return []
    if kept:
        return ["absence item kept a chunk"]
    return []


def _answering(item: dict, answer: Answer, sheet: dict) -> list[str]:
    errors = []
    if item["path"] == "refuse" and _has_body(answer):
        errors.append("refusal returned an answer body")
    errors.extend(_outcome(item, answer))
    errors.extend(_faithful(item, answer, sheet))
    return errors


_QUOTE_DROPS = {
    "quote longer than 400", "quote not in the chunk", "figure not in the quote",
    "field or unit not established", "period not established", "fund not established",
    "document date not established", "currency not established", "conflicting values",
    "multiple fields require separately verified evidence", "excerpt context not established",
    "excerpt exceeds evidence limits",
}


def _quote_drop(answer: Answer) -> str:
    drop = (answer.trace.get("draft") or {}).get("drop")
    if drop in _QUOTE_DROPS:
        return drop
    return "quote not in the chunk"


def _has_body(answer: Answer) -> bool:
    return answer.answer is not None or bool(answer.citations)
