import json
import os
from pathlib import Path

from fin_docs_rag.adapters.blob_store import AzureBlobStore
from fin_docs_rag.adapters.entra import entra_sign_in
from fin_docs_rag.adapters.openai_chat import OpenAIChat
from fin_docs_rag.adapters.openai_embed import OpenAIEmbedder
from fin_docs_rag.adapters.postgres import connect_stores
from fin_docs_rag.adapters.prompts import FilePrompts
from fin_docs_rag.adapters.search import AzureSearch
from fin_docs_rag.adapters.service_bus import ServiceBusQueue
from fin_docs_rag.adapters.telemetry import Telemetry
from fin_docs_rag.config import ConfigError, Settings
from fin_docs_rag.http.app import create_app
from fin_docs_rag.ingest.upload_pdf import upload_error
from fin_docs_rag.pipeline import AskDeps, answer_question
from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.report_chat import answer_report_chat


def build_ingest(settings: Settings) -> tuple[AzureBlobStore, OpenAIEmbedder, AzureSearch]:
    login = _login() if _needs_login(settings) else None
    if settings.storage_key:
        blob_credential: str | object = settings.storage_key
    else:
        blob_credential = login
    return (
        AzureBlobStore(settings.storage_account, settings.storage_container, blob_credential),
        OpenAIEmbedder(
            settings.openai_endpoint,
            settings.openai_api_key,
            settings.embedding_deployment,
            None if settings.openai_api_key else _token(login),
        ),
        AzureSearch(settings.search_endpoint, settings.search_api_key or login, settings.index_name),
    )


def build_chat(settings: Settings) -> OpenAIChat:
    if not settings.chat_deployment:
        raise ConfigError("AZURE_OPENAI_CHAT_DEPLOYMENT is not set")
    root = Path(__file__).resolve().parents[2] / "prompts"
    token_provider = None if settings.openai_api_key else _token(_login())
    return OpenAIChat(
        settings.openai_endpoint,
        settings.openai_api_key,
        settings.chat_deployment,
        FilePrompts(root),
        token_provider,
    )


def _needs_login(settings: Settings) -> bool:
    return not settings.storage_key or not settings.openai_api_key or not settings.search_api_key


def _login():
    import logging

    from azure.core.exceptions import ClientAuthenticationError
    from azure.identity import DefaultAzureCredential

    logging.getLogger("azure.identity").setLevel(logging.CRITICAL)
    credential = DefaultAzureCredential(exclude_interactive_browser_credential=True)
    try:
        credential.get_token("https://storage.azure.com/.default")
    except ClientAuthenticationError:
        raise ConfigError(
            "Blob upload has no Azure login. Add AZURE_STORAGE_KEY to .env "
            "(storage account, Security + networking, Access keys, key1), "
            "or sign in with Azure CLI."
        ) from None
    return credential


def _token(credential):
    from azure.identity import get_bearer_token_provider

    return get_bearer_token_provider(credential, "https://cognitiveservices.azure.com/.default")


def build_ask_deps(settings: Settings) -> AskDeps:
    blob, embedder, search = build_ingest(settings)
    chat = build_chat(settings)
    try:
        sheet = json.loads(blob.get("sheet.json"))
    except Exception as error:
        raise DependencyFailure("sheet") from error
    if not isinstance(sheet, dict) or not isinstance(sheet.get("funds"), list):
        raise DependencyFailure("sheet")
    return AskDeps(chat=chat, embedder=embedder, search=search, sheet=sheet)


def _remove_report(jobs, blobs, document_id: str) -> None:
    from azure.core.exceptions import ResourceNotFoundError

    for report in jobs.reports(document_id):
        try:
            blobs.delete(report.blob_location)
        except ResourceNotFoundError:
            continue


def _remove_chunks(jobs, queue, document_id: str) -> None:
    rows = jobs.for_document(document_id)
    if not rows:
        return
    latest = max(rows, key=lambda job: job.updated)
    queue.send(latest.id)


