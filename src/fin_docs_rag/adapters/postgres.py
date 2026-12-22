import threading
from collections.abc import Callable
from pathlib import Path

import psycopg
from psycopg import InterfaceError, OperationalError
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from fin_docs_rag.ports import DependencyFailure
from fin_docs_rag.adapters import job_queries

from fin_docs_rag.domain.records import (
    Analysis,
    Document,
    Job,
    Report,
    RoleCall,
    Stage,
    User,
    document_for_caller,
)
from fin_docs_rag.domain.verify import walk_leaves


class Database:
    def __init__(self, conn, connect: Callable[[], object]) -> None:
        self.conn = conn
        self._connect = connect
        self._lock = threading.Lock()

    def migrate(self) -> None:
        sql = Path(__file__).with_name("migration.sql").read_text(encoding="utf-8")

        def apply() -> None:
            for statement in _statements(sql):
                self.conn.execute(statement)

        self._read(apply)

    def one(self, sql: str, params: tuple = ()) -> dict | None:
        return self._read(lambda: self.conn.execute(sql, params).fetchone())

    def many(self, sql: str, params: tuple = ()) -> list[dict]:
        return self._read(lambda: self.conn.execute(sql, params).fetchall())

    def run(self, sql: str, params: tuple = ()) -> None:
        self._read(lambda: self.conn.execute(sql, params))

    def _read(self, query):
        with self._lock:
            try:
                if self.conn is None:
                    self.conn = self._connect()
                result = query()
                self.conn.commit()
            except (OperationalError, InterfaceError) as error:
                if self.conn is not None:
                    self._reconnect()
                raise DependencyFailure("unavailable") from error
            except psycopg.Error:
                self.conn.rollback()
                raise
            return result

    def _reconnect(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass
        try:
            self.conn = self._connect()
        except Exception:
            self.conn = None


class Stores:
    def __init__(self, db: Database, users, documents, jobs, eval_log) -> None:
        self.db = db
        self.users = users
        self.documents = documents
        self.jobs = jobs
        self.eval = eval_log


def open_database(host: str, database: str, user: str, password: str, sslrootcert: str = "system") -> Database:
    def connect():
        return psycopg.connect(
            host=host,
            dbname=database,
            user=user,
            password=password,
            sslmode="verify-full",
            sslrootcert=sslrootcert,
            connect_timeout=10,
            row_factory=dict_row,
        )

    return Database(None, connect)


def connect_stores(host: str, database: str, user: str, password: str, sslrootcert: str = "system") -> Stores:
    db = open_database(host, database, user, password, sslrootcert)
    return Stores(db, PostgresUsers(db), PostgresDocuments(db), PostgresJobs(db), PostgresEval(db))


class PostgresUsers:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, user: User) -> None:
        self._db.run(
            """
            INSERT INTO users (subject, email, created)
            VALUES (%s, %s, %s)
            ON CONFLICT (subject) DO UPDATE SET email = EXCLUDED.email, created = EXCLUDED.created
            """,
            (user.subject, user.email, user.created),
        )

    def get(self, subject: str) -> User | None:
        row = self._db.one("SELECT subject, email, created FROM users WHERE subject = %s", (subject,))
        if row is None:
            return None
        return User(row["subject"], row["email"], row["created"])


