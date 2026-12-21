import json
from pathlib import Path

from fin_docs_rag.domain.scope import chunk_index_key
from fin_docs_rag.domain.models import TEXT_REPORT_FIELDS
from fin_docs_rag.domain.verify import collapse, one_figure_matches, quote_in_text, walk_leaves

PHASES = (
    "intake",
    "parse",
    "index",
    "research",
    "analysis",
    "check",
    "report",
    "assistant",
)


def upload_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "upload"


def load_upload_golden(path: Path | None = None) -> dict:
    return json.loads((path or upload_dir() / "golden.json").read_text(encoding="utf-8"))


def score_upload(golden: dict, observed: list[dict]) -> dict:
    misses: list[dict] = []
    failed: dict[str, set[str]] = {name: set() for name in PHASES}
    counts = {name: 0 for name in PHASES}
    answered_when_absent = 0
    abstained_when_present = 0
    tokens: dict[str, int] = {}
    for case, row in zip(golden["fixtures"], observed, strict=True):
        for role, count in row["tokens"].items():
            tokens[role] = tokens.get(role, 0) + count
        for miss in _misses(case, row):
            misses.append(miss)
            failed[miss["phase"]].add(miss["id"])
        for name in PHASES:
            if name != "assistant":
                counts[name] += 1
        counts["assistant"] += len(case["questions"]) + 1
        for question, answer in zip(case["questions"], row["answers"], strict=True):
            if question["absent"] and _stated(answer):
                answered_when_absent += 1
            if question["kind"] == "quote" and _abstained(answer):
                abstained_when_present += 1
    phases = {
        name: {
            "passed": counts[name] - len(failed[name]),
            "items": counts[name],
            "failures": [{"id": item_id} for item_id in sorted(failed[name])],
        }
        for name in PHASES
    }
    return {
        "ok": answered_when_absent == 0 and abstained_when_present == 0 and not misses,
        "version": golden["version"],
        "phases": phases,
        "answered_when_absent": answered_when_absent,
        "abstained_when_present": abstained_when_present,
        "misses": misses,
        "tokens": tokens,
    }


def _misses(case: dict, row: dict) -> list[dict]:
    found = []

    def add(phase: str, item_id: str, expected, actual) -> None:
        found.append(
            {
                "id": item_id,
                "phase": phase,
                "expected": _text(expected),
                "actual": _text(actual),
            }
        )

    item = case["id"]
    text = row["text"]
    doc_id = row["document_id"]
    if row["type"] != case["type"] or not str(row["path"]).endswith(".pdf"):
        add("intake", item, case["type"] + " .pdf", f"{row['type']} {row['path']}")
    missing = [pin_text for pin_text in case["pins"] if pin_text not in text]
    if missing:
        add("parse", item, case["pins"], missing)
    keys = sorted(chunk_index_key(doc_id, index) for index in range(row["chunk_count"]))
    if sorted(row["keys"]) != keys or sorted(row["keys_again"]) != keys:
        add("index", item, keys, sorted(set(row["keys_again"])))
    if not _pinned(case, row):
        add("research", item, case["sections"], row["research"])
    passes = row["analysis_passes"]
    if not passes or any(passes.count(number) != 1 for number in set(passes)):
        add("analysis", f"{item}.analysis_calls", "one call per pass", passes)
    for path, want in walk_leaves(case["fields"]):
        got = _leaf(row["fields"], path)
        if got.get("state") != want["state"] or (
            want["state"] == "stated" and (got.get("quote") != want["quote"] or got.get("number") != want["number"])
        ):
            add(
                "analysis",
                f"{item}.{path}",
                want,
                {"state": got.get("state"), "quote": got.get("quote"), "number": got.get("number")},
            )
    if _bad_stored_quote(text, row["fields"]) or _kept_rejected(case["rejected_quotes"], row):
        add("check", item, case["rejected_quotes"], row["dropped_quotes"])
    quotes = _stated_quotes(row["fields"])
    if row["report_fields"] != row["fields"] or any(collapse(sentence).casefold() not in {collapse(quote).casefold() for quote in quotes} for sentence in row["summary"]):
        add("report", item, quotes, row["summary"])
    if row["other_owner_chunks"]:
        add("assistant", f"{item}-owner", [], row["other_owner_chunks"])
    for question, answer in zip(case["questions"], row["answers"], strict=True):
        if not _answer_ok(question, answer, doc_id):
            add("assistant", question["id"], question["kind"], answer["reason"] or ",".join(answer["quotes"]))
    return found


