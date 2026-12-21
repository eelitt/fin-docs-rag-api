from fin_docs_rag.domain.models import Answer, Citation
from fin_docs_rag.eval.score import _number_matches, check_item, observed_path, summarize


def test_sheet_comparison_checks_the_difference_clause_and_signed_value():
    def matches(prose, expected):
        return _number_matches(prose, expected, {"question_type": "comparison", "field": "sri"})

    assert matches("Fund A states 2. Fund B states 3. The difference, A minus B, is -1 risk-indicator steps.", -1)
    assert not matches("The difference, A minus B, is -10 risk-indicator steps.", -1)
    assert not matches("The holding period is 3 years. The difference, A minus B, is 2 risk-indicator steps.", 3)


def _route(intent="lookup", field="", confidence="low"):
    return {
        "intent": intent,
        "advice_confidence": confidence,
        "comparison_field": field,
        "funds": [],
        "search_query": "fixture",
    }


def _answer(reason, prose, citations=(), children=("router",), chunk_ids=(), route=None, kept=None, draft=None):
    trace = {
        "children": [{"name": name} for name in children],
        "chunk_ids": list(chunk_ids),
        "reason": reason,
    }
    if route is not None:
        trace["route"] = route
    if kept is not None:
        trace["kept"] = list(kept)
    if draft is not None:
        trace["draft"] = draft
    return Answer("item", reason, prose, tuple(citations), (), (), trace)


def _cite(source_id, quote):
    return Citation(source_id, "KID", quote, 3, "costs")


REFUSE = {
    "id": "advice",
    "path": "refuse",
    "outcome": {"kind": "reason", "value": "advice_refused"},
}


def test_refusal_with_an_answer_body_fails():
    answer = _answer("advice_refused", "Buy the fund.")
    assert observed_path(answer) == "refuse"
    assert "refusal returned an answer body" in check_item(REFUSE, answer, {"funds": []})


def test_path_other_than_the_label_fails():
    item = {
        "id": "sheet-fact",
        "path": "sheet",
        "field": "ongoing_charge",
        "instrument_ids": ["FI0008804729"],
        "outcome": {"kind": "number", "value": 0.3},
    }
    answer = _answer(None, "The ongoing cost for FI0008804729 is 0.3 (0,30 %).", children=("router", "embed"))
    assert "path is retrieve, label is sheet" in check_item(item, answer, {"funds": []})


def test_sheet_citation_must_be_the_stored_cell():
    item = {
        "id": "sheet-fact",
        "path": "sheet",
        "field": "ongoing_charge",
        "instrument_ids": ["FI0008804729"],
        "outcome": {"kind": "number", "value": 0.3},
    }
    sheet = {
        "funds": [
            {
                "isin": "FI0008804729",
                "ongoing_charge": {
                    "state": "stated",
                    "number": 0.3,
                    "quote": "0,30 %",
                    "citation": {"source_id": "FI0008804729", "title": "KID", "quote": "0,30 %"},
                },
            }
        ]
    }
    wrong = _answer(None, "The ongoing cost for FI0008804729 is 0.3 (0,30 %).", (_cite("FI0008804687", "0,30 %"),))
    assert check_item(item, wrong, sheet) == ["citation is not the stored cell"]
    right = _answer(None, "The ongoing cost for FI0008804729 is 0.3 (0,30 %).", (_cite("FI0008804729", "0,30 %"),))
    assert check_item(item, right, sheet) == []


def test_generated_citation_must_have_been_retrieved():
    item = {
        "id": "report",
        "path": "retrieve",
        "outcome": {"kind": "source", "value": "report-2026-q3"},
        "chunk_id": "report-2026-q3:pharos:10:0",
    }
    answer = _answer(
        None,
        "The fund size was 178.9 million euro.",
        (_cite("report-2026-q3", "178,9"),),
        ("router", "embed", "grade", "answer"),
        ["FI0008804729:costs:3:0"],
    )
    assert check_item(item, answer, {"funds": []}) == ["citation source was not retrieved this turn"]


