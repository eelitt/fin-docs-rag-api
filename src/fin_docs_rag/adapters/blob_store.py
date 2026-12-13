from azure.core.exceptions import (
    HttpResponseError,
    ResourceExistsError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)
from azure.storage.blob import BlobServiceClient, ContentSettings

from fin_docs_rag.ports import DependencyFailure

_TRANSIENT_STATUS = frozenset({408, 429, 500, 502, 503, 504})


class AzureBlobStore:
    def __init__(self, account: str, container: str, credential: str | object) -> None:
        self._container = container
        service = BlobServiceClient(
            account_url=f"https://{account}.blob.core.windows.net",
            credential=credential,
        )
        self._client = service.get_container_client(container)

    def ensure_container(self) -> None:
        try:
            self._client.create_container()
        except ResourceExistsError:
            return

    def put(self, name: str, data: bytes) -> None:
        media = "application/json" if name.endswith(".json") else "application/pdf"

        def upload() -> None:
            self._client.upload_blob(
                name,
                data,
                overwrite=True,
                content_settings=ContentSettings(content_type=media),
            )

        _call(upload)

    def get(self, name: str) -> bytes:
        return _call(lambda: self._client.download_blob(name).readall())

    def delete(self, name: str) -> None:
        _call(lambda: self._client.delete_blob(name))


def _call(action):
    try:
        return action()
    except ResourceNotFoundError:
        raise
    except Exception as error:
        if _transient(error):
            raise DependencyFailure("unavailable") from error
        raise


def _transient(error: Exception) -> bool:
    if isinstance(error, (ServiceRequestError, ServiceResponseError)):
        return True
    status = getattr(error, "status_code", None)
    return isinstance(error, HttpResponseError) and status in _TRANSIENT_STATUS
