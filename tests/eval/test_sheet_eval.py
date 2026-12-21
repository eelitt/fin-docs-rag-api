import json

from fin_docs_rag.domain.models import COLUMNS
from fin_docs_rag.eval.sheet import GOLDEN, run_sheet
from fin_docs_rag.ports import ModelCall


def test_sheet_eval_validates_fixture_labels_and_exposes_a_repaired_extraction_miss():
    class Chat:
        last_call = None

        def complete(self, prompt_id, payload):
            self.last_call = ModelCall(prompt_id, "fake", "fake", 1, 2, 1)
            return {"columns": [
                {"field": field, "status": "absent", "chunk_id": "", "quote": "", "number": None}
                for field in COLUMNS
            ]}

    report = run_sheet(json.loads(GOLDEN.read_bytes()), Chat())
    field = "FI0008804729.ongoing_charge"
    assert {row["phase"] for row in report["misses"] if row["id"] == field} == {"raw", "verified"}
    assert report["phases"]["raw"]["items"] == 18
    assert report["total_tokens"] == 9
    assert not report["ok"]
