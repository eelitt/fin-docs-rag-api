import pytest

from fin_docs_rag.eval.upload import load_upload_golden
from fin_docs_rag.eval.upload_live import assemble_report, drop_fixtures, fixture_ids, require_clean


def test_a_dirty_tree_is_refused():
    with pytest.raises(ValueError, match="dirty"):
        require_clean(" M src/fin_docs_rag/eval/upload_live.py\n", "abc123")
    assert require_clean("", "abc123\n") == "abc123"
    with pytest.raises(ValueError, match="sha"):
        require_clean("", "  ")


def test_a_two_date_miss_fails_the_report():
    scored = {
        "ok": True,
        "version": "2026-12-02",
        "phases": {"assistant": {"passed": 1, "items": 1, "failures": []}},
        "answered_when_absent": 0,
        "abstained_when_present": 0,
        "misses": [],
        "tokens": {"analysis": 1},
    }
    miss = {"id": "two-dates-both", "phase": "assistant", "expected": "0,40 %", "actual": "0,55 %"}
    report = assemble_report(scored, [miss], _meta())
    assert report["ok"] is False
    assert report["misses"] == [miss]
    clean = assemble_report(scored, [], _meta())
    assert clean["ok"] is True
    assert clean["git_sha"] == "abc123"
    assert clean["deployment"] == "gpt-4.1-mini"
    assert clean["model_version"] == "2026-12-03"
    assert clean["golden_hash"] == "golden"
    assert clean["chunker_version"] == "chunker"
    assert clean["prompt_hashes"] == {"analysis_v1": "prompt"}


def test_drop_fixtures_clears_each_document():
    class Index:
        def __init__(self) -> None:
            self.calls = []

        def replace_document(self, doc_id: str, documents: list[dict]) -> None:
            self.calls.append((doc_id, list(documents)))

    index = Index()
    ids = fixture_ids(load_upload_golden())
    drop_fixtures(index, ids)
    assert index.calls == [(doc_id, []) for doc_id in ids]
    assert "two-dates-2025" in ids
    assert "two-dates-2026" in ids


def _meta() -> dict:
    return {
        "git_sha": "abc123",
        "deployment": "gpt-4.1-mini",
        "model_version": "2026-12-03",
        "golden_hash": "golden",
        "chunker_version": "chunker",
        "prompt_hashes": {"analysis_v1": "prompt"},
    }
