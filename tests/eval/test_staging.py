import json
from copy import deepcopy

import pytest

from fin_docs_rag.eval.staging import SUITES, FixtureIndex, compare_dirs, compare_reports


def test_staging_comparison_rejects_mismatches_and_reports_regressions(tmp_path):
    baseline = {
        "snapshot": "snapshot-one", "golden_hash": "labels", "model_versions": ["model"],
        "chat_deployment": "chat", "embedding_deployment": "embedding", "sheet_hash": "sheet",
        "git_sha": "baseline", "prompt_hashes": {"router": "one"}, "ok": True,
        "phases": {"answering": {"items": 1, "passed": 1, "failures": []}},
    }
    candidate = deepcopy(baseline)
    candidate.update(git_sha="candidate", ok=False)
    candidate["phases"]["answering"].update(passed=0, failures=[{"id": "test-item"}])
    assert compare_reports(baseline, candidate)["regressions"] == [{"phase": "answering", "id": "test-item"}]
    for key in ("snapshot", "sheet_hash", "model_versions"):
        with pytest.raises(ValueError, match=key):
            compare_reports(baseline, {**candidate, key: "different"})
    first, second = tmp_path / "baseline", tmp_path / "candidate"
    first.mkdir()
    second.mkdir()
    for suite in SUITES:
        (first / f"{suite}.json").write_text(json.dumps(baseline))
        (second / f"{suite}.json").write_text(json.dumps(candidate))
    assert set(compare_dirs(first, second)) == set(SUITES)
    (second / "upload.json").unlink()
    with pytest.raises(FileNotFoundError):
        compare_dirs(first, second)


def test_fixture_write_waits_and_cleanup_continues_after_a_failure(monkeypatch):
    delays = []
    monkeypatch.setattr("fin_docs_rag.eval.staging.time.sleep", delays.append)

    class Search:
        def __init__(self):
            self.writes = []
            self.keys = {}
            self.delay = True

        def replace_document(self, doc_id, rows):
            self.writes.append((doc_id, rows))
            if not rows and doc_id == "first":
                raise RuntimeError("delete failed")
            self.keys[doc_id] = {row["chunk_key"] for row in rows}

        def document_keys(self, doc_id):
            if self.delay:
                self.delay = False
                return set()
            return self.keys[doc_id]

    search = Search()
    index = FixtureIndex(search)
    index.replace_document("first", [{"chunk_key": "first_0"}])
    index.replace_document("second", [{"chunk_key": "second_0"}])
    assert delays == [1]
    with pytest.raises(ExceptionGroup):
        index.cleanup()
    assert search.writes[-2:] == [("first", []), ("second", [])]
