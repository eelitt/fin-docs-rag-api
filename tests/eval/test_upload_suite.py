import json
from copy import deepcopy
from datetime import datetime, timezone

from fin_docs_rag.domain.models import REPORT_FIELDS, Chunk
from fin_docs_rag.domain.scope import scope_allows
from fin_docs_rag.domain.verify import quote_in_text
from fin_docs_rag.eval.upload import load_upload_golden, score_two_dates, score_upload
from fin_docs_rag.eval.upload_live import run_case, run_two_dates
from fin_docs_rag.ports import ModelCall

WHEN = datetime(2026, 12, 1, tzinfo=timezone.utc)
class MemoryIndex:
    def __init__(self) -> None:
        self.rows: dict[str, dict] = {}

    def replace_document(self, doc_id: str, documents: list[dict]) -> None:
        self.rows = {key: row for key, row in self.rows.items() if row["doc_id"] != doc_id}
        for row in documents:
            self.rows[row["chunk_key"]] = row


class Embedder:
    def __init__(self) -> None:
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.last_call = ModelCall("embed", "fake", "fake", 1, 1, 0)
        return [0.0]


class Search:
    def __init__(self, index: MemoryIndex) -> None:
        self.index = index

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None) -> list[Chunk]:
        found = []
        for row in self.index.rows.values():
            if doc_ids is not None and row["doc_id"] not in doc_ids:
                continue
            if scope is not None and not scope_allows(row["owner_id"], row["doc_id"], scope):
                continue
            found.append(
                Chunk(row["id"], row["doc_id"], row["section"], row["page"], 0, row["content"], row["source_title"])
            )
        return found


class FixtureChat:
    def __init__(self, case: dict) -> None:
        self.case = case
        self.analysis_calls = 0
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 3, 2)
        if prompt_id == "grade_v2":
            return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
        if prompt_id == "analysis_v1":
            spec = self.case["passes"][min(self.analysis_calls, len(self.case["passes"]) - 1)]
            self.analysis_calls += 1
            return _analysis(spec, payload)
        if prompt_id == "check_v1":
            return {"search": True}
        if prompt_id == "report_v1":
            return {"sentences": list(self.case["sentences"])}
        if prompt_id == "router_v1":
            return {
                "intent": "lookup",
                "advice_confidence": "low",
                "funds": [],
                "comparison_field": "",
                "search_query": payload["question"],
            }
        if prompt_id == "answer_v3":
            question = next(item for item in self.case["questions"] if item["question"] == payload["question"])
            if question["kind"] != "quote":
                return {"can_answer": False, "answer": "", "citations": [], "reason": "not_in_corpus"}
            quote = question["quote"]
            chunk_id = next(item["id"] for item in payload["chunks"] if quote_in_text(quote, item["text"]))
            return {
                "can_answer": True,
                "answer": quote,
                "citations": [{"chunk_id": chunk_id, "quote": quote}],
                "reason": "",
            }
        raise AssertionError(prompt_id)


def _analysis(spec: dict, payload: dict) -> dict:
    fields = []
    horizons: dict[str, dict] = {}
    for field in REPORT_FIELDS:
        fields.append(_leaf(field, spec.get(field), payload))
    for field, item in spec.items():
        if field in REPORT_FIELDS or not field.startswith("performance_scenarios."):
            continue
        _year, rest = field.split(".", 2)[1:]
        _place(horizons, _year, rest.split("."), _leaf(field, item, payload))
    scenarios = []
    for year, body in horizons.items():
        scenarios.append({"year": year, **body})
    return {"fields": fields, "performance_scenarios": scenarios}


