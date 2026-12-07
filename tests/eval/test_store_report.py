from datetime import datetime, timezone

from fin_docs_rag.config import Settings
from fin_docs_rag.eval.run import open_eval_store, store_report

WHEN = datetime(2026, 12, 6, tzinfo=timezone.utc)


class _Store:
    def __init__(self) -> None:
        self.runs = []

    def add_run(self, suite, report, now) -> None:
        self.runs.append((suite, report, now))


def test_a_report_is_stored_when_a_store_is_passed_and_skipped_when_postgres_is_unset():
    store = _Store()
    report = {"ok": False, "git_sha": "abc"}
    store_report("shelf", report, store, WHEN)
    assert store.runs == [("shelf", report, WHEN)]
    store_report("upload", report, None, WHEN)
    assert len(store.runs) == 1
    assert open_eval_store(_settings("")) is None


def _settings(postgres_host: str) -> Settings:
    return Settings(
        openai_endpoint="https://example.openai.azure.com/",
        openai_api_key="",
        chat_deployment="gpt",
        embedding_deployment="embed",
        search_endpoint="https://example.search.windows.net",
        search_api_key="",
        storage_account="storage",
        storage_container="documents",
        storage_key="key",
        key_vault_url="",
        app_insights_connection_string="",
        postgres_host=postgres_host,
    )
