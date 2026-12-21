import pytest

from fin_docs_rag.domain.report_chat import (
    known_context,
    map_report_field,
    out_of_context,
    report_answer,
    stated_cell,
)


def _cite(quote: str) -> dict:
    return {"source_id": "doc-1", "title": "Kid", "page": 3, "section": "costs", "quote": quote}


def _stated(quote: str, number=None) -> dict:
    cell = {"state": "stated", "quote": quote, "citation": _cite(quote)}
    if number is not None:
        cell["number"] = number
    return cell


FIELDS = {
    "product_name": _stated("Lyhytkorko"),
    "isin": _stated("FI0008804729"),
    "ongoing_charge": _stated("0,30 %", 0.3),
    "holding_period": _stated("1 vuosi", 1),
    "entry_cost": {"state": "not_stated"},
    "sri": {"state": "not_extracted"},
    "performance_scenarios": {
        "1": {
            "stress": {
                "annual_return": _stated("-3,76 %", -3.76),
                "amount": _stated("9620", 9620),
            }
        }
    },
}


def test_english_and_finnish_phrases_map_to_one_report_field():
    assert map_report_field("What is the ongoing cost?") == "ongoing_charge"
    assert map_report_field("Mikä on hallinnolliset maksut?") == "ongoing_charge"
    assert map_report_field("What is the holding period?") == "holding_period"
    assert map_report_field("Mikä on suositeltu sijoitusaika?") == "holding_period"
    assert map_report_field("What is the risk indicator?") == "sri"


def test_bare_cost_two_fields_and_unclear_maps_do_not_pick_a_cell():
    assert map_report_field("What is the cost?") is None
    assert map_report_field("What is the ongoing cost and the holding period?") is None
    assert map_report_field("Tell me about this fund") is None


def test_nested_scenario_maps_when_horizon_and_scenario_are_named():
    assert map_report_field("What is the 1 year stress return?") == "performance_scenarios.1.stress.annual_return"
    assert map_report_field("Mikä on 5 vuoden epäsuotuisa tuotto?") == "performance_scenarios.5.unfavourable.annual_return"
    assert map_report_field("What is the 5 years example amount?") == "performance_scenarios.5.example_amount"
    assert map_report_field("What is the stress return?") is None


@pytest.mark.parametrize("question", [
    "What is the 15 year stress return?",
    "What is the 1.5 year stress return?",
    "Compare the 1 year and 5 year stress returns.",
    "Compare the 1 year stress and moderate returns.",
    "What is the 1 year stress amount and annual return?",
    "What is the ongoing cost of an unlisted fund?",
])
def test_ambiguous_lookup_does_not_pick_a_cell(question):
    assert map_report_field(question) is None


def test_lookup_accepts_the_current_subject():
    known = {"isin": "FI0008804729", "product_name": "Lyhytkorko"}
    assert map_report_field("What is the ongoing cost of this report?") == "ongoing_charge"
    assert map_report_field("What is the ongoing cost for Lyhytkorko?", known) == "ongoing_charge"
    assert map_report_field("What is the ongoing cost of ISIN FI0008804729?", known) == "ongoing_charge"


def test_stated_cell_answers_from_the_stored_quote():
    cell = stated_cell(FIELDS, "ongoing_charge")
    prose, citation = report_answer("ongoing_charge", cell)
    assert cell["state"] == "stated"
    assert "0,30 %" in prose
    assert citation.quote == "0,30 %"
    assert stated_cell(FIELDS, "entry_cost") is None
    assert stated_cell(FIELDS, "sri") is None


def test_another_known_fund_or_owned_document_is_out_of_context():
    known = known_context(
        document_id="doc-1",
        document_name="lyhyt.pdf",
        report={"fields": FIELDS},
        others=[{"id": "doc-2", "name": "pharos.pdf", "isin": "FI0008801907", "product_name": "Pharos"}],
        shelf=[{"isin": "FI0008804687", "product": "Rahasto sijoittaa korkoihin."}],
    )
    assert out_of_context("What is the ongoing cost of FI0008801907?", known)
    assert out_of_context("What is the ongoing cost of FI0008804729 and FI0008801907?", known)
    assert out_of_context("What does pharos.pdf say?", known)
    assert out_of_context("What is the ongoing cost of Rahasto sijoittaa korkoihin.?", known)
    assert not out_of_context("What is the ongoing cost of FI0008804729?", known)
    assert not out_of_context("What is the weather in Helsinki?", known)
    assert not out_of_context("What is the ongoing cost of Unknown Fund XYZ?", known)
    assert not out_of_context("What is the ongoing cost of Shelf Fund?", known)


def test_empty_report_isin_uses_an_isin_in_the_document_name():
    fields = {key: value for key, value in FIELDS.items() if key != "isin"}
    known = known_context(
        document_id="doc-1",
        document_name="FI0008804729.pdf",
        report={"fields": fields},
        others=[],
        shelf=[],
    )
    assert known["isin"] == "FI0008804729"
    assert not out_of_context("What is the ongoing cost of FI0008804729?", known)
    assert out_of_context("What is the ongoing cost of FI0008801907?", known)
