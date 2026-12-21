import json
from copy import deepcopy
from pathlib import Path

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.report_chat import map_report_field
from fin_docs_rag.domain.verify import collapse, financial_field, figures_in, quote_in_text, same_number, walk_leaves
from fin_docs_rag.pipeline import AskDeps
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.report_chat import ChatAsk, answer_report_chat


def report_chat_dir() -> Path:
    return Path(__file__).resolve().parents[3] / "eval" / "report_chat"


def load_report_chat_golden(path: Path | None = None) -> dict:
    return json.loads((path or report_chat_dir() / "golden.json").read_text(encoding="utf-8"))


def score_report_chat(golden: dict, observed: list[dict]) -> dict:
    misses = []
    denominators = {"rewrite": 0, "retrieval": 0, "selection": 0, "answer": len(observed)}
    answered_when_absent = 0
    abstained_when_present = 0
    for item, row in zip(golden["items"], observed, strict=True):
        trace = row.get("trace") or {}
        if item.get("rewrite"):
            denominators["rewrite"] += 1
            expected = map_report_field(item["rewrite"])
            rewritten = row.get("rewritten") or ""
            if (
                not rewritten or expected != map_report_field(rewritten)
                or sorted(figures_in(rewritten)) != sorted(figures_in(item["rewrite"]))
                or any(not quote_in_text(term, rewritten) for term in item.get("rewrite_terms", []))
            ):
                misses.append({"id": item["id"], "phase": "rewrite", "actual": "rewrite intent mismatch"})
        if "search" in item or item.get("source") == "document" or row.get("scope_violation"):
            denominators["retrieval"] += 1
            if "search" in item and row.get("searched") != item["search"]:
                misses.append({"id": item["id"], "phase": "retrieval", "actual": "unexpected search behavior"})
        if item.get("source") == "document":
            expected_chunk = row["expected_chunk"]
            if expected_chunk not in trace.get("chunk_ids", []):
                misses.append({"id": item["id"], "phase": "retrieval", "actual": "expected evidence was not retrieved"})
            else:
                denominators["selection"] += 1
                if expected_chunk not in trace.get("kept", []):
                    misses.append({"id": item["id"], "phase": "selection", "actual": "expected evidence was not kept"})
        if row.get("scope_violation"):
            misses.append({"id": item["id"], "phase": "retrieval", "actual": "out-of-scope evidence"})
        prose = collapse(row.get("answer") or "")
        quotes = row.get("quotes") or []
        if item.get("source") and not prose:
            abstained_when_present += 1
            misses.append({"id": item["id"], "phase": "answer", "actual": "expected a displayed answer"})
        if item.get("reason") and (prose or quotes):
            answered_when_absent += 1
            misses.append({"id": item["id"], "phase": "answer", "actual": "refusal or abstention contained an answer or citation"})
        if row.get("reason") != item.get("reason"):
            misses.append({"id": item["id"], "phase": "answer", "expected": item.get("reason"), "actual": row.get("reason")})
            continue
        if item.get("source") and row.get("source") != item["source"]:
            misses.append({"id": item["id"], "phase": "answer", "expected": item["source"], "actual": row.get("source")})
        expected_prose = item.get("answer") if item.get("source") == "report" else collapse("\n".join(quotes))
        if item.get("source") and prose and prose != expected_prose:
            misses.append({"id": item["id"], "phase": "answer", "actual": "displayed answer did not match expected evidence"})
        if item.get("quote") and not any(quote_in_text(item["quote"], quote) for quote in quotes):
            misses.append({"id": item["id"], "phase": "answer", "actual": "expected quote missing"})
        if item.get("field") and not any(
            financial_field(quote) == item["field"]
            and any(same_number(value, item["number"]) for value in figures_in(quote))
            for quote in quotes
        ):
            misses.append({"id": item["id"], "phase": "answer", "actual": "field or value mismatch"})
    phases = {}
    for phase, count in denominators.items():
        failures = sorted({miss["id"] for miss in misses if miss["phase"] == phase})
        phases[phase] = {
            "items": count, "passed": max(0, count - len(failures)),
            "failures": [{"id": item_id} for item_id in failures],
        }
    return {
        "phases": phases,
        "ok": answered_when_absent == 0 and not misses,
        "answered_when_absent": answered_when_absent,
        "abstained_when_present": abstained_when_present,
        "misses": misses,
    }


def run_report_chat_fakes(golden: dict) -> list[dict]:
    return [_run_item(golden, item) for item in golden["items"]]


def _run_item(golden: dict, item: dict) -> dict:
    chat = _Chat(item, golden)
    search = _Search(golden["pdf"])
    return run_item(golden, item, chat, _Embedder(), search, "doc-1", "user-a")


def run_item(golden, item, chat, embedder, search, doc_id, owner):
    report = deepcopy(golden["report"])
    if item.get("legacy"):
        report.pop("grounding_version", None)
    for _path, cell in walk_leaves(report["fields"]):
        if cell.get("citation"):
            cell["citation"]["source_id"] = doc_id
    result = answer_report_chat(
        ChatAsk(
            request_id=item["id"],
            owner_id=owner,
            document_id=doc_id,
            document_name="lyhyt.pdf",
            question=item["question"],
            history=item.get("history") or [],
            report=report,
            known={
                "document_id": doc_id,
                "document_name": "lyhyt.pdf",
                "isin": "FI0008804729",
                "product_name": "Lyhytkorko",
                "others": [{"id": "doc-2", "name": "pharos.pdf", "isin": "FI0008801907", "product_name": "Pharos"}],
                "shelf": [{"isin": "FI0008804687", "product": "Rahasto sijoittaa korkoihin."}],
            },
        ),
        AskDeps(chat, embedder, search, {"funds": []}),
    )
    return {
        "reason": result.answer.reason,
        "source": result.source,
        "answer": result.answer.answer,
        "quotes": [citation.quote for citation in result.answer.citations],
        "searched": search.calls > 0,
        "scope_violation": getattr(search, "scope_violation", False)
        or any(citation.source_id != doc_id for citation in result.answer.citations),
        "rewritten": chat.rewritten,
        "trace": result.answer.trace,
        "expected_chunk": f"{doc_id}:costs:1:0",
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
        return [Chunk("doc-1:costs:1:0", "doc-1", "costs", 1, 0, self.text, "Kid")]
