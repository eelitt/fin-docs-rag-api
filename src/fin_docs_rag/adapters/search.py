from collections.abc import Sequence

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import ResourceNotFoundError
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    HnswParameters,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SimpleField,
    VectorSearch,
    VectorSearchAlgorithmMetric,
    VectorSearchProfile,
)
from azure.search.documents.models import VectorizedQuery

from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.scope import PUBLIC_OWNER, SearchScope, chunk_index_key

_TOP = 8
_UPLOAD_BATCH = 50
_DELETE_PAGE = 1000


class AzureSearch:
    def __init__(self, endpoint: str, credential: str | object, index_name: str) -> None:
        if isinstance(credential, str):
            credential = AzureKeyCredential(credential)
        self._index_name = index_name
        self._indexes = SearchIndexClient(endpoint, credential)
        self._docs = SearchClient(endpoint, index_name, credential)

    def create_index(self) -> None:
        if not self._title_is_searchable():
            try:
                self._indexes.delete_index(self._index_name)
            except ResourceNotFoundError:
                pass
        self._indexes.create_or_update_index(_index(self._index_name))

    def _title_is_searchable(self) -> bool:
        try:
            current = self._indexes.get_index(self._index_name)
        except ResourceNotFoundError:
            return True
        for field in current.fields:
            if field.name == "source_title":
                return bool(field.searchable)
        return False

    def upload(self, documents: Sequence[dict]) -> None:
        for start in range(0, len(documents), _UPLOAD_BATCH):
            results = self._docs.upload_documents(list(documents[start : start + _UPLOAD_BATCH]))
            failed = [item for item in results if not item.succeeded]
            if failed:
                raise RuntimeError(failed[0].error_message or "index upload failed")

    def replace_document(self, doc_id: str, documents: Sequence[dict]) -> None:
        if any(item["doc_id"] != doc_id for item in documents):
            raise ValueError("replace writes one document")
        self._delete_document(doc_id)
        if documents:
            self.upload(documents)

    def _delete_document(self, doc_id: str) -> None:
        _safe_id(doc_id, "doc filter contains a value that is not a document id")
        filt = f"doc_id eq '{doc_id}'"
        seen: set[str] = set()
        while True:
            found = list(
                self._docs.search(
                    search_text="*",
                    filter=filt,
                    top=_DELETE_PAGE,
                    select=["chunk_key"],
                )
            )
            keys = [hit["chunk_key"] for hit in found if hit["chunk_key"] not in seen]
            if not keys:
                return
            seen.update(keys)
            results = self._docs.delete_documents([{"chunk_key": key} for key in keys])
            failed = [item for item in results if not item.succeeded]
            if failed:
                raise RuntimeError(failed[0].error_message or "index delete failed")
            if len(found) < _DELETE_PAGE:
                return

    def hybrid(
        self,
        query: str,
        vector: Sequence[float],
        isin_filter: Sequence[str] | None,
        doc_ids: Sequence[str] | None = None,
        scope: SearchScope | None = None,
    ) -> list[Chunk]:
        results = self._docs.search(
            search_text=query,
            vector_queries=[
                VectorizedQuery(
                    vector=list(vector),
                    k_nearest_neighbors=_TOP,
                    fields="content_vector",
                )
            ],
            filter=_query_filter(isin_filter, doc_ids, scope),
            top=_TOP,
            select=["id", "content", "doc_id", "source_title", "page", "section"],
        )
        return [
            Chunk(
                id=hit["id"],
                doc_id=hit["doc_id"],
                section=hit["section"],
                page=int(hit["page"]),
                window=_window(hit["id"]),
                text=hit["content"],
                title=hit.get("source_title") or "",
            )
            for hit in results
        ]

    def ping(self) -> None:
        # Document query: Search Index Data Reader cannot call get_index.
        results = self._docs.search(search_text="*", top=1, select=["id"])
        next(iter(results), None)


