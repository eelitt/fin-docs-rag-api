import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

SUITES = {
    "shelf": "fin_docs_rag.eval.run",
    "upload": "fin_docs_rag.eval.upload_live",
    "report-chat": "fin_docs_rag.eval.report_chat_live",
    "sheet-extraction": "fin_docs_rag.eval.sheet",
}


def fixture_index(value: str, operational_index: str, suite: str) -> str:
    if value == operational_index or not re.fullmatch(rf"eval-{re.escape(suite)}-[a-z0-9][a-z0-9-]{{0,40}}", value):
        raise ValueError(f"{suite} evaluation requires a dedicated eval-{suite}-* index")
    return value


class FixtureIndex:
    def __init__(self, search):
        self.search = search
        self.written = set()

    def replace_document(self, doc_id: str, rows: list[dict]) -> None:
        self.written.add(doc_id)
        self.search.replace_document(doc_id, rows)
        keys = {row["chunk_key"] for row in rows}
        for _attempt in range(20):
            if self.search.document_keys(doc_id) == keys:
                return
            time.sleep(1)
        raise RuntimeError(f"evaluation fixture {doc_id} did not become searchable")

    def cleanup(self) -> None:
        failures = []
        for doc_id in sorted(self.written):
            try:
                self.replace_document(doc_id, [])
            except Exception as error:
                failures.append(error)
        if failures:
            raise ExceptionGroup("failed cleaning evaluation fixtures", failures)


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def emit_report(suite: str, report: dict) -> None:
    if destination := os.environ.get("EVAL_REPORT_DIR"):
        report["git_sha"] = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        report["snapshot"] = os.environ.get("EVAL_SNAPSHOT", "")
        report["chat_deployment"] = os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "")
        report["embedding_deployment"] = os.environ.get("AZURE_OPENAI_EMBEDDING_DEPLOYMENT", "")
        path = Path(destination)
        path.mkdir(parents=True, exist_ok=True)
        (path / f"{suite}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


def log_artifact(suite: str, report: dict, uri: str) -> None:
    import mlflow

    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(uri)
    mlflow.set_experiment(f"fin-docs-rag-{suite}")
    with mlflow.start_run():
        mlflow.log_dict(report, f"{suite}.json")


def _failure_keys(report: dict) -> set[tuple[str, str]]:
    failures = {
        (phase, failure["id"])
        for phase, result in report["phases"].items()
        for failure in result["failures"]
    }
    failures.update((miss["phase"], miss["id"]) for miss in report.get("misses", []))
    failures.update(("end_to_end", failure["id"]) for failure in report.get("failures", []))
    return failures


def compare_reports(baseline: dict, candidate: dict) -> dict:
    for key in ("snapshot", "golden_hash", "model_versions", "chat_deployment", "embedding_deployment"):
        if not baseline.get(key) or baseline[key] != candidate.get(key):
            raise ValueError(f"evaluation comparison requires matching {key}")
    for key in ("sheet_hash", "pdf_hashes", "manifest_hash", "index_hash", "index_name"):
        if baseline.get(key) != candidate.get(key):
            raise ValueError(f"evaluation comparison requires matching {key}")
    if baseline["phases"].keys() != candidate["phases"].keys():
        raise ValueError("evaluation comparison requires matching phases")
    base_fails, new_fails = _failure_keys(baseline), _failure_keys(candidate)
    diagnostics = ("ok", "phases", "hit_rate_at_k", "answered_when_absent", "abstained_when_present",
                   "total_tokens", "tokens", "cost_usd", "latency_ms", "by_path")
    return {
        "baseline_sha": baseline["git_sha"],
        "candidate_sha": candidate["git_sha"],
        "baseline_prompt_hashes": baseline["prompt_hashes"],
        "candidate_prompt_hashes": candidate["prompt_hashes"],
        "snapshot": candidate["snapshot"],
        "regressions": [{"phase": phase, "id": item} for phase, item in sorted(new_fails - base_fails)],
        "recoveries": [{"phase": phase, "id": item} for phase, item in sorted(base_fails - new_fails)],
        "baseline": {key: baseline[key] for key in diagnostics if key in baseline},
        "candidate": {key: candidate[key] for key in diagnostics if key in candidate},
    }


def run_staging(output: Path) -> None:
    if not os.environ.get("EVAL_SNAPSHOT") or not os.environ.get("EVAL_SHELF_INDEX"):
        raise ValueError("staging evaluation requires EVAL_SNAPSHOT and EVAL_SHELF_INDEX")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    env = {**os.environ, "EVAL_REPORT_DIR": str(output), "MLFLOW_TRACKING_URI": (output / "mlruns").as_uri()}
    for suite, module in SUITES.items():
        result = subprocess.run([sys.executable, "-m", module], env=env, check=False)
        path = output / f"{suite}.json"
        if not path.is_file() or result.returncode not in (0, 1):
            raise RuntimeError(f"{suite} failed to complete")
        report = json.loads(path.read_text(encoding="utf-8"))
        if (result.returncode == 0) != report["ok"]:
            raise RuntimeError(f"{suite} exited inconsistently with its report")


def compare_dirs(baseline: Path, candidate: Path) -> dict:
    compared = {}
    for suite in SUITES:
        name = f"{suite}.json"
        old = json.loads((baseline / name).read_text(encoding="utf-8"))
        new = json.loads((candidate / name).read_text(encoding="utf-8"))
        try:
            compared[suite] = compare_reports(old, new)
        except ValueError as error:
            raise ValueError(f"{suite}: {error}") from error
    return compared


def main() -> None:
    parser = argparse.ArgumentParser()
    subcommands = parser.add_subparsers(dest="action", required=True)
    run = subcommands.add_parser("run")
    run.add_argument("output", type=Path)
    compare = subcommands.add_parser("compare")
    compare.add_argument("baseline", type=Path)
    compare.add_argument("candidate", type=Path)
    compare.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        run_staging(args.output)
    else:
        compared = compare_dirs(args.baseline, args.candidate)
        args.output.write_text(json.dumps(compared, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
