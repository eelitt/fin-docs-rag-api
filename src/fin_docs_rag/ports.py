from dataclasses import dataclass
from typing import Protocol

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.records import Document, User
from fin_docs_rag.domain.scope import SearchScope


class DependencyFailure(Exception):
    def __init__(self, message: str = "unavailable") -> None:
        super().__init__(message)
        self.trace: dict | None = None


@dataclass(frozen=True)
class ModelCall:
    prompt_id: str
    deployment: str
    model_version: str
    latency_ms: int
    input_tokens: int
    output_tokens: int
    attempts: int = 1
    attempt_records: tuple[tuple[int, int, int], ...] = ()


class Chat(Protocol):
    last_call: ModelCall | None

    def complete(self, prompt_id: str, payload: dict) -> dict: ...


class Embedder(Protocol):
    last_call: ModelCall | None

    def embed(self, text: str) -> list[float]: ...


class Searcher(Protocol):
    def hybrid(
        self,
        query: str,
        vector: list[float],
        isin_filter: list[str] | None,
        doc_ids: list[str] | None = None,
        scope: SearchScope | None = None,
    ) -> list[Chunk]: ...


class PromptSource(Protocol):
    def load(self, prompt_id: str) -> str: ...


class BlobStore(Protocol):
    def put(self, name: str, data: bytes) -> None: ...

    def get(self, name: str) -> bytes: ...

    def delete(self, name: str) -> None: ...


class Tracer(Protocol):
    def write(self, trace: dict) -> None: ...


class DocumentStore(Protocol):
    def add(self, document: Document) -> None: ...

    def get(self, document_id: str, caller_id: str | None) -> Document | None: ...

    def owned(self, caller_id: str) -> list[Document]: ...


class UserStore(Protocol):
    def add(self, user: User) -> None: ...

    def get(self, subject: str) -> User | None: ...
