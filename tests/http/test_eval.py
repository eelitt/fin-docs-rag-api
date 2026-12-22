from datetime import datetime, timezone

from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import ADMIN_SUBJECT, Analysis, Document, Job, RoleCall, Stage, User
from fin_docs_rag.http.app import create_app

WHEN = datetime(2026, 12, 6, tzinfo=timezone.utc)
ADMIN = {"x-subject": ADMIN_SUBJECT, "x-email": "flrepds@gmail.com"}
BASIC = {"x-subject": "basic", "x-email": "a@example.com"}


class Users:
    def __init__(self) -> None:
        self.rows = {}

    def add(self, user) -> None:
        self.rows[user.subject] = user

    def get(self, subject):
        return self.rows.get(subject)


class Documents:
    def __init__(self) -> None:
        self.rows = {
            "doc-1": Document(
                "doc-1", "basic", "kid.pdf", "doc-1.pdf", "pdf", 1, False, "failed", "index", WHEN, WHEN
            )
        }

    def status_counts(self):
        return {"failed": 1}

    def load(self, document_id):
        return self.rows.get(document_id)


class Jobs:
    def __init__(self) -> None:
        self.job = Job("job-1", "doc-1", "index", "failed", 1, WHEN, WHEN, "search", "search down", "", "trace-1")

    def failed(self, limit):
        return [self.job][:limit]

    def recent(self, limit):
        return [self.job][:limit]

    def status_counts(self):
        return {"failed": 1}

    def token_totals(self):
        return {"analysis": 4}

    def usage_rows(self):
        return []

    def models_for(self, job_ids):
        return {}

    def field_states(self):
        return {"stated": 1, "not_stated": 0, "not_extracted": 1}

    def get(self, job_id):
        return self.job if job_id == self.job.id else None

    def stages(self, document_id):
        return [Stage(document_id, "index", "failed", None, WHEN, WHEN)]

    def roles(self, job_id):
        return [RoleCall("analysis", "analysis_v1", 4, ("doc-1:costs:1:0",), "ok", 12, 1)]

    def scorer(self, job_id):
        return {"dropped": [{"field": "ongoing_charge"}], "analysis": {}}

    def analyses(self, document_id):
        return [
            Analysis(
                document_id,
                1,
                "checked",
                {"ongoing_charge": {"state": "not_extracted"}, "isin": {"state": "stated", "quote": "FI", "number": None}},
                WHEN,
                "job-1",
            )
        ]


class EvalLog:
    def __init__(self) -> None:
        self.rows = []
        self.stored = []

    def add_ask(self, trace, now) -> None:
        self.rows.append(trace)

    def asks(self, limit):
        return [{"id": 1, "time": WHEN, "trace": trace} for trace in self.rows[:limit]]

    def runs(self, limit, offset=0):
        return self.stored[offset:offset+limit]

    def run(self, run_id):
        for row in self.stored:
            if row["id"] == run_id:
                return row
        return None


def _sign_in(headers):
    subject = headers.get("x-subject")
    if not subject:
        return None
    return subject, headers.get("x-email") or ""


def _ask(envelope):
    return Answer(
        envelope.request_id,
        None,
        "Noted.",
        (),
        (),
        (),
        {
            "question": envelope.question,
            "request_id": envelope.request_id,
            "reason": None,
            "latency_ms": 3,
            "total_tokens": 2,
            "cost_usd": 0.0,
            "route": {"intent": "fact"},
            "kept": ["chunk-1"],
            "chunk_ids": ["chunk-0", "chunk-1"],
            "draft": {"drop": "quote not in the chunk"},
            "children": [
                {
                    "name": "router",
                    "prompt_id": "router_v1",
                    "deployment": "gpt",
                    "model_version": "1",
                    "latency_ms": 1,
                    "input_tokens": 2,
                    "output_tokens": 3,
                }
            ],
        },
    )


def _client(users: Users | None = None, documents=None, jobs=None):
    log = EvalLog()
    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=_ask,
        sign_in=_sign_in,
        users=Users() if users is None else users,
        documents=Documents() if documents is None else documents,
        jobs=Jobs() if jobs is None else jobs,
        eval_log=log,
        clock=lambda: WHEN,
        static_dir=None,
    )
    return TestClient(app), log


