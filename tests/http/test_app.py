import json
import logging
import uuid

from fastapi.testclient import TestClient

from fin_docs_rag.domain.models import Answer, Citation
from fin_docs_rag.http.app import create_app
from fin_docs_rag.ports import DependencyFailure

_SHEET = {
    "funds": [
        {
            "isin": "FI0008804729",
            "product": {"state": "not_stated"},
            "sri": {"state": "not_stated"},
            "holding_period": {
                "state": "stated",
                "number": 5,
                "quote": "5 vuotta",
                "citation": {"source_id": "FI0008804729", "title": "Kid", "quote": "5 vuotta"},
            },
            "ongoing_charge": {
                "state": "stated",
                "number": 0.3,
                "quote": "0,30 %",
                "citation": {"source_id": "FI0008804729", "title": "Kid", "page": 3, "section": "costs", "quote": "0,30 %"},
            },
            "entry_cost": {"state": "not_stated"},
            "exit_cost": {"state": "not_extracted"},
        }
    ]
}


class Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def _answer() -> Answer:
    return Answer(
        request_id="11111111-1111-1111-1111-111111111111",
        reason=None,
        answer="Noted.",
        citations=(Citation("doc", "Kid", "Noted."),),
        chunk_ids=(),
        documents_searched=(),
        trace={"children": []},
    )


def _client(sheet=None, ask=None, now=None, ping=None, write_trace=None, static_dir=None, ping_db=None):
    calls = {"n": 0}

    def read_sheet():
        if isinstance(sheet, Exception):
            raise sheet
        return _SHEET if sheet is None else sheet

    def default_ask(envelope):
        calls["n"] += 1
        return _answer()

    app = create_app(
        read_sheet=read_sheet,
        ping=ping or (lambda: None),
        ask=ask or default_ask,
        now=now or Clock(),
        write_trace=write_trace,
        static_dir=static_dir,
        ping_db=ping_db,
    )
    return app, calls


def test_home_without_a_build_keeps_the_disclaimer():
    app, calls = _client()
    with TestClient(app) as client:
        response = client.get("/")
    assert response.status_code == 200
    assert "Not investment advice" in response.text
    assert calls["n"] == 0


def test_built_page_is_served_beside_the_api(tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><p>demo page</p>", encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    (assets / "app.js").write_text("console.log(1)", encoding="utf-8")
    app, calls = _client(static_dir=tmp_path)
    with TestClient(app) as client:
        home = client.get("/")
        script = client.get("/assets/app.js")
        sheet = client.get("/sheet")
    assert home.status_code == 200
    assert "demo page" in home.text
    assert script.status_code == 200
    assert script.text == "console.log(1)"
    assert sheet.status_code == 200
    assert sheet.json()["funds"][0]["isin"] == "FI0008804729"
    assert calls["n"] == 0


def test_health_does_not_read_the_sheet_and_ready_does():
    app, calls = _client(sheet=DependencyFailure("sheet"))
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready").status_code == 503
        assert client.get("/sheet").status_code == 503
    assert calls["n"] == 0


def test_sheet_makes_no_model_call():
    app, calls = _client()
    with TestClient(app) as client:
        response = client.get("/sheet")
    assert response.status_code == 200
    assert response.json()["funds"][0]["isin"] == "FI0008804729"
    assert calls["n"] == 0


def test_compare_validates_isins_and_names_a_missing_row():
    app, calls = _client()
    with TestClient(app) as client:
        missing = client.get("/compare")
        same = client.get("/compare", params={"isin_a": "FI0008804729", "isin_b": "FI0008804729"})
        bad = client.get("/compare", params={"isin_a": "FI0008804729", "isin_b": "FI0008804720"})
        found = client.get("/compare", params={"isin_a": "FI0008804729", "isin_b": "FI0008804687"})
    assert missing.status_code == 400 and missing.json() == {"error": "invalid_instrument_id"}
    assert same.status_code == 400
    assert bad.status_code == 400
    assert found.status_code == 200
    body = found.json()
    assert body["field"] == "ongoing_charge"
    assert body["cell_b"] is None
    assert "FI0008804687 is not on the sheet." in body["sentence"]
    assert calls["n"] == 0


def test_ask_checks_stop_at_the_first_failure_and_do_not_call_the_model():
    app, calls = _client()
    with TestClient(app) as client:
        extra = client.post("/ask", json={"question": "", "email": "a@b.c"})
        empty = client.post("/ask", json={})
        blank = client.post("/ask", json={"question": "  "})
        typed = client.post("/ask", json={"question": 1})
        long = client.post("/ask", json={"question": "x" * 1001})
        bad_id = client.post("/ask", json={"question": "hi", "request_id": "nope"})
        duplicate = client.post("/ask", json={"question": "hi", "instrument_ids": ["FI0008804729", "FI0008804729"]})
        denied = client.post("/ask", json={"question": "hi", "caller": "other"})
        array = client.post("/ask", json=["hi"])
    assert extra.status_code == 400 and extra.json() == {"error": "unknown_field"}
    assert empty.json() == {"error": "empty_question"}
    assert blank.json() == {"error": "empty_question"}
    assert typed.json() == {"error": "unknown_field"}
    assert long.status_code == 400 and long.json() == {"error": "question_too_long"}
    assert bad_id.json() == {"error": "invalid_request_id"}
    assert duplicate.json() == {"error": "invalid_instrument_id"}
    assert denied.status_code == 401 and denied.json() == {"error": "unauthorized"}
    assert array.json() == {"error": "unknown_field"}
    assert calls["n"] == 0


def test_a_rejected_ask_does_not_advance_the_rate_limit():
    clock = Clock()
    seen = []

    def ask(envelope):
        seen.append(envelope.question)
        return Answer(
            envelope.request_id,
            None,
            "Noted.",
            (),
            (),
            (),
            {"request_id": envelope.request_id},
        )

    app, _calls = _client(ask=ask, now=clock)
    with TestClient(app) as client:
        assert client.post("/ask", json={"question": "x" * 1001}).status_code == 400
        for index in range(20):
            response = client.post("/ask", json={"question": f"  q{index}  "})
            assert response.status_code == 200
        assert client.post("/ask", json={"question": "again"}).status_code == 429
        assert client.post("/ask", json={"question": "again"}).json() == {"error": "rate_limited"}
        clock.t = 600
        assert client.post("/ask", json={"question": "later"}).status_code == 200
    assert seen[0] == "q0"
    assert len(seen) == 21


def test_ask_limits_streamed_json_and_isolates_trusted_ingress_clients():
    app, _calls = _client()
    app.state.azure_ingress = True
    with TestClient(app) as client:
        oversized = client.post(
            "/ask", content=iter([b'{"question":"', b"x" * 32768, b'"}']),
            headers={"content-type": "application/json"},
        )
        assert oversized.status_code == 413
        for index in range(20):
            headers = {"x-forwarded-for": f"203.0.113.{index}, 192.0.2.1"}
            assert client.post("/ask", json={"question": "hi"}, headers=headers).status_code == 200
        primary = {"x-forwarded-for": "203.0.113.100, 192.0.2.1"}
        other = {"x-forwarded-for": "203.0.113.100, 192.0.2.2"}
        assert client.post("/ask", json={"question": "hi"}, headers=primary).status_code == 429
        assert client.post("/ask", json={"question": "hi"}, headers=other).status_code == 200


def test_ready_fails_when_postgres_is_down_and_the_sheet_still_opens():
    def ping_db():
        raise DependencyFailure("unavailable")

    app, _calls = _client(ping_db=ping_db)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/ready/public").status_code == 200
        ready = client.get("/ready")
        sheet = client.get("/sheet")
    assert ready.status_code == 503
    assert ready.json() == {"error": "unavailable"}
    assert sheet.status_code == 200


def test_dependency_failure_is_unavailable_and_hides_the_trace():
    request_id = str(uuid.uuid4())
    written = []

    def ask(envelope):
        error = DependencyFailure("timeout")
        error.trace = {"request_id": envelope.request_id, "hidden": True}
        raise error

    app, _calls = _client(ask=ask, write_trace=written.append)
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "hi", "request_id": request_id})
    assert response.status_code == 503
    assert response.json() == {"error": "unavailable", "request_id": request_id}
    assert "hidden" not in response.text
    assert written == [{"request_id": request_id, "hidden": True}]