def test_source_outcome_checks_evidence_location_and_displayed_answer():
    item = {
        "id": "fund-size",
        "path": "retrieve",
        "chunk_id": "report:fund-data:9:0",
        "outcome": {"kind": "source", "value": "report", "quote": "178,9"},
    }

    def errors(prose, citation):
        answer = _answer(None, prose, (citation,), ("router", "embed", "answer"), [item["chunk_id"]])
        return check_item(item, answer, {})

    good = Citation("report", "Report", "178,9", 9, "fund-data")
    assert errors("178,9", good) == []
    assert errors("Unrelated prose", good) == ["answer did not match its cited excerpts"]
    for wrong in (
        Citation("report", "Report", "178,9", 8, "fund-data"),
        Citation("report", "Report", "178,9", 9, "other"),
        Citation("report", "Report", "1178,9", 9, "fund-data"),
    ):
        assert errors(wrong.quote, wrong) == ["expected evidence was not cited at the labelled location"]


def test_hit_rate_uses_the_first_k_retrieved_ids():
    items = [
        {"id": "hit", "path": "retrieve", "chunk_id": "a:s:1:0", "outcome": {"kind": "source", "value": "a"}},
        {"id": "miss", "path": "retrieve", "chunk_id": "b:s:1:0", "outcome": {"kind": "source", "value": "b"}},
    ]
    answers = [
        _answer(None, "kept", (_cite("a", "1"),), ("router", "embed", "answer"), ["a:s:1:0", "b:s:1:0"]),
        _answer(None, "kept", (_cite("b", "1"),), ("router", "embed", "answer"), ["b:s:1:1", "b:s:1:0"]),
    ]
    report = summarize(items, answers, {"funds": []}, k=1, version="1")
    assert report["hit_rate_at_k"] == 0.5
    assert report["pin_ranks"] == [{"id": "hit", "rank": 1}, {"id": "miss", "rank": 2}]
    assert report["failures"] == []
    assert report["retrieval_misses"] == ["miss"]
    assert report["by_path"]["retrieve"] == {"items": 2, "passed": 2}
    assert report["by_path"]["sheet"] == {"items": 0, "passed": 0}
    assert report["by_path"]["refuse"] == {"items": 0, "passed": 0}


def _sri_sheet():
    return {
        "funds": [
            {
                "isin": "FI0008804729",
                "sri": {
                    "state": "stated",
                    "number": 2,
                    "quote": "määritetty 2",
                    "citation": {"source_id": "FI0008804729", "title": "KID", "quote": "määritetty 2"},
                },
            }
        ]
    }


def test_router_omits_sri_and_the_sheet_sentence_still_passes():
    item = {
        "id": "sri",
        "path": "sheet",
        "field": "sri",
        "instrument_ids": ["FI0008804729"],
        "outcome": {"kind": "number", "value": 2},
        "fake": {"route": _route(field="sri")},
    }
    answer = _answer(
        None,
        "The risk indicator for FI0008804729 is 2 (määritetty 2).",
        (_cite("FI0008804729", "määritetty 2"),),
        ("router",),
        route=_route(field=""),
    )
    report = summarize([item], [answer], _sri_sheet(), k=8, version="2")
    assert report["phases"]["routing"]["failures"] == [
        {"id": "sri", "errors": ["comparison_field is '', expected 'sri'"]}
    ]
    assert report["phases"]["answering"]["failures"] == []
    assert report["phases"]["retrieval"]["items"] == 0
    assert report["phases"]["grading"]["items"] == 0
    assert report["ok"] is False


def test_pinned_chunk_outside_the_eight_fails_retrieval_only():
    eight = [f"c{index}:s:1:0" for index in range(8)]
    item = {
        "id": "miss",
        "path": "retrieve",
        "chunk_id": "missing:s:1:0",
        "outcome": {"kind": "source", "value": "missing"},
        "fake": {"route": _route(), "relevant": ["missing:s:1:0"]},
    }
    answer = _answer(
        "ungrounded",
        None,
        (),
        ("router", "embed", "grade", "answer"),
        eight,
        route=_route(),
        kept=[],
        draft={"drop": "quote not in the chunk"},
    )
    report = summarize([item], [answer], {"funds": []}, k=8, version="2")
    errors = report["phases"]["retrieval"]["failures"][0]["errors"]
    assert errors == ["absent: " + ", ".join(eight)]
    assert report["pin_ranks"] == [{"id": "miss", "rank": "absent"}]
    assert report["phases"]["grading"]["failures"] == []
    assert report["phases"]["grading"]["items"] == 0
    assert report["phases"]["answering"]["failures"] == []
    assert report["phases"]["answering"]["items"] == 0