def test_the_role_follows_the_subject_not_the_email_on_this_token():
    users = Users()
    users.add(User(ADMIN_SUBJECT, "old@example.com", WHEN))
    client, _log = _client(users)
    with client:
        me = client.get("/me", headers={"x-subject": ADMIN_SUBJECT, "x-email": "other@example.com"})
        other = client.get("/me", headers={"x-subject": "someone", "x-email": "flrepds@gmail.com"})
        overview = client.get("/eval/overview", headers={"x-subject": ADMIN_SUBJECT, "x-email": "other@example.com"})
        refused = client.get("/eval/overview", headers={"x-subject": "someone", "x-email": "flrepds@gmail.com"})
    assert me.json() == {"email": "other@example.com", "role": "admin"}
    assert other.json() == {"email": "flrepds@gmail.com", "role": "basic"}
    assert overview.status_code == 200
    assert refused.status_code == 403
    assert users.get(ADMIN_SUBJECT).email == "old@example.com"


def test_eval_routes_are_admin_only_and_an_ask_trace_drops_the_question():
    client, log = _client()
    with client:
        anonymous = client.get("/eval/overview")
        basic = client.get("/eval/overview", headers=BASIC)
        me = client.get("/me", headers=ADMIN)
        asked = client.post("/ask", json={"question": "Mikä on juokseva kulu?"})
        overview = client.get("/eval/overview", headers=ADMIN)
        detail = client.get("/eval/jobs/job-1", headers=ADMIN)
    assert anonymous.status_code == 401
    assert basic.status_code == 403
    assert basic.json() == {"error": "forbidden"}
    assert me.json() == {"email": "flrepds@gmail.com", "role": "admin"}
    assert "route" not in asked.json()["trace"]
    assert "question" not in log.rows[0]
    assert log.rows[0]["actor"] == "public"
    assert "actor" not in asked.json()["trace"]
    assert log.rows[0]["route"]["intent"] == "fact"
    assert overview.status_code == 200
    body = overview.json()
    assert body["documents"] == {"failed": 1}
    assert body["tokens"] == {"analysis": 4}
    assert body["fields"]["not_extracted"] == 1
    assert body["failures"][0]["name"] == "kid.pdf"
    assert body["failures"][0]["error_code"] == "search"
    assert body["asks"][0]["kept"] == ["chunk-1"]
    assert body["asks"][0]["chunk_ids"] == ["chunk-0", "chunk-1"]
    assert body["asks"][0]["actor"] == "public"
    assert body["asks"][0]["request_id"] == asked.json()["request_id"]
    assert body["asks"][0]["time"]
    assert body["asks"][0]["children"][0]["deployment"] == "gpt"
    assert body["asks"][0]["children"][0]["model_version"] == "1"
    assert body["asks"][0]["children"][0]["input_tokens"] == 2
    assert body["asks"][0]["children"][0]["output_tokens"] == 3
    assert "question" not in body["asks"][0]
    assert detail.status_code == 200
    assert detail.json()["roles"][0]["latency_ms"] == 12
    assert detail.json()["roles"][0]["pass_number"] == 1
    assert detail.json()["fields"][0]["state"] == "not_extracted"


def test_a_failed_job_explains_itself_in_plain_words():
    documents = Documents()
    documents.rows["doc-1"] = Document(
        "doc-1", "basic", "kid.pdf", "doc-1.pdf", "pdf", 1, False, "failed", "analysis", WHEN, WHEN
    )
    old = Jobs()
    old.job = Job("job-1", "doc-1", "index", "failed", 0, WHEN, WHEN, "rejected", "rejected", "", "trace-1")
    old.calls = [RoleCall("analysis", "analysis_v1", 1, (), "ok") for _ in range(3)]
    stored = Jobs()
    stored.job = Job(
        "job-1",
        "doc-1",
        "index",
        "failed",
        0,
        WHEN,
        WHEN,
        "rejected",
        "The model sent the field ongoing_charge twice.",
        "",
        "trace-1",
    )
    schema = Jobs()
    schema.job = Job(
        "job-1",
        "doc-1",
        "index",
        "failed",
        0,
        WHEN,
        WHEN,
        "unavailable",
        "The model reply did not match the required format, including after one retry.",
        "",
        "trace-1",
    )

    old.roles = lambda job_id: old.calls
    old_client, _log = _client(documents=documents, jobs=old)
    stored_client, _log = _client(documents=documents, jobs=stored)
    schema_client, _log = _client(documents=documents, jobs=schema)
    with old_client:
        overview = old_client.get("/eval/overview", headers=ADMIN)
        detail = old_client.get("/eval/jobs/job-1", headers=ADMIN)
    with stored_client:
        kept = stored_client.get("/eval/jobs/job-1", headers=ADMIN)
    with schema_client:
        formatted = schema_client.get("/eval/jobs/job-1", headers=ADMIN)
    assert overview.json()["failures"][0]["reason"] == (
        "The analysis stage rejected the model output. The exact check was not saved."
    )
    assert detail.json()["job"]["reason"] == (
        "The analysis stage rejected the model output after analysis call 3. The exact check was not saved."
    )
    assert kept.json()["job"]["reason"] == "The model sent the field ongoing_charge twice."
    assert formatted.json()["job"]["reason"] == (
        "The model reply did not match the required format, including after one retry."
    )


