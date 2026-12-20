from fin_docs_rag.ports import ModelCall
from fin_docs_rag.steps.rewrite import rewrite_followup


class FakeChat:
    def __init__(self, question: str) -> None:
        self.question = question
        self.payloads = []
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.payloads.append((prompt_id, payload))
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 1, 1)
        return {"question": self.question}


def test_follow_up_becomes_a_standalone_question():
    chat = FakeChat("What is the holding period?")
    rewritten, call = rewrite_followup(
        "and the holding period?",
        [{"question": "What is the ongoing cost?", "answer": "The ongoing cost is 0.3 (0,30 %)."}],
        chat,
    )
    assert rewritten == "What is the holding period?"
    assert call.prompt_id == "rewrite_v1"
    assert chat.payloads[0][0] == "rewrite_v1"
    assert chat.payloads[0][1]["question"] == "and the holding period?"
    assert chat.payloads[0][1]["history"][0]["question"] == "What is the ongoing cost?"