def build_app(settings: Settings):
    blob, embedder, search = build_ingest(settings)
    chat = build_chat(settings)

    def read_sheet() -> dict:
        try:
            data = json.loads(blob.get("sheet.json"))
        except Exception as error:
            raise DependencyFailure("sheet") from error
        if not isinstance(data, dict) or not isinstance(data.get("funds"), list):
            raise DependencyFailure("sheet")
        return data

    def ping() -> None:
        try:
            search.ping()
        except Exception as error:
            raise DependencyFailure("search") from error

    def ask(envelope):
        return answer_question(
            envelope,
            AskDeps(chat=chat, embedder=embedder, search=search, sheet=read_sheet()),
        )

    def chat_document(ask_body):
        return answer_report_chat(
            ask_body,
            AskDeps(chat=chat, embedder=embedder, search=search, sheet={"funds": []}),
        )

    ports = {}
    ping_db = None
    if settings.postgres_host:
        stores = _stores(settings)

        def ping_db() -> None:
            stores.db.one("SELECT 1")

        uploads = _uploads(settings)
        queue = _queue(settings)

        def remove_report(document_id: str) -> None:
            _remove_report(stores.jobs, uploads, document_id)

        def remove_chunks(document_id: str) -> None:
            _remove_chunks(stores.jobs, queue, document_id)

        ports = {
            "users": stores.users,
            "documents": stores.documents,
            "jobs": stores.jobs,
            "eval_log": stores.eval,
            "queue": queue,
            "uploads": uploads,
            "remove_chunks": remove_chunks,
            "remove_report": remove_report,
            "sign_in": lambda headers: entra_sign_in(
                headers, settings.entra_client_id, settings.entra_authority
            ),
        }
    return create_app(
        read_sheet=read_sheet,
        ping=ping,
        ask=ask,
        chat_document=chat_document,
        write_trace=Telemetry(settings.app_insights_connection_string).write,
        check_pdf=upload_error,
        entra_client_id=settings.entra_client_id,
        entra_authority=settings.entra_authority,
        ping_db=ping_db,
        **ports,
    )


def build_worker(settings: Settings):
    import time
    from datetime import datetime, timezone

    from fin_docs_rag.worker import WorkerDeps

    if not settings.postgres_host:
        raise ConfigError("POSTGRES_HOST is not set")
    _shelf, embedder, search = build_ingest(settings)
    chat = build_chat(settings)
    stores = _stores(settings)
    queue = _queue(settings)
    return WorkerDeps(
        documents=stores.documents,
        jobs=stores.jobs,
        blobs=_uploads(settings),
        embedder=embedder,
        index=search,
        queue=queue,
        clock=lambda: datetime.now(timezone.utc),
        sleep=time.sleep,
        write_trace=Telemetry(settings.app_insights_connection_string).write,
        search=search,
        chat=chat,
    ), queue


def _stores(settings: Settings):
    missing = [
        name
        for name, value in (
            ("POSTGRES_DATABASE", settings.postgres_database),
            ("POSTGRES_USER", settings.postgres_user),
            ("POSTGRES_PASSWORD", settings.postgres_password),
        )
        if not value
    ]
    if missing:
        raise ConfigError(f"{', '.join(missing)} is not set")
    return connect_stores(
        settings.postgres_host,
        settings.postgres_database,
        settings.postgres_user,
        settings.postgres_password,
    )


def _queue(settings: Settings) -> ServiceBusQueue:
    if not settings.servicebus_namespace or not settings.servicebus_queue:
        raise ConfigError(
            "AZURE_SERVICEBUS_NAMESPACE and AZURE_SERVICEBUS_QUEUE are required when POSTGRES_HOST is set"
        )
    return ServiceBusQueue(settings.servicebus_namespace, settings.servicebus_queue, _bus_credential())


def _bus_credential():
    from azure.identity import AzureCliCredential, DefaultAzureCredential

    tenant = os.environ.get("AZURE_TENANT_ID", "").strip()
    if tenant and not os.environ.get("AZURE_CLIENT_ID", "").strip():
        return AzureCliCredential(tenant_id=tenant)
    return DefaultAzureCredential(exclude_interactive_browser_credential=True)


def _uploads(settings: Settings) -> AzureBlobStore:
    container = settings.uploads_container or settings.storage_container
    if settings.storage_key:
        credential: str | object = settings.storage_key
    else:
        credential = _login()
    return AzureBlobStore(settings.storage_account, container, credential)