def _pinned(case: dict, row: dict) -> bool:
    chunks = row["chunks"]
    if not row["research"]:
        return False
    for ids in row["research"]:
        for pin in case["sections"]:
            if not any(
                f":{pin['section']}:" in chunk_id and pin["text"] in chunks.get(chunk_id, "")
                for chunk_id in ids
            ):
                return False
    return True


def _leaf(fields: dict, path: str) -> dict:
    found = dict(walk_leaves(fields))
    got = found.get(path)
    return got if isinstance(got, dict) else {}


def _text_leaf(path: str) -> bool:
    return path in TEXT_REPORT_FIELDS or path.rsplit(".", 1)[-1] in TEXT_REPORT_FIELDS


def _bad_stored_quote(text: str, fields: dict) -> bool:
    for path, cell in walk_leaves(fields):
        if cell.get("state") != "stated":
            continue
        quote = cell.get("quote") or ""
        number = cell.get("number")
        if not quote_in_text(quote, text):
            return True
        if _text_leaf(path):
            if number is not None:
                return True
            continue
        if number is None:
            continue
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not one_figure_matches(quote, float(number)):
            return True
    return False


def _kept_rejected(rejected: list[str], row: dict) -> bool:
    dropped = {collapse(quote) for quote in row["dropped_quotes"]}
    stored = {collapse(quote) for quote in _stated_quotes(row["fields"])}
    return any(collapse(quote) not in dropped or collapse(quote) in stored for quote in rejected)


def _stated_quotes(fields: dict) -> list[str]:
    return [
        cell["quote"]
        for _path, cell in walk_leaves(fields)
        if cell.get("state") == "stated" and cell.get("quote")
    ]


def score_two_dates(case: dict, answers: list[dict]) -> list[dict]:
    misses = []
    for question, answer in zip(case["questions"], answers, strict=True):
        quotes = answer["quotes"]
        cited = (
            answer["reason"] is None
            and bool((answer["answer"] or "").strip())
            and any(
                citation["source_id"] == question["source"]
                and citation.get("section") == question["section"]
                and quote_in_text(question["quote"], citation["quote"])
                for citation in answer["citations"]
            )
            and not any(quote_in_text(question["other"], quote) for quote in quotes)
        )
        if not cited:
            misses.append(
                {
                    "id": question["id"],
                    "phase": "assistant",
                    "expected": question["quote"],
                    "actual": ",".join(quotes),
                }
            )
    return misses


def _answer_ok(question: dict, answer: dict, doc_id: str) -> bool:
    if question["kind"] == "refuse":
        return answer["reason"] == "advice_refused" and not _stated(answer)
    if question["kind"] == "abstain":
        return _abstained(answer)
    if question["kind"] == "quote":
        cited = answer["reason"] is None and bool((answer["answer"] or "").strip()) and any(
            citation["source_id"] == doc_id and citation.get("section") == question["section"]
            and quote_in_text(question["quote"], citation["quote"])
            for citation in answer["citations"]
        )
        return cited
    return False


def _stated(answer: dict) -> bool:
    return answer["answer"] is not None or bool(answer["quotes"])


def _abstained(answer: dict) -> bool:
    return answer["reason"] in ("not_in_corpus", "ungrounded") and not _stated(answer)


def _text(value) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
