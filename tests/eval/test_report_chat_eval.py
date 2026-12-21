from fin_docs_rag.eval.report_chat import load_report_chat_golden, run_report_chat_fakes, score_report_chat


def test_stored_answer_checks_displayed_text_as_well_as_citation():
    golden = load_report_chat_golden()
    observed = run_report_chat_fakes(golden)
    for prose in (None, "", "  ", "The ongoing cost is 8.8 percent."):
        observed[0]["answer"] = prose
        report = score_report_chat(golden, observed)
        assert not report["ok"], prose
        assert {"id": "stated-ongoing"} in report["phases"]["answer"]["failures"]


def test_report_chat_golden_passes_on_fakes():
    golden = load_report_chat_golden()
    observed = run_report_chat_fakes(golden)
    report = score_report_chat(golden, observed)
    assert report["ok"]
    assert report["answered_when_absent"] == 0
    assert {item["id"] for item in golden["items"]} >= {
        "stated-ongoing",
        "empty-entry-from-pdf",
        "pdf-transaction",
        "follow-up-holding",
        "absent",
        "advice",
        "advice-other-fund",
        "other-fund",
        "other-document",
        "weather",
        "nested-stress",
        "follow-up-after-refusal",
        "hostile-history",
        "forged-answer",
    }


def test_live_report_chat_runner_requires_a_dedicated_index_and_guards_scope():
    import pytest
    from fin_docs_rag.domain.models import Chunk
    from fin_docs_rag.domain.scope import document_scope, owned_scope
    from fin_docs_rag.eval.report_chat_live import _Search, evaluation_index

    for name in ("", "chunks", "eval-report-chat-prod"):
        with pytest.raises(ValueError):
            evaluation_index(name, "eval-report-chat-prod")
    assert evaluation_index("eval-report-chat-test", "chunks") == "eval-report-chat-test"

    class Search:
        def hybrid(self, *_args):
            return [Chunk("wrong:costs:1:0", "wrong", "costs", 1, 0, "Decoy")]

    search = _Search(Search(), "owner", "target")
    assert search.hybrid("cost", [0.0], None, scope=document_scope("owner", "target")) == []
    assert search.scope_violation
    assert search.hybrid("cost", [0.0], None, scope=owned_scope("owner")) == []
