import os
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Settings:
    openai_endpoint: str
    openai_api_key: str
    chat_deployment: str
    embedding_deployment: str
    search_endpoint: str
    search_api_key: str
    storage_account: str
    storage_container: str
    storage_key: str
    key_vault_url: str
    app_insights_connection_string: str
    index_name: str = "chunks"
    postgres_host: str = ""
    postgres_database: str = ""
    postgres_user: str = ""
    postgres_password: str = ""
    postgres_sslrootcert: str = "system"
    servicebus_namespace: str = ""
    servicebus_queue: str = ""
    uploads_container: str = ""
    entra_client_id: str = ""
    entra_authority: str = ""
    entra_api_audience: str = ""
    entra_api_scope: str = ""
    azure_ingress: bool = False


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def settings_from_env() -> Settings:
    def need(name: str) -> str:
        value = os.environ.get(name, "").strip()
        if not value:
            raise ConfigError(f"{name} is not set")
        return value

    return Settings(
        openai_endpoint=need("AZURE_OPENAI_ENDPOINT"),
        openai_api_key=os.environ.get("AZURE_OPENAI_API_KEY", "").strip(),
        chat_deployment=os.environ.get("AZURE_OPENAI_CHAT_DEPLOYMENT", "").strip(),
        embedding_deployment=need("AZURE_OPENAI_EMBEDDING_DEPLOYMENT"),
        search_endpoint=need("AZURE_SEARCH_ENDPOINT"),
        search_api_key=os.environ.get("AZURE_SEARCH_API_KEY", "").strip(),
        storage_account=need("AZURE_STORAGE_ACCOUNT"),
        storage_container=need("AZURE_STORAGE_CONTAINER"),
        storage_key=os.environ.get("AZURE_STORAGE_KEY", "").strip(),
        key_vault_url=os.environ.get("AZURE_KEY_VAULT_URL", "").strip(),
        app_insights_connection_string=os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING", "").strip(),
        postgres_host=os.environ.get("POSTGRES_HOST", "").strip(),
        postgres_database=os.environ.get("POSTGRES_DATABASE", "").strip(),
        postgres_user=os.environ.get("POSTGRES_USER", "").strip(),
        postgres_password=os.environ.get("POSTGRES_PASSWORD", "").strip(),
        postgres_sslrootcert=os.environ.get("POSTGRES_SSLROOTCERT", "system").strip() or "system",
        servicebus_namespace=os.environ.get("AZURE_SERVICEBUS_NAMESPACE", "").strip(),
        servicebus_queue=os.environ.get("AZURE_SERVICEBUS_QUEUE", "").strip(),
        uploads_container=os.environ.get("AZURE_STORAGE_UPLOADS_CONTAINER", "").strip(),
        entra_client_id=os.environ.get("ENTRA_CLIENT_ID", "").strip(),
        entra_authority=os.environ.get("ENTRA_AUTHORITY", "").strip(),
        entra_api_audience=os.environ.get("ENTRA_API_AUDIENCE", "").strip(),
        entra_api_scope=os.environ.get("ENTRA_API_SCOPE", "").strip(),
        azure_ingress=os.environ.get("TRUST_AZURE_INGRESS", "").strip() == "1",
    )
