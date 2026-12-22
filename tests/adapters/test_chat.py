import json
from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError

from fin_docs_rag.adapters.openai_chat import OpenAIChat
from fin_docs_rag.domain.models import REPORT_FIELDS, Chunk
from fin_docs_rag.domain.verify import checked_report
from fin_docs_rag.ports import DependencyFailure


class Prompts:
    def load(self, _prompt_id: str) -> str:
        return "prompt"


def _status(code: int, retry_after: str | None = None) -> APIStatusError:
    headers = {} if retry_after is None else {"retry-after": retry_after}
    response = httpx.Response(
        code,
        request=httpx.Request("POST", "https://example.test"),
        headers=headers,
    )
    return APIStatusError("busy", response=response, body=None)


def _reply(text: str):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))], model="gpt", usage=None)


def _chat(create) -> OpenAIChat:
    chat = OpenAIChat("https://example.test", "key", "dep", Prompts())
    chat._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    return chat


def test_a_chat_rate_limit_waits(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_chat.time.sleep", slept.append)
    calls = {"n": 0}

    def create(**_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _status(429, "3")
        return _reply('{"search": false}')

    assert _chat(create).complete("check_v1", {}) == {"search": False}
    assert slept == [3.0]
    assert calls["n"] == 2


def test_a_chat_client_error_does_not_wait(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_chat.time.sleep", slept.append)

    def create(**_kwargs):
        raise _status(400)

    with pytest.raises(DependencyFailure, match="http"):
        _chat(create).complete("check_v1", {})
    assert slept == []


def test_schema_retry_records_two_attempts_and_one_failed_role_without_model_content():
    from fin_docs_rag.job_history import History, ObservedModel

    events, calls = [], []
    jobs = SimpleNamespace(record_event=lambda *args: events.append(args),
                           save_role=lambda job, row: calls.append(row))
    history = History(SimpleNamespace(jobs=jobs, clock=lambda: 0), "job")
    history.start("analysis", 1)

    def create(**kwargs):
        reply = _reply("private malformed answer")
        reply.usage = SimpleNamespace(prompt_tokens=5, completion_tokens=2)
        return reply

    with pytest.raises(DependencyFailure, match="schema"):
        ObservedModel(_chat(create), history).complete("analysis_v1", {})
    assert [event[4] for event in events] == ["model_failed", "model_retry", "model_failed"]
    assert history.cause == "schema" and history.model_attempts == 2
    assert len(calls) == 1 and calls[0].tokens == 14 and calls[0].status == "failed"
    assert "private" not in repr(events)


def _analysis_fields():
    return {
        name: {"status": "absent", "chunk_id": "", "quote": "", "number": None}
        for name in REPORT_FIELDS
    }


def test_analysis_retries_a_missing_field_and_keeps_evidence_checks():
    quote = "Vähimmäistuottoa ei ole taattu."
    chunk = Chunk("kid:risks:1:0", "kid", "risks", 1, 0, quote)
    fields = _analysis_fields()
    fields["minimum_return"] = {**fields["minimum_return"], "status": "present", "chunk_id": chunk.id, "quote": quote}
    fields["ongoing_charge"] = {"status": "present", "chunk_id": chunk.id, "quote": "Ongoing costs 2%", "number": 2}
    incomplete = {name: claim for name, claim in fields.items() if name != "minimum_return"}
    responses = iter((incomplete, fields))

    def create(**kwargs):
        schema = kwargs["response_format"]["json_schema"]["schema"]
        field_schema = schema["properties"]["fields"]
        assert field_schema["type"] == "object"
        assert field_schema["required"] == list(REPORT_FIELDS)
        assert set(field_schema["properties"]) == set(REPORT_FIELDS)
        assert not field_schema["additionalProperties"]
        return _reply(json.dumps({"fields": next(responses), "performance_scenarios": []}))

    chat = _chat(create)
    reply = chat.complete("analysis_v1", {"fields": list(REPORT_FIELDS)})
    assert chat.last_call.attempts == 2
    assert [claim["field"] for claim in reply["fields"]] == list(REPORT_FIELDS)
    report, rejected = checked_report(reply, [chunk])
    assert report["minimum_return"]["state"] == "stated"
    assert report["minimum_return"]["citation"]["quote"] == quote
    assert "number" not in report["minimum_return"]
    assert report["benchmark"] == {"state": "not_extracted"}
    assert report["ongoing_charge"] == {"state": "not_extracted"}
    assert [claim["field"] for claim in rejected] == ["ongoing_charge"]


@pytest.mark.parametrize("shape", ["missing", "extra", "legacy_array"])
def test_analysis_rejects_invalid_fields_after_one_retry(shape):
    fields = _analysis_fields()
    if shape == "extra":
        fields["unknown"] = fields["minimum_return"]
    else:
        del fields["minimum_return"]
    claims = [{"field": name, **claim} for name, claim in fields.items()] if shape == "legacy_array" else fields
    response = _reply(json.dumps({"fields": claims, "performance_scenarios": []}))
    chat = _chat(lambda **_kwargs: response)
    with pytest.raises(DependencyFailure, match="schema"):
        chat.complete("analysis_v1", {})
    assert chat.last_call.attempts == 2
