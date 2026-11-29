from pathlib import Path

from fin_docs_rag.adapters.openai_chat import _SCHEMAS
from fin_docs_rag.adapters.prompts import FilePrompts

_ROOT = Path(__file__).resolve().parents[2] / "prompts"
_SRI = "A risk indicator sets comparison_field to sri."


def test_prompt_files_load_by_id():
    prompts = FilePrompts(_ROOT)
    for prompt_id in ("router_v1", "grade_v2", "answer_v2", "extract_v1"):
        text = prompts.load(prompt_id)
        assert "ongoing_charge" in text or prompt_id != "router_v1"
        assert text.strip()


def test_router_prompt_and_schema_name_sri_for_a_risk_indicator():
    assert _SRI in FilePrompts(_ROOT).load("router_v1")
    assert _SCHEMAS["router_v1"]["properties"]["comparison_field"]["description"] == _SRI
