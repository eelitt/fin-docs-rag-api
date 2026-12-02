from collections.abc import Sequence
from dataclasses import dataclass

from fin_docs_rag.domain.models import Chunk

PUBLIC_OWNER = "public"
_KINDS = ("shelf", "document", "owned", "owned_and_public")


@dataclass(frozen=True)
class SearchScope:
    kind: str
    caller_id: str | None = None
    document_id: str | None = None

    def __post_init__(self) -> None:
        if self.kind not in _KINDS:
            raise ValueError(f"unknown scope: {self.kind}")
        if self.kind == "shelf":
            if self.caller_id is not None or self.document_id is not None:
                raise ValueError("shelf scope has no caller")
            return
        if not self.caller_id or self.caller_id == PUBLIC_OWNER:
            raise ValueError("scope needs a caller")
        if self.kind == "document":
            if not self.document_id:
                raise ValueError("document scope needs a document")
            return
        if self.document_id is not None:
            raise ValueError("this scope has no document")


def shelf_scope() -> SearchScope:
    return SearchScope("shelf")


def document_scope(caller_id: str, document_id: str) -> SearchScope:
    return SearchScope("document", caller_id, document_id)


def owned_scope(caller_id: str) -> SearchScope:
    return SearchScope("owned", caller_id)


def owned_and_public_scope(caller_id: str) -> SearchScope:
    return SearchScope("owned_and_public", caller_id)


def scope_allows(owner_id: str | None, doc_id: str, scope: SearchScope) -> bool:
    # A missing owner is a shelf chunk that has not been tagged yet.
    public = owner_id == PUBLIC_OWNER or owner_id is None
    if scope.kind == "shelf":
        return public
    if scope.kind == "document":
        return owner_id == scope.caller_id and doc_id == scope.document_id
    if scope.kind == "owned":
        return owner_id == scope.caller_id
    if scope.kind == "owned_and_public":
        return owner_id == scope.caller_id or public
    raise ValueError(f"unknown scope: {scope.kind}")


def chunk_index_key(doc_id: str, index: int) -> str:
    if not doc_id or ":" in doc_id or index < 0:
        raise ValueError("document id and chunk index")
    return f"{doc_id}_{index}"


def index_row(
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


def reindex_keys(existing: dict[str, str], doc_id: str, count: int) -> dict[str, str]:
    if not doc_id or count < 0:
        raise ValueError("document id and chunk count")
    kept = {key: row_doc for key, row_doc in existing.items() if row_doc != doc_id}
    for index in range(count):
        kept[chunk_index_key(doc_id, index)] = doc_id
    return kept
