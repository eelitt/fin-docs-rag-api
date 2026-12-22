from collections.abc import Sequence

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import (
    HttpResponseError,
    ResourceNotFoundError,
    ServiceRequestError,
    ServiceResponseError,
)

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
from fin_docs_rag.domain.scope import PUBLIC_OWNER, SearchScope, index_row, scope_allows, shelf_scope
from fin_docs_rag.ports import DependencyFailure, DocumentStore, Searcher

_TRANSIENT_STATUS = frozenset({408, 429, 500, 502, 503, 504})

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
            results = _call(lambda: self._docs.upload_documents(list(documents[start : start + _UPLOAD_BATCH])))
            failed = [item for item in results if not item.succeeded]
            if failed:
                raise DependencyFailure("search")

    def replace_document(self, doc_id: str, documents: Sequence[dict]) -> None:
        if any(item["doc_id"] != doc_id for item in documents):
            raise ValueError("replace writes one document")
        self._delete_document(doc_id)
        if documents:
            self.upload(documents)

    def document_keys(self, doc_id: str) -> set[str]:
        _safe_id(doc_id, "doc filter contains a value that is not a document id")
        return _call(lambda: {
            hit["chunk_key"]
            for hit in self._docs.search(search_text="*", filter=f"doc_id eq '{doc_id}'", select=["chunk_key"])
        })

    def document_chunks(self, scope: SearchScope, limit: int) -> list[Chunk]:
        if scope.kind != "document":
            raise ValueError("a document scope is required")
        hits = _call(lambda: list(self._docs.search(
            search_text="*", filter=_owner_filter(scope), top=limit,
            select=["chunk_key", "id", "doc_id", "section", "page", "content", "source_title", "owner_id"],
        )))
        scoped = [hit for hit in hits if scope_allows(hit.get("owner_id"), hit["doc_id"], scope)]
        return [_chunk(hit) for hit in sorted(scoped, key=lambda hit: int(hit["chunk_key"].rsplit("_", 1)[1]))]

    def public_snapshot(self) -> list[dict]:
        fields = [
            "chunk_key", "id", "doc_id", "content", "source_title", "page", "section", "isin", "language",
            "source_publisher", "source_retrieved", "source_version",
        ]
        rows = _call(lambda: [
            {name: hit.get(name) for name in fields}
            for hit in self._docs.search(search_text="*", filter=f"owner_id eq '{PUBLIC_OWNER}'")
        ])
        return sorted(rows, key=lambda row: row["chunk_key"])

    def _delete_document(self, doc_id: str) -> None:
        _safe_id(doc_id, "doc filter contains a value that is not a document id")
        filt = f"doc_id eq '{doc_id}'"
        seen: set[str] = set()
        while True:
            found = _call(
                lambda: list(
                    self._docs.search(
                        search_text="*",
                        filter=filt,
                        top=_DELETE_PAGE,
                        select=["chunk_key"],
                    )
                )
            )
            keys = [hit["chunk_key"] for hit in found if hit["chunk_key"] not in seen]
            if not keys:
                return
            seen.update(keys)
            results = _call(lambda: self._docs.delete_documents([{"chunk_key": key} for key in keys]))
            failed = [item for item in results if not item.succeeded]
            if failed:
                raise DependencyFailure("search")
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
        hits = _call(
            lambda: list(
                self._docs.search(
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
                )
            )
        )
        return [_chunk(hit) for hit in hits]

    def ping(self) -> None:
        # Document query: Search Index Data Reader cannot call get_index.
        _call(lambda: next(iter(self._docs.search(search_text="*", top=1, select=["id"])), None))


class AuthorizedSearch:
    def __init__(self, search: Searcher, documents: DocumentStore | None) -> None:
        self._search = search
        self._documents = documents

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        hits = self._search.hybrid(query, vector, isin_filter, doc_ids, scope)
        allowed = scope or shelf_scope()
        hits = [hit for hit in hits if scope_allows(hit.owner_id, hit.doc_id, allowed)]
        private_ids = {hit.doc_id for hit in hits if hit.owner_id != PUBLIC_OWNER}
        active = set()
        if private_ids and self._documents is not None:
            try:
                active = self._documents.active_ids(allowed.caller_id, private_ids)
            except DependencyFailure:
                if allowed.kind != "owned_and_public":
                    raise
        return [hit for hit in hits if hit.owner_id == PUBLIC_OWNER or hit.doc_id in active]


def search_document(
    chunk: Chunk,
    vector: Sequence[float],
    title: str,
    isins: Sequence[str],
    language: str,
    index: int,
    owner_id: str,
) -> dict:
    return index_row(chunk, vector, title, isins, language, index, owner_id)


def _window(chunk_id: str) -> int:
    return int(chunk_id.rsplit(":", 1)[1])


def _chunk(hit) -> Chunk:
    return Chunk(
        id=hit["id"],
        doc_id=hit["doc_id"],
        section=hit["section"],
        page=int(hit["page"]),
        window=_window(hit["id"]),
        text=hit["content"],
        title=hit.get("source_title") or "",
        owner_id=hit.get("owner_id"),
        source_publisher=hit.get("source_publisher"),
        source_retrieved=hit.get("source_retrieved"),
        source_version=hit.get("source_version"),
    )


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
        return f"owner_id eq '{PUBLIC_OWNER}'"
    _safe_id(scope.caller_id or "", "owner filter contains a value that is not an owner id")
    if scope.kind == "document":
        _safe_id(scope.document_id or "", "doc filter contains a value that is not a document id")
        return f"owner_id eq '{scope.caller_id}' and doc_id eq '{scope.document_id}'"
    if scope.kind == "owned":
        return f"owner_id eq '{scope.caller_id}'"
    if scope.kind == "owned_and_public":
        return (
            f"(owner_id eq '{scope.caller_id}' or owner_id eq '{PUBLIC_OWNER}')"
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
            SimpleField(name="source_publisher", type=SearchFieldDataType.String),
            SimpleField(name="source_retrieved", type=SearchFieldDataType.String),
            SimpleField(name="source_version", type=SearchFieldDataType.String),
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


def _call(action):
    try:
        return action()
    except ResourceNotFoundError:
        raise
    except Exception as error:
        if isinstance(error, (ServiceRequestError, ServiceResponseError)) or (
            isinstance(error, HttpResponseError) and getattr(error, "status_code", None) in _TRANSIENT_STATUS
        ):
            raise DependencyFailure("search") from error
        raise
