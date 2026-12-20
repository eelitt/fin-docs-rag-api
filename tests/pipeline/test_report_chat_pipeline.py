import pytest

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.pipeline import AskDeps
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.report_chat import ChatAsk, ChatRejected, answer_report_chat


def _cite(quote: str) -> dict:
    return {"source_id": "doc-1", "title": "Kid", "page": 3, "section": "costs", "quote": quote}


def _stated(quote: str, number=None) -> dict:
    cell = {"state": "stated", "quote": quote, "citation": _cite(quote)}
    if number is not None:
        cell["number"] = number
    return cell


REPORT = {
    "fields": {
        "product_name": _stated("Lyhytkorko"),
        "isin": _stated("FI0008804729"),
        "ongoing_charge": _stated("0,30 %", 0.3),
        "holding_period": _stated("1 vuosi", 1),
        "entry_cost": {"state": "not_stated"},
        "transaction_cost": {"state": "not_stated"},
    },
    "summary": ["0,30 %"],
}

CHUNK = Chunk("doc-1:costs:3:0", "doc-1", "costs", 3, 0, "Liiketoimikulut 0,07 %.", "Kid")


class Chat:
    def __init__(self, replies: dict) -> None:
        self.replies = replies
        self.ids: list[str] = []
        self.payloads: list[dict] = []
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.ids.append(prompt_id)
        self.payloads.append(payload)
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 10, 5)
        reply = self.replies[prompt_id]
        return reply(payload) if callable(reply) else reply


class Embedder:
    def __init__(self) -> None:
        self.calls = 0
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.calls += 1
        self.last_call = ModelCall("", "fake", "fake", 1, 8, 0)
        return [0.1]


class Search:
    def __init__(self, chunks=None) -> None:
        self.chunks = [CHUNK] if chunks is None else chunks
        self.calls = 0

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        self.calls += 1
        return list(self.chunks)


def _route() -> dict:
    return {
        "intent": "lookup",
        "advice_confidence": "low",
        "funds": [],
        "comparison_field": "",
        "search_query": "search",
    }


def _ask(question: str, replies: dict, history=None, search=None, known=None):
    chat = Chat(replies)
    embedder = Embedder()
    finder = search or Search()
    result = answer_report_chat(
        ChatAsk(
            request_id="11111111-1111-1111-1111-111111111111",
            owner_id="user-a",
            document_id="doc-1",
            document_name="lyhyt.pdf",
            question=question,
            history=history or [],
            report=REPORT,
            known=known
            or {
                "document_id": "doc-1",
                "document_name": "lyhyt.pdf",
                "isin": "FI0008804729",
                "product_name": "Lyhytkorko",
                "others": [{"id": "doc-2", "name": "pharos.pdf", "isin": "FI0008801907", "product_name": "Pharos"}],
                "shelf": [{"isin": "FI0008804687", "product": "Shelf Fund"}],
            },
        ),
        AskDeps(chat, embedder, finder, {"funds": []}),
    )
    return result, chat, embedder, finder


def test_stated_report_field_skips_router_and_search():
    result, chat, embedder, finder = _ask("What is the ongoing cost?", {})
    assert result.source == "report"
    assert result.answer.reason is None
    assert result.answer.citations[0].quote == "0,30 %"
    assert chat.ids == []
    assert embedder.calls == 0
    assert finder.calls == 0


def test_empty_cell_falls_through_to_this_pdf():
    def grade(payload: dict) -> dict:
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}

    def answer(payload: dict) -> dict:
        return {
            "can_answer": True,
            "answer": "The transaction cost is 0,07 %.",
            "citations": [{"chunk_id": payload["chunks"][0]["id"], "quote": "0,07 %"}],
            "reason": "",
        }

    result, chat, embedder, finder = _ask(
        "What is the transaction cost?",
        {"router_v1": _route(), "grade_v2": grade, "answer_v2": answer},
    )
    assert result.source == "document"
    assert result.answer.citations[0].quote == "0,07 %"
    assert "router_v1" in chat.ids
    assert finder.calls == 1
    assert embedder.calls == 1


def test_advice_and_out_of_context_do_not_search():
    advice, chat, _embedder, finder = _ask("Should I buy that other fund?", {})
    assert advice.answer.reason == "advice_refused"
    assert finder.calls == 0
    assert chat.ids == []

    other, _chat, _embedder, finder = _ask("What is the ongoing cost of Pharos?", {})
    assert other.answer.reason == "out_of_context"
    assert finder.calls == 0


def test_quote_failure_is_ungrounded():
    def grade(payload: dict) -> dict:
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}

    result, _chat, _embedder, _finder = _ask(
        "What is the transaction cost?",
        {
            "router_v1": _route(),
            "grade_v2": grade,
            "answer_v2": {
                "can_answer": True,
                "answer": "The transaction cost is 9 %.",
                "citations": [{"chunk_id": "doc-1:costs:3:0", "quote": "9 %"}],
                "reason": "",
            },
        },
    )
    assert result.answer.reason == "ungrounded"
    assert result.answer.answer is None
    assert result.source is None


def test_follow_up_uses_the_rewritten_question():
    seen = {}

    def rewrite(payload: dict) -> dict:
        return {"question": "What is the holding period?"}

    def grade(payload: dict) -> dict:
        seen["grade"] = payload["question"]
        return {"chunks": []}

    result, chat, _embedder, _finder = _ask(
        "and the holding period?",
        {"rewrite_v1": rewrite, "router_v1": _route(), "grade_v2": grade},
        history=[{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}],
    )
    assert result.source == "report"
    assert result.answer.citations[0].quote == "1 vuosi"
    assert chat.ids == ["rewrite_v1"]
    assert "grade" not in seen


def test_forged_history_number_is_not_cited():
    result, _chat, _embedder, finder = _ask(
        "and the ongoing cost?",
        {"rewrite_v1": {"question": "What is the ongoing cost?"}},
        history=[{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 9.9 (9,9 %)."}],
    )
    assert result.source == "report"
    assert result.answer.citations[0].quote == "0,30 %"
    assert "9,9" not in (result.answer.answer or "")
    assert finder.calls == 0


def test_latest_question_field_maps_when_rewrite_adds_another_field():
    result, chat, _embedder, finder = _ask(
        "and the holding period?",
        {"rewrite_v1": {"question": "What is the holding period for the fund with an ongoing cost of 0.3 percent?"}},
        history=[{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}],
    )
    assert result.source == "report"
    assert result.answer.citations[0].quote == "1 vuosi"
    assert chat.ids == ["rewrite_v1"]
    assert finder.calls == 0


def test_empty_or_too_long_rewrite_is_rejected():
    history = [{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}]
    with pytest.raises(ChatRejected) as empty:
        _ask("and the holding period?", {"rewrite_v1": {"question": "  "}}, history=history)
    with pytest.raises(ChatRejected) as long:
        _ask("and the holding period?", {"rewrite_v1": {"question": "x" * 1001}}, history=history)
    assert empty.value.code == "empty_question"
    assert long.value.code == "question_too_long"
