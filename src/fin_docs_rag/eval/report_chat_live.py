import hashlib
import json
import os
import re
import time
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
from fin_docs_rag.eval.upload_live import _git_state, drop_fixtures, require_clean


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
    if value == operational_index or not re.fullmatch(r"eval-report-chat-[a-z0-9][a-z0-9-]{0,40}", value):
        raise ValueError("REPORT_CHAT_EVAL_INDEX must name a dedicated eval-report-chat-* index")
    return value


def run_live(golden, chat, embedder, search):
    run_id = uuid.uuid4().hex
    target, sibling, outsider = [f"eval-{run_id}-{suffix}" for suffix in ("target", "sibling", "outside")]
    owner, other_owner = f"eval-{run_id}-owner", f"eval-{run_id}-other"
    rows = (
        (target, owner, golden["pdf"], "Lyhytkorko"),
        (sibling, owner, "Entry cost 14 %. Transaction cost 15 %. The auditor likes green.", "Pharos"),
        (outsider, other_owner, "Entry cost 24 %. Transaction cost 25 %. The auditor likes blue.", "Other fund"),
    )
    written = []
    fixtures = []
    try:
        # Seed the explicitly configured index only. It must already exist.
        for doc_id, owned_by, text, title in rows:
            chunk = Chunk(f"{doc_id}:costs:1:0", doc_id, "costs", 1, 0, text, title)
            vector = embedder.embed(text)
            written.append(doc_id)
            fixtures.append((doc_id, owned_by, text, vector))
            search.replace_document(doc_id, [
                search_document(chunk, vector, title, ["FI0008804729"], "fi", 0, owned_by)
            ])
        # Azure search indexing is asynchronous. Wait for the scoped target before scoring.
        for _attempt in range(20):
            if all(search.hybrid(text, vector, None, scope=document_scope(owned_by, doc_id))
                   for doc_id, owned_by, text, vector in fixtures):
                break
            time.sleep(1)
        else:
            raise RuntimeError("Report-chat evaluation fixtures did not become searchable")
        return [
            run_item(golden, item, _Chat(chat), embedder, _Search(search, owner, target), target, owner)
            for item in golden["items"]
        ]
    finally:
        drop_fixtures(search, written)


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
        model_version=", ".join(sorted({
            child["model_version"] for row in observed for child in row["trace"]["children"]
            if child.get("model_version")
        })),
        cost_usd=sum(row["trace"]["cost_usd"] for row in observed),
        latency_ms={item["id"]: row["trace"]["latency_ms"] for item, row in zip(golden["items"], observed)},
    )
    _log(report)
    store_report("report_chat", report, open_eval_store(settings), datetime.now(timezone.utc))
    print(json.dumps(report, indent=2))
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