def test_a_failed_run_summary_names_the_pass_rule_and_the_first_miss():
    client, log = _client()
    log.stored = [
        {
            "id": 7,
            "suite": "upload",
            "time": WHEN,
            "ok": False,
            "report": {
                "git_sha": "abc",
                "deployment": "gpt",
                "model_version": "1",
                "answered_when_absent": 1,
                "abstained_when_present": 0,
                "misses": [{"id": "happy.ongoing_charge", "phase": "analysis"}],
            },
        },
        {
            "id": 8,
            "suite": "shelf",
            "time": WHEN,
            "ok": False,
            "report": {"failures": [{"id": "fee", "errors": ["number does not match"]}]},
        },
    ]
    with client:
        overview = client.get("/eval/overview", headers=ADMIN)
        detail = client.get("/eval/runs/7", headers=ADMIN)
    upload, shelf = overview.json()["runs"]
    assert upload["answered_when_absent"] == 1
    assert upload["abstained_when_present"] == 0
    assert upload["first_miss"] == "happy.ongoing_charge"
    assert "answered_when_absent" not in shelf
    assert shelf["first_miss"] == "fee"
    assert detail.json()["first_miss"] == "happy.ongoing_charge"


def test_a_stored_user_mail_placeholder_is_replaced_and_the_job_shows_the_address():
    users = Users()
    users.add(User("basic", "user.mail", WHEN))
    client, _log = _client(users)
    with client:
        me = client.get("/me", headers=BASIC)
        overview = client.get("/eval/overview", headers=ADMIN)
    assert me.json()["email"] == "a@example.com"
    assert users.get("basic").email == "a@example.com"
    assert overview.json()["recent_jobs"][0]["actor"] == "a@example.com"


def test_a_job_names_the_uploader_and_a_shelf_job_stays_public():
    users = Users()
    users.add(User("basic", "a@example.com", WHEN))
    documents = Documents()
    documents.rows["doc-2"] = Document(
        "doc-2", "", "shelf.pdf", "doc-2.pdf", "pdf", 1, True, "completed", "report", WHEN, WHEN
    )
    documents.rows["doc-3"] = Document(
        "doc-3", "no-such", "other.pdf", "doc-3.pdf", "pdf", 1, False, "failed", "index", WHEN, WHEN
    )
    jobs = Jobs()
    shelf = Job("job-2", "doc-2", "index", "completed", 0, WHEN, WHEN, "", "", "", "trace-2")
    unknown = Job("job-3", "doc-3", "index", "failed", 0, WHEN, WHEN, "", "", "", "trace-3")
    jobs.recent = lambda limit: [jobs.job, shelf, unknown][:limit]
    jobs.failed = lambda limit: [jobs.job, unknown][:limit]
    client, _log = _client(users, documents, jobs)
    with client:
        overview = client.get("/eval/overview", headers=ADMIN)
        detail = client.get("/eval/jobs/job-1", headers=ADMIN)
    owned, public, missing = overview.json()["recent_jobs"]
    assert owned["actor"] == "a@example.com"
    assert public["actor"] == "public"
    assert missing["actor"] == "no-such"
    assert overview.json()["failures"][0]["actor"] == "a@example.com"
    assert detail.json()["actor"] == "a@example.com"


def test_a_scoped_ask_records_the_subject_and_the_page_shows_the_email():
    users = Users()
    users.add(User("person", "person@example.com", WHEN))
    client, log = _client(users)
    with client:
        asked = client.post(
            "/ask",
            json={"question": "Mikä on juokseva kulu?", "scope": "owned"},
            headers={"x-subject": "person", "x-email": "person@example.com"},
        )
        overview = client.get("/eval/overview", headers=ADMIN)
    assert asked.status_code == 200
    assert "actor" not in asked.json()["trace"]
    assert log.rows[0]["actor"] == "person"
    assert not {"route", "draft", "kept", "chunk_ids", "instrument_ids"} & log.rows[0].keys()
    assert overview.json()["asks"][0]["chunk_ids"] == []
    assert "question" not in log.rows[0]
    assert overview.json()["asks"][0]["actor"] == "person@example.com"


