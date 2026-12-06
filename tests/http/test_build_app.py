from fin_docs_rag.composition import build_app
from fin_docs_rag.config import Settings


class _Stores:
    def __init__(self) -> None:
        self.users = object()
        self.documents = object()
        self.jobs = object()


def _settings(postgres_host: str, entra_client_id: str = "", entra_authority: str = "") -> Settings:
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
        entra_client_id=entra_client_id,
        entra_authority=entra_authority,
    )


def _patch(monkeypatch, seen: dict) -> None:
    monkeypatch.setattr("fin_docs_rag.composition.build_ingest", lambda settings: (object(), object(), object()))
    monkeypatch.setattr("fin_docs_rag.composition.build_chat", lambda settings: object())

    def create_app(**kwargs):
        seen.update(kwargs)
        return object()

    monkeypatch.setattr("fin_docs_rag.composition.create_app", create_app)


def test_build_app_passes_stores_and_queue_when_postgres_host_is_set(monkeypatch):
    stores = _Stores()
    queue = object()
    seen: dict = {}
    _patch(monkeypatch, seen)
    monkeypatch.setattr("fin_docs_rag.composition._stores", lambda settings: stores)
    monkeypatch.setattr("fin_docs_rag.composition._queue", lambda settings: queue)
    build_app(_settings("db.example"))
    assert seen["users"] is stores.users
    assert seen["documents"] is stores.documents
    assert seen["jobs"] is stores.jobs
    assert seen["queue"] is queue
    assert seen["sign_in"]({"x-subject": "s11-live", "x-email": "live@example.com"}) is None


def test_build_app_omits_stores_and_queue_when_postgres_host_is_unset(monkeypatch):
    seen: dict = {}
    _patch(monkeypatch, seen)

    def fail(settings):
        raise AssertionError(settings.postgres_host)

    monkeypatch.setattr("fin_docs_rag.composition._stores", fail)
    monkeypatch.setattr("fin_docs_rag.composition._queue", fail)
    build_app(_settings(""))
    assert "users" not in seen
    assert "documents" not in seen
    assert "jobs" not in seen
    assert "queue" not in seen
    assert "sign_in" not in seen
    assert seen["entra_client_id"] == ""
    assert seen["entra_authority"] == ""
