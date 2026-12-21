import hashlib
import json
import os
from pathlib import Path

from fin_docs_rag.domain.models import RequestEnvelope
from fin_docs_rag.eval.score import OUTCOMES, PATHS, summarize
from fin_docs_rag.eval.staging import digest, emit_report, fixture_index
from fin_docs_rag.pipeline import AskDeps, answer_question

QUESTION_TYPES = ("fact", "comparison", "absence", "advice", "long_document")
REASONS = ("advice_refused", "not_in_corpus", "ungrounded")


def golden_path() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "golden.json"


def load_golden(path: Path | None = None) -> dict:
    data = json.loads((path or golden_path()).read_text(encoding="utf-8"))
    _validate(data)
    return data


def run_items(golden: dict, deps: AskDeps) -> dict:
    answers = []
    for item in golden["items"]:
        answers.append(
            answer_question(
                RequestEnvelope(item["id"], "demo", tuple(item["instrument_ids"]), item["question"]),
                deps,
            )
        )
    report = summarize(golden["items"], answers, deps.sheet, golden["k"], golden["version"])
    report.update(
        model_versions=sorted({
            child["model_version"] for answer in answers for child in answer.trace["children"]
            if child.get("model_version")
        }),
        total_tokens=sum(answer.trace["total_tokens"] for answer in answers),
        cost_usd=sum(answer.trace["cost_usd"] for answer in answers),
        latency_ms={answer.request_id: answer.trace["latency_ms"] for answer in answers},
    )
    return report


def prompt_versions(prompt_dir: Path) -> dict[str, str]:
    versions = {}
    for path in sorted(prompt_dir.glob("*.md")):
        versions[path.stem] = hashlib.sha256(path.read_bytes()).hexdigest()[:12]
    return versions


def store_report(suite: str, report: dict, store, now) -> None:
    if store is None:
        return
    store.add_run(suite, report, now)


def open_eval_store(settings):
    if not settings.postgres_host:
        return None
    from fin_docs_rag.composition import _stores

    return _stores(settings).eval


def main() -> None:
    from dataclasses import replace
    from datetime import datetime, timezone

    from fin_docs_rag.adapters.mlflow_log import log_run
    from fin_docs_rag.composition import build_ask_deps
    from fin_docs_rag.config import load_env_file, settings_from_env

    root = Path(__file__).resolve().parents[3]
    load_env_file(root / ".env")
    golden = load_golden()
    settings = settings_from_env()
    if index := os.environ.get("EVAL_SHELF_INDEX"):
        settings = replace(settings, index_name=fixture_index(index, settings.index_name, "shelf"))
    deps = build_ask_deps(settings)
    if index:
        snapshot = deps.search.public_snapshot()
        if not snapshot:
            raise RuntimeError("staging shelf index has no public chunks")
        index_hash = digest(snapshot)
    report = run_items(golden, deps)
    report.update(
        golden_hash=digest(golden), sheet_hash=digest(deps.sheet), index_name=settings.index_name,
        prompt_hashes=prompt_versions(root / "prompts"),
    )
    if index:
        if index_hash != digest(deps.search.public_snapshot()):
            raise RuntimeError("staging shelf index changed during evaluation")
        manifest = json.loads((root / "sources" / "manifest.json").read_bytes())
        report.update(index_hash=index_hash, manifest_hash=digest(manifest))
    log_run(report, report["prompt_hashes"], os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns"))
    store_report("shelf", report, open_eval_store(settings), datetime.now(timezone.utc))
    emit_report("shelf", report)
    if not report["ok"]:
        raise SystemExit(1)


def _validate(data: dict) -> None:
    if data.get("k") != 8 or not isinstance(data.get("version"), str) or not data["version"]:
        raise ValueError("golden file needs version and k 8")
    items = data.get("items")
    if not isinstance(items, list) or not 25 <= len(items) <= 40:
        raise ValueError("golden file needs 25 to 40 items")
    ids: set[str] = set()
    questions: set[str] = set()
    types: set[str] = set()
    for item in items:
        if item["id"] in ids or item["question"] in questions:
            raise ValueError(f"duplicate golden item {item['id']}")
        ids.add(item["id"])
        questions.add(item["question"])
        if item["path"] not in PATHS or item["question_type"] not in QUESTION_TYPES:
            raise ValueError(f"{item['id']} has a bad path or question type")
        types.add(item["question_type"])
        kind = item["outcome"]["kind"]
        value = item["outcome"]["value"]
        if kind not in OUTCOMES:
            raise ValueError(f"{item['id']} has a bad outcome")
        if kind == "reason" and value not in REASONS:
            raise ValueError(f"{item['id']} has a bad reason")
        if item["path"] == "refuse" and (kind != "reason" or value != "advice_refused"):
            raise ValueError(f"{item['id']} refuses without advice_refused")
        if item["path"] == "sheet" and "field" not in item:
            raise ValueError(f"{item['id']} is a sheet item without a field")
        chunk_id = item.get("chunk_id")
        if kind == "source":
            quote = item["outcome"].get("quote")
            parts = chunk_id.rsplit(":", 3) if isinstance(chunk_id, str) else []
            if (
                len(parts) != 4 or parts[0] != value or not parts[1] or not parts[2].isdecimal()
                or not parts[3].isdecimal() or not isinstance(quote, str) or not quote.strip()
            ):
                raise ValueError(f"{item['id']} needs a source chunk and evidence quote")
    if types != set(QUESTION_TYPES):
        raise ValueError("golden file is missing a question type")


if __name__ == "__main__":
    main()