class PostgresDocuments:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, document: Document) -> None:
        self._db.run(
            """
            INSERT INTO documents (
                id, owner, name, blob_location, type, size, predefined, status, stage, created, updated
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                owner = EXCLUDED.owner,
                name = EXCLUDED.name,
                blob_location = EXCLUDED.blob_location,
                type = EXCLUDED.type,
                size = EXCLUDED.size,
                predefined = EXCLUDED.predefined,
                status = EXCLUDED.status,
                stage = EXCLUDED.stage,
                created = EXCLUDED.created,
                updated = EXCLUDED.updated
            WHERE documents.status <> 'deleted' OR EXCLUDED.status = 'deleted'
            """,
            _document_values(document),
        )

    def get(self, document_id: str, caller_id: str | None) -> Document | None:
        found = self.load(document_id)
        if found is None:
            return None
        return document_for_caller(found, caller_id)

    def owned(self, caller_id: str) -> list[Document]:
        rows = self._db.many(
            """
            SELECT id, owner, name, blob_location, type, size, predefined, status, stage, created, updated
            FROM documents
            WHERE owner = %s AND predefined = false
            """,
            (caller_id,),
        )
        return [_document(row) for row in rows]

    def status_counts(self) -> dict[str, int]:
        rows = self._db.many("SELECT status, COUNT(*) AS n FROM documents GROUP BY status")
        return {row["status"]: int(row["n"]) for row in rows}

    def active_ids(self, caller_id: str, document_ids: set[str]) -> set[str]:
        rows = self._db.many(
            """SELECT id FROM documents
               WHERE owner = %s AND id = ANY(%s) AND NOT predefined AND status <> 'deleted'""",
            (caller_id, sorted(document_ids)),
        )
        return {row["id"] for row in rows}

    def delete_and_enqueue(self, document_id: str, caller_id: str, now) -> str | None:
        row = self._db.one(
            """
            WITH tombstone AS (
                UPDATE documents
                SET status = 'deleted',
                    updated = CASE WHEN status = 'deleted' THEN updated ELSE %s END
                WHERE id = %s AND owner = %s AND NOT predefined
                RETURNING id
            ), intent AS (
                INSERT INTO jobs (
                    id, document_id, type, status, retry_count, created, updated,
                    error_code, error_message, owner, trace_id
                )
                SELECT 'delete:' || id, id, 'delete', 'queued', 0, %s, %s, '', '', '', ''
                FROM tombstone
                ON CONFLICT (id) DO NOTHING
            )
            SELECT 'delete:' || id AS job_id FROM tombstone
            """,
            (now, document_id, caller_id, now, now),
        )
        return None if row is None else row["job_id"]

    def load(self, document_id: str) -> Document | None:
        row = self._db.one(
            """
            SELECT id, owner, name, blob_location, type, size, predefined, status, stage, created, updated
            FROM documents WHERE id = %s
            """,
            (document_id,),
        )
        if row is None:
            return None
        return _document(row)


