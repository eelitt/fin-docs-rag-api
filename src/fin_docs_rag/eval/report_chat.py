import json
from pathlib import Path

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.pipeline import AskDeps
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.report_chat import ChatAsk, answer_report_chat


def report_chat_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "report_chat"


def load_report_chat_golden(path: Path | None = None) -> dict:
    return json.loads((path or report_chat_dir() / "golden.json").read_text(encoding="utf-8"))


def score_report_chat(golden: dict, observed: list[dict]) -> dict:
    misses = []
    answered_when_absent = 0
    for item, row in zip(golden["items"], observed, strict=True):
        if item.get("reason") in {"not_in_corpus", "advice_refused", "out_of_context"} and row.get("answer"):
            answered_when_absent += 1
        if row.get("reason") != item.get("reason"):
            misses.append({"id": item["id"], "expected": item.get("reason"), "actual": row.get("reason")})
            continue
        if item.get("source") and row.get("source") != item["source"]:
            misses.append({"id": item["id"], "expected": item["source"], "actual": row.get("source")})
        if item.get("quote") and item["quote"] not in (row.get("quotes") or []):
            misses.append({"id": item["id"], "expected": item["quote"], "actual": row.get("quotes")})
        if item.get("search") is False and row.get("searched"):
            misses.append({"id": item["id"], "expected": "no search", "actual": "searched"})
        if item.get("rewrite") and item["rewrite"].casefold() not in (row.get("rewritten") or "").casefold():
            misses.append({"id": item["id"], "expected": item["rewrite"], "actual": row.get("rewritten")})
        if item.get("quote") == "0,30 %" and "9,9" in (row.get("answer") or ""):
            misses.append({"id": item["id"], "expected": "stored quote", "actual": row.get("answer")})
    return {
        "ok": answered_when_absent == 0 and not misses,
        "answered_when_absent": answered_when_absent,
        "misses": misses,
    }


def run_report_chat_fakes(golden: dict) -> list[dict]:
    return [_run_item(golden, item) for item in golden["items"]]


def _run_item(golden: dict, item: dict) -> dict:
    chat = _Chat(item, golden)
    search = _Search(golden["pdf"])
    result = answer_report_chat(
        ChatAsk(
            request_id="11111111-1111-1111-1111-111111111111",
            owner_id="user-a",
            document_id="doc-1",
            document_name="lyhyt.pdf",
            question=item["question"],
            history=item.get("history") or [],
            report=golden["report"],
            known={
                "document_id": "doc-1",
                "document_name": "lyhyt.pdf",
                "isin": "FI0008804729",
                "product_name": "Lyhytkorko",
                "others": [{"id": "doc-2", "name": "pharos.pdf", "isin": "FI0008801907", "product_name": "Pharos"}],
                "shelf": [{"isin": "FI0008804687", "product": "Rahasto sijoittaa korkoihin."}],
            },
        ),
        AskDeps(chat, _Embedder(), search, {"funds": []}),
    )
    return {
        "reason": result.answer.reason,
        "source": result.source,
        "answer": result.answer.answer,
        "quotes": [citation.quote for citation in result.answer.citations],
        "searched": search.calls > 0,
        "rewritten": chat.rewritten,
    }


class _Chat:
    def __init__(self, item: dict, golden: dict) -> None:
        self.item = item
        self.golden = golden
        self.last_call = None
        self.rewritten = ""

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 1, 1)
        if prompt_id == "rewrite_v1":
            self.rewritten = self.item.get("rewrite") or payload["question"]
            return {"question": self.rewritten}
        if prompt_id == "router_v1":
            return {
                "intent": "lookup",
                "advice_confidence": "low",
                "funds": [],
                "comparison_field": "",
                "search_query": payload["question"],
            }
        if prompt_id == "grade_v2":
            relevant = self.item.get("reason") != "not_in_corpus"
            return {"chunks": [{"id": chunk["id"], "relevant": relevant} for chunk in payload["chunks"]]}
        quote = self.item.get("quote") or ""
        chunk_id = payload["chunks"][0]["id"]
        if quote and quote in self.golden["pdf"]:
            return {
                "can_answer": True,
                "answer": f"The document states {quote}.",
                "citations": [{"chunk_id": chunk_id, "quote": quote}],
                "reason": "",
            }
        return {"can_answer": False, "answer": "", "citations": [], "reason": "not_in_corpus"}


class _Embedder:
    def __init__(self) -> None:
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.last_call = ModelCall("", "fake", "fake", 1, 1, 0)
        return [0.1]


class _Search:
    def __init__(self, text: str) -> None:
        self.text = text
        self.calls = 0

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        self.calls += 1
        return [Chunk("doc-1:costs:3:0", "doc-1", "costs", 3, 0, self.text, "Kid")]
