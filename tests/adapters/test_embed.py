from types import SimpleNamespace

import httpx
import pytest
from openai import APIStatusError

from fin_docs_rag.adapters.openai_embed import OpenAIEmbedder
from fin_docs_rag.ports import DependencyFailure


def _status(code: int, retry_after: str | None = None) -> APIStatusError:
    headers = {} if retry_after is None else {"retry-after": retry_after}
    response = httpx.Response(
        code,
        request=httpx.Request("POST", "https://example.test"),
        headers=headers,
    )
    return APIStatusError("busy", response=response, body=None)


def _vectors():
    item = SimpleNamespace(index=0, embedding=[0.1])
    return SimpleNamespace(data=[item], usage=SimpleNamespace(total_tokens=1), model="embed")


def _embedder(create) -> OpenAIEmbedder:
    embedder = OpenAIEmbedder("https://example.test", "key", "embed")
    embedder._client = SimpleNamespace(embeddings=SimpleNamespace(create=create))
    return embedder


def test_an_embedding_503_waits_at_most_60_seconds(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_embed.time.sleep", slept.append)
    calls = {"n": 0}

    def create(**_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise _status(503, "120")
        return _vectors()

    assert _embedder(create).embed_many(["text"]) == [[0.1]]
    assert slept == [60.0]
    assert calls["n"] == 2


def test_another_embedding_status_does_not_wait(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_embed.time.sleep", slept.append)

    def create(**_kwargs):
        raise _status(400)

    with pytest.raises(APIStatusError):
        _embedder(create).embed_many(["text"])
    assert slept == []


def test_the_eighth_embedding_503_fails_that_call(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_embed.time.sleep", slept.append)

    def create(**_kwargs):
        raise _status(503, "3")

    with pytest.raises(APIStatusError) as raised:
        _embedder(create).embed_many(["text"])
    assert not isinstance(raised.value, DependencyFailure)
    assert slept == [3.0] * 7


def test_a_missing_embedding_status_waits_like_a_rate_limit(monkeypatch):
    slept = []
    monkeypatch.setattr("fin_docs_rag.adapters.openai_embed.time.sleep", slept.append)
    calls = {"n": 0}

    def create(**_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            error = _status(429, "4")
            error.status_code = None
            raise error
        return _vectors()

    assert _embedder(create).embed_many(["text"]) == [[0.1]]
    assert slept == [4.0]