class PostgresJobs:
    def __init__(self, db: Database) -> None:
        self._db = db

    def pending_cleanup_ids(self) -> list[str]:
        rows = self._db.many(
            """UPDATE jobs SET updated = CURRENT_TIMESTAMP
               WHERE id IN (
                   SELECT id FROM jobs
                   WHERE type = 'delete' AND status = 'queued'
                     AND updated <= CURRENT_TIMESTAMP - INTERVAL '1 minute'
                   ORDER BY updated, id LIMIT 20 FOR UPDATE SKIP LOCKED
               ) RETURNING id"""
        )
        return [row["id"] for row in rows]

    def finish_cleanup(self, job: Job, now) -> None:
        self._db.run(
            """WITH deleted_analyses AS (
                   DELETE FROM analyses WHERE document_id = %s
               ), deleted_reports AS (
                   DELETE FROM reports WHERE document_id = %s
               ), deleted_scorer AS (
                   DELETE FROM scorer_copies WHERE job_id IN (SELECT id FROM jobs WHERE document_id = %s)
               ), cleared_evidence AS (
                   UPDATE role_calls SET evidence_ids = '{}'
                   WHERE job_id IN (SELECT id FROM jobs WHERE document_id = %s)
               )
               UPDATE jobs SET status = 'completed', updated = %s WHERE id = %s""",
            (job.document_id, job.document_id, job.document_id, job.document_id, now, job.id),
        )

    def record_event(self, job_id, execution, time, stage, kind, cause, details):
        self._db.run(
            '''INSERT INTO job_events (job_id, execution, time, stage, kind, cause, details)
               VALUES (%s, %s, %s, %s, %s, %s, %s)''',
            (job_id, execution, time, stage, kind, cause, Jsonb(details)),
        )

    def history(self, job_id):
        return self._db.many(
            '''SELECT id, execution, time, stage, kind, cause, details
               FROM job_events WHERE job_id = %s ORDER BY id''', (job_id,)
        )

    def activity(self, failures, q, status, stage, offset, limit):
        return job_queries.activity(self._db, failures, q, status, stage, offset, limit)

    def metrics(self):
        return job_queries.metrics(self._db)

    def add(self, job: Job) -> None:
        self._db.run(
            """
            INSERT INTO jobs (
                id, document_id, type, status, retry_count, created, updated,
                error_code, error_message, owner, trace_id
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                document_id = EXCLUDED.document_id,
                type = EXCLUDED.type,
                status = EXCLUDED.status,
                retry_count = EXCLUDED.retry_count,
                created = EXCLUDED.created,
                updated = EXCLUDED.updated,
                error_code = EXCLUDED.error_code,
                error_message = EXCLUDED.error_message,
                owner = EXCLUDED.owner,
                trace_id = EXCLUDED.trace_id
            """,
            (
                job.id,
                job.document_id,
                job.type,
                job.status,
                job.retry_count,
                job.created,
                job.updated,
                job.error_code,
                job.error_message,
                job.owner,
                job.trace_id,
            ),
        )

    def get(self, job_id: str) -> Job | None:
        row = self._db.one(
            """
            SELECT id, document_id, type, status, retry_count, created, updated,
                   error_code, error_message, owner, trace_id
            FROM jobs WHERE id = %s
            """,
            (job_id,),
        )
        if row is None:
            return None
        return _job(row)

    def for_document(self, document_id: str) -> list[Job]:
        rows = self._db.many(
            """
            SELECT id, document_id, type, status, retry_count, created, updated,
                   error_code, error_message, owner, trace_id
            FROM jobs WHERE document_id = %s
            """,
            (document_id,),
        )
        return [_job(row) for row in rows]

    def claim(self, job_id: str, worker_id: str, now, redelivered: bool = False) -> Job | None:
        row = self._db.one(
            """
            UPDATE jobs
            SET owner = %s,
                status = 'running',
                retry_count = CASE
                    WHEN status IN ('failed', 'running') THEN retry_count + 1
                    ELSE retry_count
                END,
                updated = %s
            WHERE id = %s AND (
                (owner = '' AND status IN ('queued', 'failed'))
                OR (%s AND status = 'running')
            )
            RETURNING id, document_id, type, status, retry_count, created, updated,
                      error_code, error_message, owner, trace_id
            """,
            (worker_id, now, job_id, redelivered),
        )
        if row is None:
            return None
        return _job(row)

    def queue_if_unclaimed(self, job_id: str, now) -> Job | None:
        row = self._db.one(
            """
            UPDATE jobs
            SET status = 'queued',
                error_code = '',
                error_message = '',
                updated = %s
            WHERE id = %s AND status = 'failed' AND owner = ''
            RETURNING id, document_id, type, status, retry_count, created, updated,
                      error_code, error_message, owner, trace_id
            """,
            (now, job_id),
        )
        if row is None:
            return None
        return _job(row)

    def stages(self, document_id: str) -> list:
        rows = self._db.many(
            """
            SELECT document_id, name, status, measured_progress, created, updated
            FROM stages WHERE document_id = %s
            """,
            (document_id,),
        )
        return [_stage(row) for row in rows]

    def save_stage(self, stage) -> None:
        self._db.run(
            """
            INSERT INTO stages (document_id, name, status, measured_progress, created, updated)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (document_id, name) DO UPDATE SET
                status = EXCLUDED.status,
                measured_progress = EXCLUDED.measured_progress,
                created = EXCLUDED.created,
                updated = EXCLUDED.updated
            """,
            (
                stage.document_id,
                stage.name,
                stage.status,
                stage.measured_progress,
                stage.created,
                stage.updated,
            ),
        )

    def drop_stages(self, document_id: str, names: tuple[str, ...]) -> None:
        self._db.run(
            "DELETE FROM stages WHERE document_id = %s AND name = ANY(%s)",
            (document_id, list(names)),
        )

    def save_role(self, job_id: str, call: RoleCall) -> None:
        self._db.run(
            """
            INSERT INTO role_calls (
                job_id, role, prompt_version, tokens, evidence_ids, status, latency_ms, pass_number,
                deployment, model_version, input_tokens, output_tokens, time
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NOW())
            """,
            (
                job_id,
                call.role,
                call.prompt_version,
                call.tokens,
                list(call.evidence_ids),
                call.status,
                call.latency_ms,
                call.pass_number,
                call.deployment,
                call.model_version,
                call.input_tokens,
                call.output_tokens,
            ),
        )

    def roles(self, job_id: str) -> list[RoleCall]:
        rows = self._db.many(
            """
            SELECT role, prompt_version, tokens, evidence_ids, status, latency_ms, pass_number,
                   deployment, model_version, input_tokens, output_tokens
            FROM role_calls WHERE job_id = %s ORDER BY id
            """,
            (job_id,),
        )
        return [
            RoleCall(
                row["role"],
                row["prompt_version"],
                row["tokens"],
                tuple(row["evidence_ids"]),
                row["status"],
                row["latency_ms"],
                row["pass_number"],
                row["deployment"],
                row["model_version"],
                row["input_tokens"],
                row["output_tokens"],
            )
            for row in rows
        ]

    def save_analysis(self, analysis: Analysis) -> None:
        self._db.run(
            """
            INSERT INTO analyses (document_id, version, status, structured_result, time, job_id)
            SELECT d.id, %s, %s, %s, %s, %s
            FROM documents d WHERE d.id = %s AND d.status <> 'deleted' FOR UPDATE
            ON CONFLICT (document_id, version) DO UPDATE SET
                status = EXCLUDED.status,
                structured_result = EXCLUDED.structured_result,
                time = EXCLUDED.time,
                job_id = EXCLUDED.job_id
            """,
            (
                analysis.version,
                analysis.status,
                Jsonb(analysis.structured_result),
                analysis.time,
                analysis.job_id,
                analysis.document_id,
            ),
        )

    def analyses(self, document_id: str) -> list[Analysis]:
        rows = self._db.many(
            """
            SELECT document_id, version, status, structured_result, time, job_id
            FROM analyses WHERE document_id = %s
            """,
            (document_id,),
        )
        return [
            Analysis(
                row["document_id"],
                row["version"],
                row["status"],
                row["structured_result"],
                row["time"],
                row["job_id"],
            )
            for row in rows
        ]

    def save_report(self, report: Report) -> None:
        self._db.run(
            """
            INSERT INTO reports (document_id, analysis_version, blob_location, version, time)
            SELECT d.id, %s, %s, %s, %s
            FROM documents d WHERE d.id = %s AND d.status <> 'deleted' FOR UPDATE
            ON CONFLICT (document_id, version) DO UPDATE SET
                analysis_version = EXCLUDED.analysis_version,
                blob_location = EXCLUDED.blob_location,
                time = EXCLUDED.time
            """,
            (report.analysis_version, report.blob_location, report.version, report.time, report.document_id),
        )

    def reports(self, document_id: str) -> list[Report]:
        rows = self._db.many(
            """
            SELECT document_id, analysis_version, blob_location, version, time
            FROM reports WHERE document_id = %s
            """,
            (document_id,),
        )
        return [
            Report(row["document_id"], row["analysis_version"], row["blob_location"], row["version"], row["time"])
            for row in rows
        ]

    def save_scorer(self, job_id: str, copy: dict) -> None:
        self._db.run(
            """
            INSERT INTO scorer_copies (job_id, copy)
            VALUES (%s, %s)
            ON CONFLICT (job_id) DO UPDATE SET copy = EXCLUDED.copy
            """,
            (job_id, Jsonb(copy)),
        )

    def scorer(self, job_id: str) -> dict | None:
        row = self._db.one("SELECT copy FROM scorer_copies WHERE job_id = %s", (job_id,))
        if row is None:
            return None
        return row["copy"]

    def recent(self, limit: int) -> list[Job]:
        return [_job(row) for row in self._db.many(_JOBS_RECENT, (limit,))]

    def failed(self, limit: int) -> list[Job]:
        return [_job(row) for row in self._db.many(_JOBS_FAILED, (limit,))]

    def status_counts(self) -> dict[str, int]:
        rows = self._db.many("SELECT status, COUNT(*) AS n FROM jobs WHERE type <> 'delete' GROUP BY status")
        return {row["status"]: int(row["n"]) for row in rows}

    def token_totals(self) -> dict[str, int]:
        rows = self._db.many("SELECT role, COALESCE(SUM(tokens), 0) AS n FROM role_calls GROUP BY role")
        return {row["role"]: int(row["n"]) for row in rows}

    def usage_rows(self) -> list[dict]:
        rows = self._db.many(
            """
            SELECT
                (COALESCE(c.time, j.updated) AT TIME ZONE 'UTC')::date AS day,
                COALESCE(d.owner, '') AS subject,
                c.role,
                c.deployment,
                c.model_version,
                COALESCE(SUM(c.input_tokens), 0) AS input_tokens,
                COALESCE(SUM(c.output_tokens), 0) AS output_tokens,
                COUNT(*) AS calls
            FROM role_calls AS c
            JOIN jobs AS j ON j.id = c.job_id
            LEFT JOIN documents AS d ON d.id = j.document_id
            GROUP BY 1, 2, 3, 4, 5
            ORDER BY 1
            """
        )
        return [
            {
                "day": row["day"],
                "subject": row["subject"],
                "role": row["role"],
                "deployment": row["deployment"],
                "model_version": row["model_version"],
                "input_tokens": int(row["input_tokens"]),
                "output_tokens": int(row["output_tokens"]),
                "calls": int(row["calls"]),
            }
            for row in rows
        ]

    def models_for(self, job_ids: list[str]) -> dict[str, list[dict]]:
        if not job_ids:
            return {}
        rows = self._db.many(
            """
            SELECT DISTINCT job_id, deployment, model_version
            FROM role_calls
            WHERE job_id = ANY(%s) AND role <> 'embed' AND deployment <> ''
            ORDER BY job_id, deployment, model_version
            """,
            (list(job_ids),),
        )
        found: dict[str, list[dict]] = {}
        for row in rows:
            found.setdefault(row["job_id"], []).append(
                {"deployment": row["deployment"], "model_version": row["model_version"]}
            )
        return found

    def field_states(self) -> dict[str, int]:
        rows = self._db.many(
            """
            SELECT DISTINCT ON (document_id) structured_result
            FROM analyses
            ORDER BY document_id, version DESC
            """
        )
        counts = {"stated": 0, "not_stated": 0, "not_extracted": 0}
        for row in rows:
            for _path, cell in walk_leaves(row["structured_result"]):
                state = cell.get("state")
                if state in counts:
                    counts[state] += 1
        return counts


