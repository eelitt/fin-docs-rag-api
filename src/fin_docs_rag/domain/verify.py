import re

from fin_docs_rag.domain.models import (
    COLUMNS,
    NUMERIC_COLUMNS,
    NUMERIC_REPORT_FIELDS,
    REPORT_FIELDS,
    Chunk,
    Citation,
    SheetCell,
)

_GROUP = r"(?:[ \u00a0\u2009\u202f]\d{3})+"
_HYPHEN = r"[-‐‑\u2212]"
_FIGURE = re.compile(rf"(?<![\d.,])({_HYPHEN}?(?:\d{{1,3}}{_GROUP}|\d+)(?:[.,]\d+)?)")
_QUOTE_CAP = 400
_ONGOING_LABEL = re.compile(
    rf"Hallinnolliset maksut ja muut hallinto{_HYPHEN}?\s*tai toimin{_HYPHEN}?\s*ta{_HYPHEN}?\s*(?:kulut|maksut)"
    rf"|Hallinnointipalkkio ja muut hallinto{_HYPHEN}?\s*tai toimintakulut"
)
_ONGOING_STOP = re.compile(r"Liiketoimikulut|Kaupankäyntikulut")
_SCENARIO_NUMERIC = {"example_amount", "amount", "annual_return", "total_cost", "cost_impact"}
_HORIZON_LEAVES = (
    ("example_amount",),
    ("stress", "amount"),
    ("stress", "annual_return"),
    ("unfavourable", "amount"),
    ("unfavourable", "annual_return"),
    ("moderate", "amount"),
    ("moderate", "annual_return"),
    ("favourable", "amount"),
    ("favourable", "annual_return"),
    ("total_cost",),
    ("cost_impact",),
)


