import pytest

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.pipeline import AskDeps
from fin_docs_rag.ports import DependencyFailure, ModelCall
from fin_docs_rag.report_chat import ChatAsk, ChatRejected, answer_report_chat


def _cite(quote: str) -> dict:
    return {"source_id": "doc-1", "title": "Kid", "page": 3, "section": "costs", "quote": quote}


def _stated(quote: str, number=None) -> dict:
    cell = {"state": "stated", "quote": quote, "citation": _cite(quote)}
    if number is not None:
        cell["number"] = number
    return cell


REPORT = {
    "grounding_version": 1,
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
                "shelf": [{"isin": "FI0008804687", "product": "Rahasto sijoittaa korkoihin."}],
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


@pytest.mark.parametrize(("question", "reason"), [
    ("What is the ongoing cost of FI0008804687?", "out_of_context"),
    ("Should I sell this fund given its ongoing cost?", "advice_refused"),
])
def test_rewrite_cannot_remove_the_original_subject_or_sure_advice(question, reason):
    result, _chat, _embedder, finder = _ask(
        question,
        {"rewrite_v1": {"question": "What is the ongoing cost?"}},
        history=[{"question": "What is the holding period?", "answer": "One year."}],
    )
    assert result.answer.reason == reason
    assert result.source is None
    assert finder.calls == 0


@pytest.mark.parametrize("question", [
    "What is the ongoing cost of an unlisted fund?",
    "Compare the 1 year and 5 year stress returns.",
])
def test_pdf_fallback_keeps_the_original_qualifier_when_rewrite_loses_it(question):
    result, chat, _embedder, finder = _ask(
        question,
        {"rewrite_v1": {"question": "What is the ongoing cost?"}, "router_v1": _route()},
        history=[{"question": "What is the holding period?", "answer": "One year."}],
        search=Search([]),
    )
    assert result.answer.reason == "not_in_corpus"
    assert chat.payloads[-1]["question"] == question
    assert finder.calls == 2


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
        {"router_v1": _route(), "grade_v2": grade, "answer_v3": answer},
    )
    assert result.source == "document"
    assert result.answer.citations[0].quote == "Liiketoimikulut 0,07 %."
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
            "answer_v3": {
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


def test_contextual_follow_up_can_take_its_field_from_the_rewrite():
    result, chat, _embedder, finder = _ask(
        "And how long?",
        {"rewrite_v1": {"question": "What is the holding period?"}},
        history=[{"question": "Is there a recommended holding period?", "answer": "Yes."}],
    )
    assert result.source == "report"
    assert result.answer.citations[0].quote == "1 vuosi"
    assert chat.ids == ["rewrite_v1"]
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


def test_suitable_for_me_searches_this_document_and_refuses():
    def grade(payload: dict) -> dict:
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}

    result, chat, embedder, finder = _ask(
        "Is this fund suitable for me?",
        {
            "router_v1": _route(),
            "grade_v2": grade,
            "answer_v3": {
                "can_answer": True,
                "answer": "The transaction cost is 0,07 %.",
                "citations": [{"chunk_id": CHUNK.id, "quote": "0,07 %"}],
                "reason": "",
            },
        },
    )
    assert result.answer.reason == "advice_refused"
    assert result.answer.answer is None
    assert finder.calls == 1
    assert embedder.calls == 1
    assert "router_v1" in chat.ids


def test_ongoing_cost_suitable_for_me_does_not_answer_from_the_report():
    def grade(payload: dict) -> dict:
        return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}

    result, _chat, _embedder, finder = _ask(
        "How does the ongoing cost affect whether this is suitable for me?",
        {
            "router_v1": _route(),
            "grade_v2": grade,
            "answer_v3": {
                "can_answer": True,
                "answer": "The ongoing cost is 0,30 %.",
                "citations": [{"chunk_id": CHUNK.id, "quote": "0,07 %"}],
                "reason": "",
            },
        },
    )
    assert result.source != "report"
    assert result.answer.reason == "advice_refused"
    assert result.answer.answer is None
    assert finder.calls == 1


def test_suitable_for_me_about_another_fund_stays_out_of_context():
    result, chat, _embedder, finder = _ask("Is Pharos suitable for me?", {})
    assert result.answer.reason == "out_of_context"
    assert finder.calls == 0
    assert chat.ids == []


def test_rewrite_failure_keeps_the_rewrite_child_on_the_trace():
    class DownChat(Chat):
        def complete(self, prompt_id: str, payload: dict) -> dict:
            self.ids.append(prompt_id)
            self.payloads.append(payload)
            self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 10, 5)
            raise DependencyFailure("unavailable")

    chat = DownChat({})
    with pytest.raises(DependencyFailure) as raised:
        answer_report_chat(
            ChatAsk(
                request_id="11111111-1111-1111-1111-111111111111",
                owner_id="user-a",
                document_id="doc-1",
                document_name="lyhyt.pdf",
                question="and the holding period?",
                history=[{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}],
                report=REPORT,
                known={
                    "document_id": "doc-1",
                    "document_name": "lyhyt.pdf",
                    "isin": "FI0008804729",
                    "product_name": "Lyhytkorko",
                    "others": [],
                    "shelf": [],
                },
            ),
            AskDeps(chat, Embedder(), Search(), {"funds": []}),
        )
    names = [child["name"] for child in (raised.value.trace or {}).get("children") or []]
    assert names == ["rewrite"]


def test_search_failure_after_a_follow_up_keeps_the_rewrite_child():
    class Down(Search):
        def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
            self.calls += 1
            raise DependencyFailure("search")

    chat = Chat(
        {
            "rewrite_v1": {"question": "What is the transaction cost?"},
            "router_v1": _route(),
        }
    )
    with pytest.raises(DependencyFailure) as raised:
        answer_report_chat(
            ChatAsk(
                request_id="11111111-1111-1111-1111-111111111111",
                owner_id="user-a",
                document_id="doc-1",
                document_name="lyhyt.pdf",
                question="and the transaction cost?",
                history=[{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}],
                report=REPORT,
                known={
                    "document_id": "doc-1",
                    "document_name": "lyhyt.pdf",
                    "isin": "FI0008804729",
                    "product_name": "Lyhytkorko",
                    "others": [],
                    "shelf": [],
                },
            ),
            AskDeps(chat, Embedder(), Down(), {"funds": []}),
        )
    names = [child["name"] for child in (raised.value.trace or {}).get("children") or []]
    assert names[0] == "rewrite"
    assert "router" in names
    assert raised.value.trace["total_tokens"] > 15
