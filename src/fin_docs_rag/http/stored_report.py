import json

from azure.core.exceptions import ResourceNotFoundError

from fin_docs_rag.ports import BlobStore, JobStore


def stored_report(
    jobs: JobStore | None, uploads: BlobStore | None, document_id: str
) -> tuple[int, dict] | None:
    if jobs is None or uploads is None:
        return None
    latest = max(jobs.reports(document_id), key=lambda row: row.version, default=None)
    if latest is None:
        return None
    try:
        data = json.loads(uploads.get(latest.blob_location))
    except (KeyError, ResourceNotFoundError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("fields"), dict):
        return None
    return latest.version, data
