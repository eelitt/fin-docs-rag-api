import hashlib
import os
import uuid
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

from fin_docs_rag.adapters.search import search_document
from fin_docs_rag.composition import build_chat, build_ingest
from fin_docs_rag.config import load_env_file, settings_from_env
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.scope import document_scope
from fin_docs_rag.eval.report_chat import load_report_chat_golden, report_chat_dir, run_item, score_report_chat
from fin_docs_rag.eval.run import open_eval_store, prompt_versions, store_report
from fin_docs_rag.eval.staging import FixtureIndex, emit_report, fixture_index
from fin_docs_rag.eval.upload_live import _git_state, require_clean


class _Chat:
    def __init__(self, inner):
        self.inner = inner
        self.rewritten = ""

    @property
    def last_call(self):
        return self.inner.last_call

    @last_call.setter
    def last_call(self, value):
        self.inner.last_call = value

    def complete(self, prompt_id, payload):
        result = self.inner.complete(prompt_id, payload)
        if prompt_id == "rewrite_v1":
            self.rewritten = result["question"]
        return result


class _Search:
    def __init__(self, inner, owner, doc_id):
        self.inner = inner
        self.expected_scope = document_scope(owner, doc_id)
        self.calls = 0
        self.scope_violation = False

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        self.calls += 1
        if scope != self.expected_scope:
            self.scope_violation = True
            return []
        rows = self.inner.hybrid(query, vector, isin_filter, doc_ids, scope)
        self.scope_violation |= any(row.doc_id != scope.document_id for row in rows)
        return [row for row in rows if row.doc_id == scope.document_id]


def evaluation_index(value, operational_index):
    return fixture_index(value, operational_index, "report-chat")


def run_live(golden, chat, embedder, search):
    run_id = uuid.uuid4().hex
    target, sibling, outsider = [f"eval-{run_id}-{suffix}" for suffix in ("target", "sibling", "outside")]
    owner, other_owner = f"eval-{run_id}-owner", f"eval-{run_id}-other"
    documents = (
        (target, owner, [golden["pdf"], *golden.get("extra_pdf", [])], "Lyhytkorko"),
        (sibling, owner, ["Entry cost 14 %. Transaction cost 15 %. The auditor likes green."], "Pharos"),
        (outsider, other_owner, ["Entry cost 24 %. Transaction cost 25 %. The auditor likes blue."], "Other fund"),
    )
    index = FixtureIndex(search)
    try:
        for doc_id, owned_by, texts, title in documents:
            rows = []
            for window, text in enumerate(texts):
                chunk = Chunk(f"{doc_id}:costs:1:{window}", doc_id, "costs", 1, window, text, title)
                rows.append(search_document(chunk, embedder.embed(text), title, ["FI0008804729"], "fi", window, owned_by))
            index.replace_document(doc_id, rows)
        return [
            run_item(golden, item, _Chat(chat), embedder, _Search(search, owner, target), target, owner)
            for item in golden["items"]
        ]
    finally:
        index.cleanup()


def main():
    root = Path(__file__).resolve().parents[3]
    load_env_file(root / ".env")
    git_sha = require_clean(*_git_state(root))
    settings = settings_from_env()
    index_name = evaluation_index(os.environ.get("REPORT_CHAT_EVAL_INDEX", ""), settings.index_name)
    _, embedder, search = build_ingest(replace(settings, index_name=index_name))
    chat = build_chat(settings)
    golden = load_report_chat_golden()
    observed = run_live(golden, chat, embedder, search)
    report = score_report_chat(golden, observed)
    report.update(
        items=len(observed), version=golden["version"], git_sha=git_sha,
        golden_hash=hashlib.sha256((report_chat_dir() / "golden.json").read_bytes()).hexdigest(),
        prompt_hashes=prompt_versions(root / "prompts"),
        deployment=settings.chat_deployment,
        total_tokens=sum(row["trace"]["total_tokens"] for row in observed),
        index_name=index_name,
        model_versions=sorted({
            child["model_version"] for row in observed for child in row["trace"]["children"]
            if child.get("model_version")
        }),
        cost_usd=sum(row["trace"]["cost_usd"] for row in observed),
        latency_ms={item["id"]: row["trace"]["latency_ms"] for item, row in zip(golden["items"], observed)},
    )
    report["model_version"] = ", ".join(report["model_versions"])
    _log(report)
    store_report("report_chat", report, open_eval_store(settings), datetime.now(timezone.utc))
    emit_report("report-chat", report)
    if not report["ok"]:
        raise SystemExit(1)


def _log(report):
    import mlflow

    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "file:./mlruns"))
    mlflow.set_experiment("fin-docs-rag-report-chat")
    with mlflow.start_run():
        mlflow.log_params({key: report[key] for key in ("git_sha", "deployment", "golden_hash", "version", "ok")})
        mlflow.log_metrics({key: report[key] for key in (
            "items", "answered_when_absent", "abstained_when_present", "total_tokens", "cost_usd"
        )})
        mlflow.log_dict(report, "report-chat.json")


if __name__ == "__main__":
    main()
