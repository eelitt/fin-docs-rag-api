from types import SimpleNamespace

from azure.core.exceptions import ResourceNotFoundError

from fin_docs_rag.composition import _remove_report


def test_remove_report_ignores_a_missing_blob():
    class Jobs:
        def reports(self, _document_id):
            return [SimpleNamespace(blob_location="reports/doc/1.json")]

    class Blobs:
        def __init__(self) -> None:
            self.deleted: list[str] = []

        def delete(self, name: str) -> None:
            self.deleted.append(name)
            raise ResourceNotFoundError("gone")

    blobs = Blobs()
    _remove_report(Jobs(), blobs, "doc")
    assert blobs.deleted == ["reports/doc/1.json"]
