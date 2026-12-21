import hashlib
import json
import os
from pathlib import Path

import pymupdf

from fin_docs_rag.domain.chunking import chunk_document
from fin_docs_rag.domain.models import COLUMNS
from fin_docs_rag.domain.verify import quote_in_text, same_number
from fin_docs_rag.eval.run import prompt_versions
from fin_docs_rag.ingest.parse_pdf import parse_pdf
from fin_docs_rag.ingest.run import PDFS, ROOT
from fin_docs_rag.ingest.sheet import extract_sheet_document
from fin_docs_rag.trace import cost_usd

GOLDEN = ROOT / "eval" / "sheet" / "golden.json"


def fixture_pdf(case: dict) -> bytes:
    if "pages" not in case:
        return (PDFS / f"{case['id']}.pdf").read_bytes()
    with pymupdf.open() as pdf:
        for text in case["pages"]:
            pdf.new_page().insert_text((48, 48), text, fontsize=11)
        return pdf.tobytes(no_new_id=True)


def score_document(case: dict, chunks, chat) -> list[dict]:
    by_id = {chunk.id: chunk for chunk in chunks}
    for field in COLUMNS:
        label = case["fields"][field]
        if not any(
            chunk.section == label["section"] and quote_in_text(label["quote"], chunk.text)
            for chunk in chunks
        ):
            raise ValueError(f"{case['id']}.{field} evidence is missing from the fixture")
    raw, verified, final = extract_sheet_document(case["id"], chunks, chat)
    claims = {claim["field"]: claim for claim in raw}
    misses = []
    for field in COLUMNS:
        want = case["fields"][field]
        claim = claims[field]
        raw_state = {"present": "stated", "absent": "not_stated"}.get(claim.get("status"), "not_extracted")
        chunk = by_id.get(claim.get("chunk_id"))
        raw_quote = claim.get("quote")
        raw_supported = bool(
            chunk and chunk.section == want["section"] and isinstance(raw_quote, str)
            and quote_in_text(raw_quote, chunk.text) and quote_in_text(want["quote"], raw_quote)
        )
        observations = [("raw", raw_state, claim.get("number"), raw_supported)]
        for phase, cell in (("verified", verified[field]), ("final", final[field])):
            citation = cell.citation
            supported = raw_supported if cell.state == "not_stated" else bool(
                citation and citation.source_id == case["id"] and citation.section == want["section"]
                and quote_in_text(want["quote"], citation.quote)
            )
            observations.append((phase, cell.state, cell.number, supported))
        for phase, state, number, supported in observations:
            issue = _issue(want, state, number, supported)
            if issue:
                misses.append({"id": f"{case['id']}.{field}", "phase": phase, "actual": issue})
    return misses


def _issue(want: dict, state: str, number, supported: bool) -> str:
    expected = want.get("state", "stated")
    if state == "not_stated" and (expected != state or not supported):
        return "unsupported absence"
    if state != "stated":
        return "missing field" if state != expected else ""
    if expected != "stated":
        return "unsupported extraction"
    value = want.get("number")
    if value is not None and (type(number) not in (int, float) or not same_number(value, number)):
        return "incorrect value"
    return "" if supported else "unsupported extraction"


def run_sheet(golden: dict, chat) -> dict:
    misses = []
    calls = {}
    hashes = {}
    for case in golden["fixtures"]:
        doc_id = case["id"]
        pdf = fixture_pdf(case)
        if "pages" not in case:
            hashes[doc_id] = hashlib.sha256(pdf).hexdigest()
        pages = parse_pdf(pdf)
        chunks = chunk_document(doc_id, [(page.number, page.text) for page in pages], "kid")
        misses.extend(score_document(case, chunks, chat))
        calls[doc_id] = chat.last_call
    fields = len(calls) * len(COLUMNS)
    phases = {}
    for phase in ("raw", "verified", "final"):
        failures = [miss for miss in misses if miss["phase"] == phase]
        phases[phase] = {"items": fields, "passed": fields - len(failures), "failures": failures}
    return {
        "ok": not phases["final"]["failures"],
        "version": golden["version"],
        "phases": phases,
        "misses": misses,
        "pdf_hashes": hashes,
        "model_versions": sorted({call.model_version for call in calls.values()}),
        "total_tokens": sum(call.input_tokens + call.output_tokens for call in calls.values()),
        "cost_usd": cost_usd([("extract", call) for call in calls.values()]),
        "latency_ms": {doc_id: call.latency_ms for doc_id, call in calls.items()},
    }


def main() -> None:
    from fin_docs_rag.composition import build_chat
    from fin_docs_rag.config import load_env_file, settings_from_env
    from fin_docs_rag.eval.staging import emit_report, log_artifact

    load_env_file(ROOT / ".env")
    raw = GOLDEN.read_bytes()
    report = run_sheet(json.loads(raw), build_chat(settings_from_env()))
    report.update(golden_hash=hashlib.sha256(raw).hexdigest(), prompt_hashes=prompt_versions(ROOT / "prompts"))
    if uri := os.environ.get("MLFLOW_TRACKING_URI"):
        log_artifact("sheet-extraction", report, uri)
    emit_report("sheet-extraction", report)
    if not report["ok"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