def test_checked_fields_belong_to_the_job_that_wrote_them():
    jobs = Jobs()
    jobs.analyses = lambda document_id: [
        Analysis(
            "doc-1",
            1,
            "checked",
            {"isin": {"state": "stated", "quote": "FI", "number": None}},
            WHEN,
            "job-1",
        ),
        Analysis(
            "doc-1",
            2,
            "checked",
            {"isin": {"state": "not_extracted"}},
            WHEN,
            "",
        ),
        Analysis(
            "doc-1",
            3,
            "checked",
            {"isin": {"state": "not_stated"}},
            WHEN,
            "job-2",
        ),
    ]
    client, _log = _client(jobs=jobs)
    with client:
        detail = client.get("/eval/jobs/job-1", headers=ADMIN)
    assert detail.json()["fields"] == [
        {"path": "isin", "state": "stated"}
    ]


def test_usage_fills_the_quiet_day_prices_embed_apart_from_chat_and_leaves_a_blank_model_unrecorded():
    users = Users()
    users.add(User("basic", "a@example.com", WHEN))
    users.add(User("other", "other@example.com", WHEN))
    later = datetime(2026, 12, 8, 15, tzinfo=timezone.utc)
    jobs = Jobs()
    named = Job("job-2", "doc-1", "index", "completed", 0, later, later, "", "", "", "trace-2")
    jobs.recent = lambda limit: [jobs.job, named][:limit]
    jobs.failed = lambda limit: [jobs.job][:limit]
    jobs.usage_rows = lambda: [
        {
            "day": WHEN.date(),
            "subject": "basic",
            "role": "analysis",
            "deployment": "gpt",
            "model_version": "2026",
            "input_tokens": 1_000_000,
            "output_tokens": 0,
            "calls": 1,
        },
        {
            "day": WHEN.date(),
            "subject": "basic",
            "role": "embed",
            "deployment": "embed-dep",
            "model_version": "embed-model",
            "input_tokens": 1_000_000,
            "output_tokens": 0,
            "calls": 1,
        },
    ]
    jobs.models_for = lambda job_ids: {"job-2": [{"deployment": "gpt", "model_version": "2026"}]}
    client, log = _client(users, jobs=jobs)
    log.asks = lambda limit: [
        {
            "id": 1,
            "time": later,
            "trace": {
                "actor": "other",
                "children": [{"name": "answer", "input_tokens": 0, "output_tokens": 1_000_000}],
            },
        }
    ][:limit]
    with client:
        overview = client.get("/eval/overview", headers=ADMIN)
        refused = client.get("/eval/overview", headers=BASIC)
    assert refused.status_code == 403
    body = overview.json()
    assert body["usage"]["asks_retained"] == 100
    first, quiet, third = body["usage"]["days"]
    assert first["day"] == "2026-12-06"
    assert first["calls"] == 2
    assert first["embed_tokens"] == 1_000_000
    assert first["chat_tokens"] == 1_000_000
    assert first["job_tokens"] == 2_000_000
    assert first["ask_tokens"] == 0
    assert abs(first["cost_usd"] - (0.40 + 0.02)) < 1e-12
    assert quiet == {
        "day": "2026-12-07",
        "input_tokens": 0,
        "output_tokens": 0,
        "tokens": 0,
        "cost_usd": 0.0,
        "calls": 0,
        "job_tokens": 0,
        "ask_tokens": 0,
        "embed_tokens": 0,
        "chat_tokens": 0,
    }
    assert third["day"] == "2026-12-08"
    assert third["calls"] == 1
    assert third["chat_tokens"] == 1_000_000
    assert third["embed_tokens"] == 0
    assert third["ask_tokens"] == 1_000_000
    assert third["job_tokens"] == 0
    assert abs(third["cost_usd"] - 1.60) < 1e-12
    owner, asker = body["usage"]["users"]
    assert owner["day"] == "2026-12-06"
    assert owner["actor"] == "a@example.com"
    assert owner["tokens"] == 2_000_000
    assert owner["job_tokens"] == 2_000_000
    assert owner["ask_tokens"] == 0
    assert abs(owner["cost_usd"] - (0.40 + 0.02)) < 1e-12
    assert asker["day"] == "2026-12-08"
    assert asker["actor"] == "other@example.com"
    assert asker["tokens"] == 1_000_000
    assert asker["input_tokens"] == 0
    assert asker["output_tokens"] == 1_000_000
    assert asker["job_tokens"] == 0
    assert asker["ask_tokens"] == 1_000_000
    blank, recorded = body["recent_jobs"]
    assert blank["models"] == []
    assert recorded["models"] == [{"deployment": "gpt", "model_version": "2026"}]
    assert body["failures"][0]["models"] == []


