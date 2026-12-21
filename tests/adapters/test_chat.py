from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError

from fin_docs_rag.adapters.openai_chat import OpenAIChat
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
