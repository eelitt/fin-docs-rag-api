import math
import re
from datetime import date

from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import COLUMNS, NUMERIC_COLUMNS
from fin_docs_rag.domain.verify import one_figure_matches


def validate_sheet(sheet: object) -> dict:
    if not isinstance(sheet, dict) or not isinstance(sheet.get("funds"), list):
        raise ValueError("sheet needs a funds list")
    if "grounding_version" in sheet and (
        type(sheet["grounding_version"]) is not int or sheet["grounding_version"] < 1
    ):
        raise ValueError("invalid sheet grounding version")
    seen = set()
    for row in sheet["funds"]:
        isin = row.get("isin") if isinstance(row, dict) else None
        if not isinstance(isin, str) or not is_isin(isin) or isin in seen:
            raise ValueError("invalid or duplicate shelf ISIN")
        seen.add(isin)
        for field in COLUMNS:
            if not _valid_cell(field, row.get(field)):
                raise ValueError(f"{isin} has an invalid {field} cell")
    return sheet


def _valid_cell(field: str, cell: object) -> bool:
    if not isinstance(cell, dict):
        return False
    state = cell.get("state")
    if state in ("not_extracted", "not_stated"):
        return set(cell) == {"state"}
    quote = cell.get("quote")
    if state != "stated" or not _text(quote) or not _valid_citation(cell.get("citation"), quote):
        return False
    if "passage" in cell and not _text(cell["passage"]):
        return False
    if "number" not in cell:
        return field not in ("sri", "holding_period")
    number = cell["number"]
    if field not in NUMERIC_COLUMNS or type(number) not in (int, float):
        return False
    try:
        if not math.isfinite(number) or not one_figure_matches(quote, number):
            return False
    except OverflowError:
        return False
    if field == "sri":
        return number in range(1, 8)
    if field == "holding_period":
        return number > 0
    return True


def _valid_citation(citation: object, quote: str) -> bool:
    if not isinstance(citation, dict) or not _text(citation.get("source_id")):
        return False
    if not isinstance(citation.get("title"), str) or citation.get("quote") != quote:
        return False
    if "page" in citation and (type(citation["page"]) is not int or citation["page"] < 1):
        return False
    if "section" in citation and not _text(citation["section"]):
        return False
    fields = ("source_publisher", "source_retrieved", "source_version")
    if not any(key in citation for key in fields):
        return True
    if not all(_text(citation.get(key)) for key in fields):
        return False
    try:
        date.fromisoformat(citation["source_retrieved"])
    except ValueError:
        return False
    return re.fullmatch(r"[a-f0-9]{64}", citation["source_version"]) is not None


def _text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())
