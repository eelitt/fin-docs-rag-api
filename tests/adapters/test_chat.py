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