def collapse(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def figures_in(text: str) -> list[float]:
    found = []
    for match in _FIGURE.findall(collapse(text)):
        token = re.sub(r"[ \u00a0\u2009\u202f]", "", match).replace(",", ".")
        token = token.replace("\u2010", "-").replace("\u2011", "-").replace("\u2212", "-")
        found.append(float(token))
    return found


def same_number(left: float, right: float) -> bool:
    return round(left, 4) == round(right, 4)


def quote_in_text(quote: str, text: str) -> bool:
    folded = collapse(quote).casefold()
    if not folded or len(folded) > _QUOTE_CAP:
        return False
    haystack = collapse(text).casefold()
    start = 0
    while True:
        at = haystack.find(folded, start)
        if at < 0:
            return False
        if not _cuts_figure(haystack, at, at + len(folded)):
            return True
        start = at + 1


def _cuts_figure(text: str, start: int, end: int) -> bool:
    for match in _FIGURE.finditer(text):
        if match.end() <= start or match.start() >= end:
            continue
        if match.start() < start or match.end() > end:
            return True
    return False


def one_figure_matches(quote: str, number: float) -> bool:
    figures = figures_in(quote)
    return len(figures) == 1 and same_number(figures[0], number)


def figures_supported(answer: str, quotes: list[str]) -> bool:
    supported: list[float] = []
    for quote in quotes:
        supported.extend(figures_in(quote))
    return all(any(same_number(figure, item) for item in supported) for figure in figures_in(answer))


def grounded_answer(answer: str, citations: list[tuple[str, str]], chunks: dict[str, Chunk]) -> bool:
    if not answer.strip() or not citations:
        return False
    quotes: list[str] = []
    for chunk_id, quote in citations:
        chunk = chunks.get(chunk_id)
        if chunk is None or not quote_in_text(quote, chunk.text):
            return False
        quotes.append(quote)
    return figures_supported(answer, quotes)


def quote_failure(answer: str, citations: list[tuple[str, str]], chunks: dict[str, Chunk]) -> str | None:
    if grounded_answer(answer, citations, chunks):
        return None
    if not citations:
        return "quote not in the chunk"
    for chunk_id, quote in citations:
        folded = collapse(quote)
        if len(folded) > _QUOTE_CAP:
            return "quote longer than 400"
        chunk = chunks.get(chunk_id)
        if chunk is None or not quote_in_text(quote, chunk.text):
            return "quote not in the chunk"
    return "figure not in the quote"


def citation_for(chunk: Chunk, quote: str) -> Citation:
    return Citation(
        source_id=chunk.doc_id,
        title=chunk.title,
        quote=collapse(quote),
        page=chunk.page,
        section=chunk.section or None,
    )


def checked_report(data: dict, chunks: list[Chunk]) -> tuple[dict, list[dict]]:
    claims = data.get("fields")
    if not isinstance(claims, list):
        raise ValueError("The model did not return a list of fields.")
    by_field: dict[str, dict] = {}
    for claim in claims:
        field = claim.get("field")
        if not isinstance(field, str) or field not in REPORT_FIELDS:
            raise ValueError("The model sent a report field that is not in the report.")
        if field in by_field:
            raise ValueError(f"The model sent the field {field} twice.")
        by_field[field] = claim
    if set(by_field) != set(REPORT_FIELDS):
        missing = next(name for name in REPORT_FIELDS if name not in by_field)
        raise ValueError(f"The model left out {missing}.")
    by_id = {chunk.id: chunk for chunk in chunks}
    stored: dict = {}
    dropped: list[dict] = []
    for field in REPORT_FIELDS:
        claim = by_field[field]
        cell = _cell(claim, by_id, strict_row=True)
        stored[field] = cell.to_dict()
        if claim.get("status") == "present" and cell.state == "not_extracted":
            dropped.append(_rejected(claim, by_id.get(claim.get("chunk_id", ""))))
    scenarios = data.get("performance_scenarios") or []
    if not isinstance(scenarios, list):
        raise ValueError("The performance scenarios were not a list.")
    horizons: dict = {}
    for horizon in scenarios:
        if not isinstance(horizon, dict):
            raise ValueError("A performance scenario was not a record.")
        year = horizon.get("year")
        if year in horizons and year in ("1", "5"):
            raise ValueError(f"The model sent the {year}-year scenario twice.")
        if year not in ("1", "5"):
            raise ValueError("The model sent a scenario year that is not 1 or 5.")
        horizons[year] = _horizon(year, horizon, by_id, dropped)
    if horizons:
        stored["performance_scenarios"] = horizons
    return stored, dropped


def walk_leaves(value, prefix: str = ""):
    if isinstance(value, dict) and "state" in value:
        yield prefix, value
        return
    if isinstance(value, dict):
        for key, child in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            yield from walk_leaves(child, path)


def stated_quotes(value) -> list[str]:
    return [
        cell["quote"]
        for _path, cell in walk_leaves(value)
        if cell.get("state") == "stated" and cell.get("quote")
    ]


def _horizon(year: str, horizon: dict, chunks: dict[str, Chunk], dropped: list[dict]) -> dict:
    body: dict = {}
    for path in _HORIZON_LEAVES:
        leaf = horizon
        for part in path:
            leaf = leaf.get(part) if isinstance(leaf, dict) else None
        if not isinstance(leaf, dict):
            raise ValueError("A performance scenario is missing a required figure.")
        field = f"performance_scenarios.{year}." + ".".join(path)
        claim = {**leaf, "field": field}
        cell = _cell(claim, chunks, strict_row=True)
        cursor = body
        for part in path[:-1]:
            cursor = cursor.setdefault(part, {})
        cursor[path[-1]] = cell.to_dict()
        if leaf.get("status") == "present" and cell.state == "not_extracted":
            dropped.append(_rejected(claim, chunks.get(leaf.get("chunk_id", ""))))
    return body


def kept_sentences(sentences: list[str], quotes: list[str]) -> list[str]:
    allowed = {collapse(quote).casefold() for quote in quotes if quote}
    return [collapse(sentence) for sentence in sentences if collapse(sentence).casefold() in allowed]


def cells_from_claims(claims: list[dict], chunks: list[Chunk]) -> dict[str, SheetCell]:
    by_field: dict[str, dict] = {}
    for claim in claims:
        field = claim.get("field")
        if not isinstance(field, str) or field in by_field:
            raise ValueError("extract did not return each column once")
        by_field[field] = claim
    if set(by_field) != set(COLUMNS):
        raise ValueError("extract did not return each column once")
    by_id = {chunk.id: chunk for chunk in chunks}
    return {field: _cell(by_field[field], by_id) for field in COLUMNS}


def _cell(claim: dict, chunks: dict[str, Chunk], strict_row: bool = False) -> SheetCell:
    if claim.get("status") == "absent":
        return SheetCell(state="not_stated")
    if claim.get("status") != "present":
        return SheetCell(state="not_extracted")
    chunk = chunks.get(claim.get("chunk_id", ""))
    quote = claim.get("quote", "")
    if not isinstance(quote, str) or chunk is None or not quote_in_text(quote, chunk.text):
        return SheetCell(state="not_extracted")
    field = claim["field"]
    citation = citation_for(chunk, quote)
    if _text_field(field):
        return SheetCell(state="stated", quote=citation.quote, citation=citation)
    number = claim.get("number")
    if number is None:
        return SheetCell(state="stated", quote=citation.quote, citation=citation)
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        return SheetCell(state="not_extracted")
    if not one_figure_matches(quote, float(number)):
        return SheetCell(state="not_extracted")
    if strict_row and not _on_row(field, chunk.text, citation.quote):
        return SheetCell(state="not_extracted")
    return SheetCell(state="stated", quote=citation.quote, number=float(number), citation=citation)


def _text_field(field: str) -> bool:
    name = field.rsplit(".", 1)[-1]
    if name in _SCENARIO_NUMERIC:
        return False
    return field not in NUMERIC_COLUMNS and field not in NUMERIC_REPORT_FIELDS


_NEXT_SCENARIO = ("epäsuotuisa", "kohtuullinen", "suotuisa")


def _drop_reason(claim: dict, chunk: Chunk | None) -> str:
    quote = claim.get("quote", "")
    if not isinstance(quote, str) or chunk is None or not quote_in_text(quote, chunk.text):
        return "not a continuous copy"
    number = claim.get("number")
    if (
        isinstance(number, bool)
        or not isinstance(number, (int, float))
        or not one_figure_matches(quote, float(number))
    ):
        return "the number is not printed in the quote"
    return "not on that row"


def _rejected(claim: dict, chunk: Chunk | None) -> dict:
    return {**claim, "reason": _drop_reason(claim, chunk)}


def _on_row(field: str, text: str, quote: str) -> bool:
    if field == "ongoing_charge":
        window = _ongoing_window(text)
        return window is not None and collapse(quote).casefold() in window.casefold()
    if field.endswith("stress.amount"):
        return any(quote_in_text(quote, block) for block in _stress_blocks(text))
    return True


def _stress_blocks(text: str) -> list[str]:
    lines = text.splitlines()
    blocks = []
    index = 0
    while index < len(lines):
        if not collapse(lines[index]).casefold().startswith("stressi"):
            index += 1
            continue
        end = index + 1
        while end < len(lines):
            folded = collapse(lines[end]).casefold()
            if folded.startswith("stressi") or any(folded.startswith(name) for name in _NEXT_SCENARIO):
                break
            end += 1
        blocks.append("\n".join(lines[index:end]))
        index = end
    return blocks


def _ongoing_window(text: str) -> str | None:
    folded = collapse(text)
    label = _ONGOING_LABEL.search(folded)
    if label is None:
        return None
    window = folded[label.start() :]
    stop = _ONGOING_STOP.search(window)
    if stop is not None:
        window = window[: stop.start()]
    return window