def test_a_role_row_names_the_model_and_prices_the_split():
    jobs = Jobs()
    jobs.roles = lambda job_id: [
        RoleCall("analysis", "analysis_v1", 7, (), "ok", 12, 1, "gpt", "2026", 3, 4),
        RoleCall("embed", "", 20, (), "ok", 4, 1, "embed-dep", "embed-model", 20, 0),
        RoleCall("intake", "", 0, (), "ok"),
    ]
    client, _log = _client(jobs=jobs)
    with client:
        detail = client.get("/eval/jobs/job-1", headers=ADMIN)
    body = detail.json()
    analysis, embed, intake = body["roles"]
    chat = 3 * 0.40 / 1_000_000 + 4 * 1.60 / 1_000_000
    embedded = 20 * 0.02 / 1_000_000
    assert analysis["deployment"] == "gpt"
    assert analysis["model_version"] == "2026"
    assert analysis["input_tokens"] == 3
    assert analysis["output_tokens"] == 4
    assert abs(analysis["cost_usd"] - chat) < 1e-12
    assert embed["deployment"] == "embed-dep"
    assert abs(embed["cost_usd"] - embedded) < 1e-12
    assert intake["cost_usd"] is None
    assert abs(body["cost_usd"] - (chat + embedded)) < 1e-12


def test_activity_pages_require_admin_and_preserve_the_selected_failure():
    from dataclasses import asdict, replace

    jobs = Jobs()
    requests = []

    def activity(failures, q, status, stage, offset, limit):
        requests.append((failures, q, status, stage, offset, limit))
        current = replace(jobs.job, status="completed", error_code="", error_message="")
        return [dict(asdict(current), event_id=i, cause="schema", stage="analysis", model_attempts="2",
                     occurred=WHEN, name="kid.pdf", actor="basic") for i in range(1, 27)]

    jobs.activity = activity
    client, log = _client(jobs=jobs)
    log.stored = [dict(id=i, time=WHEN, suite="upload", ok=True, report={}) for i in range(26)]
    with client:
        for path in ("/eval/jobs", "/eval/failures", "/eval/runs"):
            assert client.get(path).status_code == 401
            assert client.get(path, headers=BASIC).status_code == 403
            assert client.get(path + "?page=0", headers=ADMIN).status_code == 422
        result = client.get("/eval/failures?q=kid&status=completed&stage=analysis&page=2", headers=ADMIN).json()
        assert requests == [(True, "kid", "completed", "analysis", 25, 26)]
        assert result["more"] and len(result["rows"]) == 25
        row = result["rows"][0]
        assert row["event_id"] == 1 and row["status"] == "completed"
        assert "2 attempts" in row["reason"]
        assert client.get("/eval/runs?page=2", headers=ADMIN).json()["rows"][0]["id"] == 25
        assert client.get("/eval/jobs", headers=ADMIN).json()["rows"][0]["reason"] == ""


def test_a_historical_job_never_inherits_a_newer_documents_stage():
    from dataclasses import replace
    from datetime import timedelta

    docs = Documents()
    docs.rows["doc-1"] = replace(docs.rows["doc-1"], updated=WHEN + timedelta(minutes=5), stage="report")
    client, _ = _client(documents=docs)
    with client:
        result = client.get("/eval/jobs/job-1", headers=ADMIN).json()
        assert not result["events"] and not result["stages"]
        assert not result["job"]["stage"]


def test_role_metrics_keep_ask_and_job_usage_separate():
    jobs = Jobs()
    jobs.metrics = lambda: {"roles": [dict(role="analysis", inputs=1000000, outputs=0,
                                         completed_in=1000000, completed_out=0)], "causes": []}
    client, log = _client(jobs=jobs)
    log.rows = [{"children": [{"name": "embed", "input_tokens": 1000000}, {"name": "rewrite"}]}]
    with client:
        metrics = client.get("/eval/overview", headers=ADMIN).json()["metrics"]
        assert abs(metrics["roles"][0]["cost"] - 0.4) < 1e-10
        assert abs(metrics["ask_roles"][0]["cost"] - 0.02) < 1e-10
        assert metrics["ask_roles"][1]["missing"] == 1