_JOB_COLUMNS = """
    id, document_id, type, status, retry_count, created, updated,
    error_code, error_message, owner, trace_id
"""
_JOBS_RECENT = f"SELECT {_JOB_COLUMNS} FROM jobs ORDER BY updated DESC LIMIT %s"
_JOBS_FAILED = f"SELECT {_JOB_COLUMNS} FROM jobs WHERE status = 'failed' ORDER BY updated DESC LIMIT %s"


class PostgresEval:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add_ask(self, trace: dict, now) -> None:
        self._db.run(
            "INSERT INTO ask_traces (time, trace) VALUES (%s, %s)",
            (now, Jsonb(trace)),
        )

    def prune_asks(self) -> None:
        self._db.run("DELETE FROM ask_traces WHERE time < CURRENT_TIMESTAMP - INTERVAL '30 days'")

    def asks(self, limit: int) -> list[dict]:
        rows = self._db.many(
            """SELECT id, time, trace FROM ask_traces
               WHERE time >= CURRENT_TIMESTAMP - INTERVAL '30 days' ORDER BY id DESC LIMIT %s""",
            (limit,),
        )
        return [{"id": row["id"], "time": row["time"], "trace": row["trace"]} for row in rows]

    def add_run(self, suite: str, report: dict, now) -> None:
        self._db.run(
            "INSERT INTO eval_runs (suite, time, ok, report) VALUES (%s, %s, %s, %s)",
            (suite, now, bool(report.get("ok")), Jsonb(report)),
        )

    def runs(self, limit: int, offset: int = 0) -> list[dict]:
        rows = self._db.many(
            "SELECT id, suite, time, ok, report FROM eval_runs ORDER BY id DESC LIMIT %s OFFSET %s",
            (limit, offset,),
        )
        return [_run_row(row) for row in rows]

    def run(self, run_id: int) -> dict | None:
        row = self._db.one(
            "SELECT id, suite, time, ok, report FROM eval_runs WHERE id = %s",
            (run_id,),
        )
        if row is None:
            return None
        return _run_row(row)