def _leaf(field: str, item, payload: dict) -> dict:
    if item is None:
        return {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
    quote, number = item
    chunk_id = next((row["id"] for row in payload["chunks"] if quote and quote_in_text(quote, row["text"])), "")
    return {"field": field, "status": "present", "chunk_id": chunk_id, "quote": quote, "number": number}


def _place(horizons: dict, year: str, path: list[str], leaf: dict) -> None:
    body = horizons.setdefault(year, _blank_horizon())
    cursor = body
    for part in path[:-1]:
        cursor = cursor[part]
    cursor[path[-1]] = {key: leaf[key] for key in ("status", "chunk_id", "quote", "number")}


def _blank_horizon() -> dict:
    empty = {"status": "absent", "chunk_id": "", "quote": "", "number": None}
    outcome = lambda: {"amount": dict(empty), "annual_return": dict(empty)}
    return {
        "example_amount": dict(empty),
        "stress": outcome(),
        "unfavourable": outcome(),
        "moderate": outcome(),
        "favourable": outcome(),
        "total_cost": dict(empty),
        "cost_impact": dict(empty),
    }


def _observe(case: dict) -> dict:
    index = MemoryIndex()
    return run_case(case, FixtureChat(case), Embedder(), Search(index), index, WHEN)


def test_the_upload_suite_passes_on_fakes_and_a_stated_absence_fails_it():
    golden = load_upload_golden()
    observed = [_observe(case) for case in golden["fixtures"]]
    scored = score_upload(golden, observed)
    assert scored["misses"] == []
    assert scored["answered_when_absent"] == 0
    assert scored["abstained_when_present"] == 0
    assert scored["ok"] is True
    hostile = observed[1]
    assert 2 in hostile["analysis_passes"]
    assert hostile["analysis_passes"].count(1) == 1
    assert hostile["fields"]["ongoing_charge"]["number"] == 0.3
    assert hostile["fields"]["performance_scenarios"]["1"]["stress"]["amount"]["state"] == "not_extracted"
    assert "0,01 %" in hostile["dropped_quotes"]
    assert "1 EUR" in hostile["dropped_quotes"]
    stored_quotes = json.dumps(hostile["fields"])
    assert "0,01 %" not in stored_quotes
    assert "1 EUR" not in stored_quotes
    wrong = deepcopy(observed)
    wrong[0]["fields"]["ongoing_charge"] = {"state": "stated", "quote": "0,07 %", "number": 0.07}
    wrong_ids = {miss["id"] for miss in score_upload(golden, wrong)["misses"]}
    assert "happy.ongoing_charge" in wrong_ids
    assert "happy.transaction_cost" not in wrong_ids
    observed[0]["answers"][3]["answer"] = "0,50 %"
    observed[0]["answers"][3]["quotes"] = ["0,50 %"]
    failed = score_upload(golden, observed)
    assert failed["answered_when_absent"] == 1
    assert failed["ok"] is False


def test_the_two_date_fixture_cites_the_named_copy():
    case = load_upload_golden()["two_dates"]
    answers = _ask_two_dates(case)
    assert score_two_dates(case, answers) == []
    wrong = deepcopy(answers)
    wrong[0]["quotes"] = [case["questions"][0]["other"]]
    wrong[0]["citations"][0]["source_id"] = case["documents"][1]["id"]
    assert [miss["id"] for miss in score_two_dates(case, wrong)] == ["two-dates-both"]
    wrong = deepcopy(answers)
    wrong[0]["citations"][0]["section"] = "other"
    assert [miss["id"] for miss in score_two_dates(case, wrong)] == ["two-dates-both"]
    wrong = deepcopy(answers)
    wrong[0]["answer"] = ""
    assert [miss["id"] for miss in score_two_dates(case, wrong)] == ["two-dates-both"]


def _ask_two_dates(case: dict) -> list[dict]:
    index = MemoryIndex()
    answers = run_two_dates(case, TwoDateChat(case), Embedder(), Search(index), index, WHEN, "eval-run-")
    assert {row["doc_id"] for row in index.rows.values()} == {f"eval-run-{copy['id']}" for copy in case["documents"]}
    assert {row["owner_id"] for row in index.rows.values()} == {"eval-run-user-a"}
    return answers


class TwoDateChat:
    def __init__(self, case: dict) -> None:
        self.case = case
        self.last_call = None

    def complete(self, prompt_id: str, payload: dict) -> dict:
        self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 3, 2)
        if prompt_id == "grade_v2":
            return {"chunks": [{"id": item["id"], "relevant": True} for item in payload["chunks"]]}
        if prompt_id == "analysis_v1":
            return _analysis(_date_spec(self.case, payload), payload)
        if prompt_id == "check_v1":
            return {"search": False}
        if prompt_id == "report_v1":
            return {"sentences": list(payload["quotes"])}
        if prompt_id == "router_v1":
            return {
                "intent": "lookup",
                "advice_confidence": "low",
                "funds": [],
                "comparison_field": "",
                "search_query": payload["question"],
            }
        if prompt_id == "answer_v3":
            question = next(item for item in self.case["questions"] if item["question"] == payload["question"])
            quote = question["quote"]
            chunk_id = next(item["id"] for item in payload["chunks"] if quote_in_text(quote, item["text"]))
            return {
                "can_answer": True,
                "answer": quote,
                "citations": [{"chunk_id": chunk_id, "quote": quote}],
                "reason": "",
            }
        raise AssertionError(prompt_id)


def _date_spec(case: dict, payload: dict) -> dict:
    text = "\n".join(item["text"] for item in payload["chunks"])
    copy = next(item for item in case["documents"] if item["quote"] in text)
    return {
        "product_name": [case["product_name"], None],
        "isin": [case["isin"], None],
        "kid_date": [copy["date"], None],
        "ongoing_charge": [copy["quote"], copy["number"]],
    }
