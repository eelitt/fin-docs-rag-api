from fin_docs_rag.composition import _resend_cleanup, build_app
from fin_docs_rag.config import Settings


class _Stores:
    def __init__(self) -> None:
        self.users = object()
        self.documents = object()
        self.jobs = object()
        self.eval = object()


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
    assert seen["eval_log"] is stores.eval
    assert seen["queue"] is queue
    assert callable(seen["resend_cleanup"])
    assert seen["sign_in"]({"x-subject": "s11-live", "x-email": "live@example.com"}) is None


def test_bus_credential_uses_the_cli_tenant_when_no_client_id_is_set(monkeypatch):
    seen = {}

    class Cli:
        def __init__(self, tenant_id):
            seen["tenant"] = tenant_id

    monkeypatch.setenv("AZURE_TENANT_ID", "8d597974-8d44-4890-b636-e0347b7a38ae")
    monkeypatch.delenv("AZURE_CLIENT_ID", raising=False)
    monkeypatch.setattr("azure.identity.AzureCliCredential", Cli)
    from fin_docs_rag.composition import _bus_credential

    assert isinstance(_bus_credential(), Cli)
    assert seen["tenant"] == "8d597974-8d44-4890-b636-e0347b7a38ae"


def test_bus_credential_keeps_the_default_when_a_client_id_is_set(monkeypatch):
    seen = {}

    class Default:
        def __init__(self, exclude_interactive_browser_credential):
            seen["exclude"] = exclude_interactive_browser_credential

    monkeypatch.setenv("AZURE_TENANT_ID", "8d597974-8d44-4890-b636-e0347b7a38ae")
    monkeypatch.setenv("AZURE_CLIENT_ID", "web-identity")
    monkeypatch.setattr("azure.identity.DefaultAzureCredential", Default)
    from fin_docs_rag.composition import _bus_credential

    assert isinstance(_bus_credential(), Default)
    assert seen["exclude"] is True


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
    assert "eval_log" not in seen
    assert "queue" not in seen
    assert "resend_cleanup" not in seen
    assert "sign_in" not in seen
    assert seen["entra_client_id"] == ""
    assert seen["entra_authority"] == ""


def test_cleanup_resend_continues_after_a_failed_send():
    class Jobs:
        def pending_cleanup_ids(self):
            return ["delete:first", "delete:second"]

    class Queue:
        def __init__(self):
            self.sent = []

        def send(self, job_id):
            self.sent.append(job_id)
            if job_id == "delete:first":
                raise RuntimeError("unavailable")

    queue = Queue()
    _resend_cleanup(Jobs(), queue)
    assert queue.sent == ["delete:first", "delete:second"]