def search_document(
    chunk: Chunk,
    vector: Sequence[float],
    title: str,
    isins: Sequence[str],
    language: str,
    index: int,
    owner_id: str,
) -> dict:
    return {
        "chunk_key": chunk_index_key(chunk.doc_id, index),
        "id": chunk.id,
        "content": chunk.text,
        "content_vector": list(vector),
        "doc_id": chunk.doc_id,
        "source_title": title,
        "page": chunk.page,
        "section": chunk.section,
        "isin": list(isins),
        "language": language,
        "owner_id": owner_id,
    }


def _window(chunk_id: str) -> int:
    return int(chunk_id.rsplit(":", 1)[1])


def _isin_filter(isins: Sequence[str] | None) -> str | None:
    if not isins:
        return None
    if any(not is_isin(value) for value in isins):
        raise ValueError("isin filter contains a value that is not an ISIN")
    joined = ",".join(isins)
    return f"isin/any(i: search.in(i, '{joined}', ','))"


def _safe_id(value: str, message: str) -> None:
    if not value or "," in value or "'" in value:
        raise ValueError(message)


def _query_filter(
    isins: Sequence[str] | None,
    doc_ids: Sequence[str] | None,
    scope: SearchScope | None = None,
) -> str:
    parts: list[str] = []
    isin_part = _isin_filter(isins)
    if isin_part:
        parts.append(isin_part)
    if doc_ids:
        for value in doc_ids:
            _safe_id(value, "doc filter contains a value that is not a document id")
        parts.append(f"search.in(doc_id, '{','.join(doc_ids)}', ',')")
    parts.append(_owner_filter(scope))
    return " and ".join(parts)


def _owner_filter(scope: SearchScope | None) -> str:
    if scope is None or scope.kind == "shelf":
        return f"(owner_id eq '{PUBLIC_OWNER}' or owner_id eq null)"
    _safe_id(scope.caller_id or "", "owner filter contains a value that is not an owner id")
    if scope.kind == "document":
        _safe_id(scope.document_id or "", "doc filter contains a value that is not a document id")
        return f"owner_id eq '{scope.caller_id}' and doc_id eq '{scope.document_id}'"
    if scope.kind == "owned":
        return f"owner_id eq '{scope.caller_id}'"
    if scope.kind == "owned_and_public":
        return (
            f"(owner_id eq '{scope.caller_id}' or owner_id eq '{PUBLIC_OWNER}' or owner_id eq null)"
        )
    raise ValueError(f"unknown scope: {scope.kind}")


def _index(name: str) -> SearchIndex:
    return SearchIndex(
        name=name,
        fields=[
            SimpleField(name="chunk_key", type=SearchFieldDataType.String, key=True),
            SimpleField(name="id", type=SearchFieldDataType.String, filterable=True),
            SearchableField(
                name="content",
                type=SearchFieldDataType.String,
                analyzer_name="fi.microsoft",
            ),
            SearchField(
                name="content_vector",
                type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                searchable=True,
                retrievable=False,
                vector_search_dimensions=1536,
                vector_search_profile_name="content-profile",
            ),
            SimpleField(name="doc_id", type=SearchFieldDataType.String, filterable=True),
            SearchableField(
                name="source_title",
                type=SearchFieldDataType.String,
                analyzer_name="fi.microsoft",
            ),
            SimpleField(name="page", type=SearchFieldDataType.Int32),
            SimpleField(name="section", type=SearchFieldDataType.String, filterable=True),
            SearchField(
                name="isin",
                type=SearchFieldDataType.Collection(SearchFieldDataType.String),
                filterable=True,
            ),
            SimpleField(name="language", type=SearchFieldDataType.String, filterable=True),
            SimpleField(name="owner_id", type=SearchFieldDataType.String, filterable=True),
        ],
        vector_search=VectorSearch(
            algorithms=[
                HnswAlgorithmConfiguration(
                    name="content-hnsw",
                    parameters=HnswParameters(metric=VectorSearchAlgorithmMetric.COSINE),
                )
            ],
            profiles=[
                VectorSearchProfile(
                    name="content-profile",
                    algorithm_configuration_name="content-hnsw",
                )
            ],
        ),
    )