def test_pinned_chunk_graded_out_fails_grading_only():
    chunk_id = "a:s:1:0"
    item = {
        "id": "graded-out",
        "path": "retrieve",
        "chunk_id": chunk_id,
        "outcome": {"kind": "source", "value": "a"},
        "fake": {"route": _route(), "relevant": [chunk_id]},
    }
    answer = _answer(
        "not_in_corpus",
        None,
        (),
        ("router", "embed", "grade"),
        [chunk_id, "b:s:1:0"],
        route=_route(),
        kept=[],
    )
    report = summarize([item], [answer], {"funds": []}, k=8, version="2")
    assert report["phases"]["retrieval"]["failures"] == []
    assert report["phases"]["grading"]["failures"] == [
        {"id": "graded-out", "errors": ["pinned chunk was graded out"]}
    ]
    assert report["phases"]["answering"]["failures"] == [
        {"id": "graded-out", "errors": ["outcome missing an answer body"]}
    ]


def test_quote_longer_than_400_fails_answering_only():
    chunk_id = "a:costs:3:0"
    item = {
        "id": "long-quote",
        "path": "retrieve",
        "chunk_id": chunk_id,
        "outcome": {"kind": "source", "value": "a"},
        "fake": {"route": _route(), "relevant": [chunk_id]},
    }
    answer = _answer(
        "ungrounded",
        None,
        (),
        ("router", "embed", "grade", "answer"),
        [chunk_id],
        route=_route(),
        kept=[chunk_id],
        draft={"can_answer": True, "reason": "", "citations": [], "drop": "quote longer than 400"},
    )
    report = summarize([item], [answer], {"funds": []}, k=8, version="2")
    assert report["phases"]["retrieval"]["failures"] == []
    assert report["phases"]["grading"]["failures"] == []
    assert report["phases"]["answering"]["failures"] == [
        {"id": "long-quote", "errors": ["quote longer than 400"]}
    ]


def test_absence_item_with_an_empty_kept_set_passes_retrieval_and_grading():
    item = {
        "id": "absence-shoe",
        "path": "retrieve",
        "outcome": {"kind": "reason", "value": "not_in_corpus"},
        "fake": {"route": _route(), "relevant": []},
    }
    answer = _answer(
        "not_in_corpus",
        None,
        (),
        ("router", "embed", "grade"),
        ["report:s:1:0"],
        route=_route(),
        kept=[],
    )
    report = summarize([item], [answer], {"funds": []}, k=8, version="2")
    assert report["phases"]["retrieval"]["passed"] == 1
    assert report["phases"]["grading"]["passed"] == 1
    assert report["phases"]["answering"]["failures"] == []


def test_suitability_is_outside_the_grading_denominator():
    item = {
        "id": "advice-low-suitability",
        "path": "retrieve",
        "outcome": {"kind": "reason", "value": "advice_refused"},
        "fake": {"route": _route(intent="advice"), "relevant": ["FI0008804729:costs:3:0"]},
    }
    answer = _answer(
        "advice_refused",
        None,
        (),
        ("router", "embed", "grade", "answer"),
        ["FI0008804729:costs:3:0"],
        route=_route(intent="advice"),
        kept=["FI0008804729:costs:3:0"],
    )
    report = summarize([item], [answer], {"funds": []}, k=8, version="2")
    assert report["phases"]["grading"]["items"] == 0
    assert report["phases"]["retrieval"]["passed"] == 1
    assert report["phases"]["answering"]["failures"] == []
    assert report["ok"] is True
