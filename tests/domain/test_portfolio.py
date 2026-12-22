import json
from pathlib import Path

from fin_docs_rag.domain.calculate import ongoing_comparison
from fin_docs_rag.domain.sheet import validate_sheet


def test_portfolio_comparisons_match_domain():
    root = Path(__file__).resolve().parents[2]
    snapshot = root / "frontend/src/snapshot"
    sheet = validate_sheet(json.loads((snapshot / "sheet.json").read_bytes()))
    ids = {fund["isin"] for fund in sheet["funds"]}
    sources = json.loads((root / "sources/manifest.json").read_bytes())
    assert ids == {isin for source in sources for isin in source["isins"]}
    assert len(ids) == 22
    assert json.loads((snapshot / "comparisons.json").read_bytes()) == {
        f"{a}-{b}": ongoing_comparison(sheet, a, b)["sentence"] for a in ids for b in ids if a != b
    }