def _run_row(row: dict) -> dict:
    return {
        "id": row["id"],
        "suite": row["suite"],
        "time": row["time"],
        "ok": row["ok"],
        "report": row["report"],
    }


def _statements(sql: str) -> list[str]:
    return [part.strip() for part in sql.split(";") if part.strip()]


def _document_values(document: Document) -> tuple:
    return (
        document.id,
        document.owner,
        document.name,
        document.blob_location,
        document.type,
        document.size,
        document.predefined,
        document.status,
        document.stage,
        document.created,
        document.updated,
    )


def _document(row: dict) -> Document:
    return Document(
        id=row["id"],
        owner=row["owner"],
        name=row["name"],
        blob_location=row["blob_location"],
        type=row["type"],
        size=row["size"],
        predefined=row["predefined"],
        status=row["status"],
        stage=row["stage"],
        created=row["created"],
        updated=row["updated"],
    )


def _job(row: dict) -> Job:
    return Job(
        id=row["id"],
        document_id=row["document_id"],
        type=row["type"],
        status=row["status"],
        retry_count=row["retry_count"],
        created=row["created"],
        updated=row["updated"],
        error_code=row["error_code"],
        error_message=row["error_message"],
        owner=row["owner"],
        trace_id=row["trace_id"],
    )


def _stage(row: dict) -> Stage:
    return Stage(
        document_id=row["document_id"],
        name=row["name"],
        status=row["status"],
        measured_progress=row["measured_progress"],
        created=row["created"],
        updated=row["updated"],
    )
