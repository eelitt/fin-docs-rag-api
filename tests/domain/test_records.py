from datetime import datetime, timezone

from fin_docs_rag.domain.records import (
    ADMIN_SUBJECT,
    Document,
    User,
    document_for_caller,
    mark_deleted,
    resolve_user,
    role_of,
)


WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)


class MemoryDocumentStore:
    def __init__(self) -> None:
        self._documents: dict[str, Document] = {}

    def add(self, document: Document) -> None:
        self._documents[document.id] = document

    def get(self, document_id: str, caller_id: str | None) -> Document | None:
        found = self._documents.get(document_id)
        if found is None:
            return None
        return document_for_caller(found, caller_id)


def _document(document_id: str, owner: str, predefined: bool) -> Document:
    return Document(
        id=document_id,
        owner=owner,
        name="doc",
        blob_location="blob",
        type="pdf",
        size=1,
        predefined=predefined,
        status="uploaded",
        stage="uploaded",
        created=WHEN,
        updated=WHEN,
    )


def test_caller_cannot_read_another_users_document_by_id():
    store = MemoryDocumentStore()
    store.add(_document("b-doc", "user-b", False))

    assert store.get("b-doc", "user-a") is None
    assert store.get("b-doc", "user-b") is not None


def test_shelf_document_is_readable_with_no_caller():
    store = MemoryDocumentStore()
    shelf = _document("shelf-doc", "", True)
    store.add(shelf)

    assert store.get("shelf-doc", None) == shelf
    assert store.get("shelf-doc", "user-a") == shelf


def test_the_admin_subject_is_admin_and_any_other_subject_is_basic():
    assert role_of(ADMIN_SUBJECT) == "admin"
    assert role_of("flrepds@gmail.com") == "basic"
    assert role_of("a@example.com") == "basic"
    assert role_of("") == "basic"


def test_a_missing_subject_is_not_a_user():
    assert resolve_user(None, None, "a@example.com", WHEN) is None
    assert resolve_user(None, "", "a@example.com", WHEN) is None
    assert resolve_user(None, "user-a", None, WHEN) is None
    assert resolve_user(None, "user-a", "", WHEN) is None


def test_a_subject_is_stored_once():
    created = resolve_user(None, "user-a", "a@example.com", WHEN)
    assert created == User("user-a", "a@example.com", WHEN)
    later = datetime(2026, 12, 2, tzinfo=timezone.utc)
    assert resolve_user(created, "user-a", "", later) == created
    assert resolve_user(created, "user-a", "other@example.com", later) == created


def test_owner_delete_marks_the_row_and_a_shelf_delete_does_not():
    owned = _document("own", "user-a", False)
    shelf = _document("shelf", "", True)
    later = datetime(2026, 12, 2, tzinfo=timezone.utc)
    marked = mark_deleted(owned, later)

    assert marked is not None
    assert marked.status == "deleted"
    assert marked.updated == later
    assert owned.status == "uploaded"
    assert mark_deleted(shelf, later) is None


def test_empty_owner_on_a_user_document_matches_nobody():
    store = MemoryDocumentStore()
    store.add(_document("orphan", "", False))

    assert store.get("orphan", None) is None
    assert store.get("orphan", "") is None
    assert store.get("orphan", "user-a") is None