def test_a_dependency_failure_writes_one_json_line(caplog):
    request_id = str(uuid.uuid4())
    question = "where is the secret fee"

    def ask(_envelope):
        raise DependencyFailure("search")

    app, _calls = _client(ask=ask, write_trace=lambda _trace: None)
    with caplog.at_level(logging.INFO, logger="fin_docs_rag.http.ask"):
        with TestClient(app) as client:
            response = client.post("/ask", json={"question": question, "request_id": request_id})
    assert response.status_code == 503
    lines = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "fin_docs_rag.http.ask" and record.getMessage().startswith("{")
    ]
    assert lines == [
        {"request_id": request_id, "kind": "search", "status": "unavailable", "signal": "ask_unavailable"}
    ]
    assert question not in caplog.text


def test_an_accepted_ask_is_traced_and_a_rejected_one_is_not(caplog):
    written = []
    app, _calls = _client(write_trace=written.append)
    with TestClient(app) as client:
        rejected = client.post("/ask", json={"question": "hi", "email": "a@b.c"})
        limited = []
        for _index in range(20):
            limited.append(client.post("/ask", json={"question": "hi"}))
        again = client.post("/ask", json={"question": "should I buy this"})
    assert rejected.status_code == 400
    assert again.status_code == 429
    assert all(item.status_code == 200 for item in limited)
    assert len(written) == 20
    assert written[0] == {"children": []}
    assert "should I buy this" not in str(written)
    caplog.set_level(logging.INFO)
    app, _calls = _client()
    with TestClient(app) as client:
        with caplog.at_level(logging.INFO, logger="fin_docs_rag.http.app"):
            response = client.post("/ask", json={"question": "where is the cost"})
    assert response.status_code == 200
    assert response.json()["trace"] == {"children": []}
    assert '{"children": []}' in caplog.text
    assert "where is the cost" not in caplog.text


def test_ask_response_and_log_omit_route_kept_and_draft():
    def ask(_envelope):
        return Answer(
            request_id="11111111-1111-1111-1111-111111111111",
            reason=None,
            answer="Noted.",
            citations=(),
            chunk_ids=("a:s:1:0",),
            documents_searched=(),
            trace={
                "children": [],
                "chunk_ids": ["a:s:1:0"],
                "route": {"intent": "lookup"},
                "kept": ["a:s:1:0"],
                "draft": {"can_answer": True, "reason": "", "citations": []},
            },
        )

    written = []
    app, _calls = _client(ask=ask, write_trace=written.append)
    with TestClient(app) as client:
        response = client.post("/ask", json={"question": "where is the cost"})
    trace = response.json()["trace"]
    assert trace["chunk_ids"] == ["a:s:1:0"]
    assert "route" not in trace
    assert "kept" not in trace
    assert "draft" not in trace
    assert "route" not in written[0]
    assert "kept" not in written[0]
    assert "draft" not in written[0]
