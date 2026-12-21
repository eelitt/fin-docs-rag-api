from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.records import Analysis, Document, Job, Report, RoleCall, Stage, User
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

    def load(self, document_id: str) -> Document | None: ...

    def status_counts(self) -> dict[str, int]: ...


class UserStore(Protocol):
    def add(self, user: User) -> None: ...

    def get(self, subject: str) -> User | None: ...


class JobStore(Protocol):
    def record_event(self, job_id: str, execution: str, time: datetime, stage: str, kind: str, cause: str, details: dict) -> None: ...

    def history(self, job_id: str) -> list[dict]: ...

    def activity(self, failures: bool, q: str, status: str, stage: str, offset: int, limit: int) -> list[dict]: ...

    def metrics(self) -> dict: ...

    def add(self, job: Job) -> None: ...

    def get(self, job_id: str) -> Job | None: ...

    def for_document(self, document_id: str) -> list[Job]: ...

    def claim(self, job_id: str, worker_id: str, now: datetime, redelivered: bool = False) -> Job | None: ...

    def queue_if_unclaimed(self, job_id: str, now: datetime) -> Job | None: ...

    def stages(self, document_id: str) -> list[Stage]: ...

    def save_stage(self, stage: Stage) -> None: ...

    def drop_stages(self, document_id: str, names: tuple[str, ...]) -> None: ...

    def save_role(self, job_id: str, call: RoleCall) -> None: ...

    def roles(self, job_id: str) -> list[RoleCall]: ...

    def save_analysis(self, analysis: Analysis) -> None: ...

    def analyses(self, document_id: str) -> list[Analysis]: ...

    def save_report(self, report: Report) -> None: ...

    def reports(self, document_id: str) -> list[Report]: ...

    def save_scorer(self, job_id: str, copy: dict) -> None: ...

    def scorer(self, job_id: str) -> dict | None: ...

    def recent(self, limit: int) -> list[Job]: ...

    def failed(self, limit: int) -> list[Job]: ...

    def status_counts(self) -> dict[str, int]: ...

    def token_totals(self) -> dict[str, int]: ...

    def usage_rows(self) -> list[dict]: ...

    def models_for(self, job_ids: list[str]) -> dict[str, list[dict]]: ...

    def field_states(self) -> dict[str, int]: ...


class EvalLog(Protocol):
    def add_ask(self, trace: dict, now: datetime) -> None: ...

    def asks(self, limit: int) -> list[dict]: ...

    def add_run(self, suite: str, report: dict, now: datetime) -> None: ...

    def runs(self, limit: int, offset: int = 0) -> list[dict]: ...

    def run(self, run_id: int) -> dict | None: ...


class JobQueue(Protocol):
    def send(self, job_id: str) -> None: ...

    def renew(self, job_id: str) -> None: ...


class Index(Protocol):
    def replace_document(self, doc_id: str, documents: Sequence[dict]) -> None: ...


@dataclass(frozen=True)
class Delivery:
    job_id: str
    delivery_count: int = 0
    dead: bool = False
