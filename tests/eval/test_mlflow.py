import json
from pathlib import Path

import mlflow
from mlflow.tracking import MlflowClient

from fin_docs_rag.adapters.mlflow_log import log_run, log_upload_run


def test_log_run_records_the_hit_rate(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    report = {
        "ok": True,
        "eval_set_version": "1",
        "k": 8,
        "items": 1,
        "hit_rate_at_k": 1.0,
        "pin_ranks": [{"id": "ongoing", "rank": 1}, {"id": "missing", "rank": "absent"}],
        "failures": [],
        "phases": {
            "routing": {"passed": 1, "items": 1, "failures": []},
            "retrieval": {"passed": 1, "items": 1, "failures": []},
            "grading": {"passed": 1, "items": 1, "failures": []},
            "answering": {"passed": 1, "items": 1, "failures": []},
        },
    }
    log_run(report, {"router_v1": "abc123"}, tmp_path.as_uri())
    mlflow.set_tracking_uri(tmp_path.as_uri())
    runs = mlflow.search_runs(experiment_names=["fin-docs-rag"])
    assert runs.iloc[0]["metrics.hit_rate_at_k"] == 1
    client = MlflowClient()
    path = client.download_artifacts(runs.iloc[0]["run_id"], "pin_ranks.json")
    assert json.loads(Path(path).read_text(encoding="utf-8")) == report["pin_ranks"]
    assert runs.iloc[0]["metrics.routing_passed"] == 1
    assert runs.iloc[0]["metrics.retrieval_passed"] == 1
    assert runs.iloc[0]["metrics.grading_passed"] == 1
    assert runs.iloc[0]["metrics.answering_passed"] == 1
    assert runs.iloc[0]["params.eval_set_version"] == "1"
    assert runs.iloc[0]["params.router_v1"] == "abc123"


def test_the_upload_logger_records_the_run_without_calling_a_model(tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_DISABLE_TELEMETRY", "true")
    report = {
        "ok": True,
        "git_sha": "abc123",
        "deployment": "gpt-4.1-mini",
        "model_version": "2026-12-01",
        "golden_hash": "golden",
        "chunker_version": "chunker",
        "prompt_hashes": {"router_v1": "prompt"},
        "phases": {"analysis": {"passed": 2, "items": 2, "failures": []}},
        "tokens": {"research": 11, "analysis": 7},
        "answered_when_absent": 0,
        "abstained_when_present": 1,
        "misses": [{"id": "happy-ongoing", "phase": "assistant", "expected": "1,25 %", "actual": "abstain"}],
    }
    log_upload_run(report, tmp_path.as_uri())
    mlflow.set_tracking_uri(tmp_path.as_uri())
    runs = mlflow.search_runs(experiment_names=["fin-docs-rag-upload"])
    row = runs.iloc[0]
    assert row["params.git_sha"] == "abc123"
    assert row["params.deployment"] == "gpt-4.1-mini"
    assert row["params.model_version"] == "2026-12-01"
    assert row["params.golden_hash"] == "golden"
    assert row["params.chunker_version"] == "chunker"
    assert row["params.router_v1"] == "prompt"
    assert row["params.ok"] == "true"
    assert row["metrics.analysis_passed"] == 2
    assert row["metrics.tokens_research"] == 11
    assert row["metrics.tokens_analysis"] == 7
    assert row["metrics.answered_when_absent"] == 0
    assert row["metrics.abstained_when_present"] == 1
    client = MlflowClient()
    path = client.download_artifacts(row["run_id"], "misses.json")
    assert json.loads(Path(path).read_text(encoding="utf-8")) == report["misses"]
