def log_upload_run(report: dict, tracking_uri: str) -> None:
    import os

    import mlflow

    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment("fin-docs-rag-upload")
    with mlflow.start_run():
        mlflow.log_param("git_sha", report["git_sha"])
        mlflow.log_param("deployment", report["deployment"])
        mlflow.log_param("model_version", report["model_version"])
        mlflow.log_param("golden_hash", report["golden_hash"])
        mlflow.log_param("chunker_version", report["chunker_version"])
        mlflow.log_param("ok", str(report["ok"]).lower())
        for name, version in report["prompt_hashes"].items():
            mlflow.log_param(name, version)
        for name, phase in report["phases"].items():
            mlflow.log_metric(f"{name}_passed", phase["passed"])
        for role, tokens in report["tokens"].items():
            mlflow.log_metric(f"tokens_{role}", tokens)
        mlflow.log_metric("answered_when_absent", report["answered_when_absent"])
        mlflow.log_metric("abstained_when_present", report["abstained_when_present"])
        mlflow.log_dict(report["misses"], "misses.json")


def log_run(report: dict, prompt_versions: dict[str, str], tracking_uri: str) -> None:
    import os

    import mlflow

    os.environ["MLFLOW_ALLOW_FILE_STORE"] = "true"
    mlflow.set_tracking_uri(tracking_uri)
    mlflow.set_experiment("fin-docs-rag")
    with mlflow.start_run():
        mlflow.log_param("eval_set_version", report["eval_set_version"])
        mlflow.log_param("k", str(report["k"]))
        mlflow.log_param("ok", str(report["ok"]).lower())
        for name, version in prompt_versions.items():
            mlflow.log_param(name, version)
        rate = report["hit_rate_at_k"]
        mlflow.log_metric("hit_rate_at_k", 0.0 if rate is None else rate)
        mlflow.log_dict(report["pin_ranks"], "pin_ranks.json")
        mlflow.log_metric("items", report["items"])
        mlflow.log_metric("failures", len(report["failures"]))
        for name in ("routing", "retrieval", "grading", "answering"):
            mlflow.log_metric(f"{name}_passed", report["phases"][name]["passed"])
