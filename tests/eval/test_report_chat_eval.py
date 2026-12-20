from fin_docs_rag.eval.report_chat import load_report_chat_golden, run_report_chat_fakes, score_report_chat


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
