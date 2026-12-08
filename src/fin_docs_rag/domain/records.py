from dataclasses import dataclass, replace
from datetime import datetime


ADMIN_SUBJECT = "ecec6852-0b39-4626-81ec-eaa7e89d8e72"


@dataclass(frozen=True)
class User:
    subject: str
    email: str
    created: datetime


@dataclass(frozen=True)
class Document:
    id: str
    owner: str
    name: str
    blob_location: str
    type: str
    size: int
    predefined: bool
    status: str
    stage: str
    created: datetime
    updated: datetime


@dataclass(frozen=True)
class Job:
    id: str
    document_id: str
    type: str
    status: str
    retry_count: int
    created: datetime
    updated: datetime
    error_code: str
    error_message: str
    owner: str
    trace_id: str


@dataclass(frozen=True)
class Stage:
    document_id: str
    name: str
    status: str
    measured_progress: float | None
    created: datetime
    updated: datetime


@dataclass(frozen=True)
class Event:
    document_id: str
    stage: str
    previous_status: str
    new_status: str
    message: str
    time: datetime


@dataclass(frozen=True)
class Analysis:
    document_id: str
    version: int
    status: str
    structured_result: dict
    time: datetime
    job_id: str = ""


@dataclass(frozen=True)
class Report:
    document_id: str
    analysis_version: int
    blob_location: str
    version: int
    time: datetime


@dataclass(frozen=True)
class RoleCall:
    role: str
    prompt_version: str
    tokens: int
    evidence_ids: tuple[str, ...]
    status: str
    latency_ms: int = 0
    pass_number: int | None = None
    deployment: str = ""
    model_version: str = ""
    input_tokens: int = 0
    output_tokens: int = 0


def role_of(subject: str) -> str:
    if subject == ADMIN_SUBJECT:
        return "admin"
    return "basic"


def resolve_user(
    existing: User | None,
    subject: str | None,
    email: str | None,
    created: datetime,
) -> User | None:
    if subject is None or subject == "":
        return None
    if existing is not None and existing.subject == subject:
        return existing
    if email is None or email == "":
        return None
    return User(subject, email, created)


def mark_deleted(document: Document, updated: datetime) -> Document | None:
    if document.predefined or document.owner == "":
        return None
    return replace(document, status="deleted", updated=updated)


def document_for_caller(document: Document, caller_id: str | None) -> Document | None:
    if document.predefined and document.owner == "":
        return document
    if document.owner == "" or caller_id != document.owner:
        return None
    return document
