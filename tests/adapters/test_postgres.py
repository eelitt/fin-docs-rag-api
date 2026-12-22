from datetime import datetime, timezone

import pytest
from psycopg import OperationalError

from fin_docs_rag.adapters.postgres import Database, PostgresDocuments, connect_stores
from fin_docs_rag.domain.records import Document
from fin_docs_rag.ports import DependencyFailure


class Broken:
    def __init__(self) -> None:
        self.closed = False

    def execute(self, _sql, _params=()):
        raise OperationalError("down")

    def close(self) -> None:
        self.closed = True


class Healthy:
    def execute(self, _sql, _params=()):
        return self

    def fetchone(self):
        return {"ok": 1}

    def commit(self) -> None:
        return None

    def close(self) -> None:
        return None


def test_a_dead_postgres_connection_is_replaced_before_the_next_read():
    broken = Broken()
    opened: list[Healthy] = []

    def connect():
        conn = Healthy()
        opened.append(conn)
        return conn

    db = Database(broken, connect)
    with pytest.raises(DependencyFailure):
        db.one("SELECT 1")
    assert broken.closed is True
    assert db.conn is opened[0]
    assert db.one("SELECT 1") == {"ok": 1}


def test_runtime_connects_lazily_and_verifies_the_database_hostname(monkeypatch):
    seen = []

    def connect(**kwargs):
        seen.append(kwargs)
        return Healthy()

    monkeypatch.setattr("fin_docs_rag.adapters.postgres.psycopg.connect", connect)
    stores = connect_stores("db.example", "documents", "web", "fake", "roots.pem")
    assert seen == []
    assert stores.db.one("SELECT 1") == {"ok": 1}
    assert seen[0]["host"] == "db.example"
    assert seen[0]["sslmode"] == "verify-full"
    assert seen[0]["sslrootcert"] == "roots.pem"


def test_a_document_upsert_leaves_a_deleted_row():
    seen = {}

    class Db:
        def run(self, sql, _params=()):
            seen["sql"] = sql

    when = datetime(2026, 12, 1, tzinfo=timezone.utc)
    PostgresDocuments(Db()).add(
        Document("doc", "owner", "name", "blob", "pdf", 1, False, "indexing", "index", when, when)
    )
    statement = seen["sql"]
    assert "ON CONFLICT (id) DO UPDATE SET" in statement
    assert "documents.status <> 'deleted' OR EXCLUDED.status = 'deleted'" in statement
