from datetime import datetime, timezone

from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer
from fin_docs_rag.domain.records import Analysis, Document, Job, RoleCall, Stage, User
from fin_docs_rag.http.app import create_app

WHEN = datetime(2026, 12, 6, tzinfo=timezone.utc)
ADMIN = {"x-subject": "admin", "x-email": "flrepds@gmail.com"}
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
            )
        ]


class EvalLog:
    def __init__(self) -> None:
        self.rows = []

    def add_ask(self, trace, now) -> None:
        self.rows.append(trace)

    def asks(self, limit):
        return [{"id": 1, "time": WHEN, "trace": trace} for trace in self.rows[:limit]]

    def runs(self, limit):
        return []

    def run(self, run_id):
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
            "reason": None,
            "latency_ms": 3,
            "total_tokens": 2,
            "cost_usd": 0.0,
            "route": {"intent": "fact"},
            "kept": ["chunk-1"],
            "draft": {"drop": "quote not in the chunk"},
            "children": [],
        },
    )


def _client(users: Users | None = None):
    log = EvalLog()
    app = create_app(
        read_sheet=lambda: {"funds": []},
        ping=lambda: None,
        ask=_ask,
        sign_in=_sign_in,
        users=Users() if users is None else users,
        documents=Documents(),
        jobs=Jobs(),
        eval_log=log,
        clock=lambda: WHEN,
        static_dir=None,
    )
    return TestClient(app), log


def test_the_role_follows_the_email_on_this_token():
    users = Users()
    users.add(User("admin", "old@example.com", WHEN))
    client, _log = _client(users)
    with client:
        me = client.get("/me", headers=ADMIN)
        overview = client.get("/eval/overview", headers=ADMIN)
    assert me.json() == {"email": "flrepds@gmail.com", "role": "admin"}
    assert overview.status_code == 200
    assert users.get("admin").email == "old@example.com"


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
    assert log.rows[0]["route"]["intent"] == "fact"
    assert overview.status_code == 200
    body = overview.json()
    assert body["documents"] == {"failed": 1}
    assert body["tokens"] == {"analysis": 4}
    assert body["fields"]["not_extracted"] == 1
    assert body["failures"][0]["name"] == "kid.pdf"
    assert body["failures"][0]["error_code"] == "search"
    assert body["asks"][0]["kept"] == ["chunk-1"]
    assert "question" not in body["asks"][0]
    assert detail.status_code == 200
    assert detail.json()["roles"][0]["latency_ms"] == 12
    assert detail.json()["roles"][0]["pass_number"] == 1
    assert detail.json()["fields"][0]["state"] == "not_extracted"
