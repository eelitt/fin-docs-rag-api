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
_FIGURE = re.compile(rf"(?<![\d.,])((?:{_HYPHEN}|\+)?(?:\d{{1,3}}{_GROUP}|\d+)(?:[.,]\d+)?)")
_QUOTE_CAP = 400
_ONGOING_LABEL = re.compile(
    rf"Hallinnolliset maksut ja muut hallinto{_HYPHEN}?\s*tai toimin{_HYPHEN}?\s*ta{_HYPHEN}?\s*(?:kulut|maksut)"
    rf"|Hallinnointipalkkio ja muut hallinto{_HYPHEN}?\s*tai toimintakulut"
)
_KID_ANNUAL_ROW = re.compile(
    r"(?m)^[ \t]*(Jatkuvaluonteiset kulut \[vuosittain\][ \t]*\n"
    r"(?:[ \t]*\d+(?:[.,]\d+)?[ \t]+EUR[ \t]*\n)?"
    r"[ \t]*(\d+(?:[.,]\d+)?[ \t\u00a0]*%)[ \t]+vuodessa)\b",
    re.IGNORECASE,
)
_FIELD_LABELS = {
    "ongoing_charge": _ONGOING_LABEL.pattern + r"|hallinnolliset maksut|ongoing (?:costs?|charges?)|annual management fee",
    "entry_cost": r"osallistumiskulu\w*|osallistumismaksu\w*|merkintäpalkkio\w*|merkintä|entry (?:costs?|fees?)",
    "exit_cost": r"irtautumiskulu\w*|irtautumismaksu\w*|lunastuspalkkio\w*|lunastus|exit (?:costs?|fees?)",
    "transaction_cost": r"liiketoimikulu\w*|kaupankäyntikulu\w*|transaction costs?",
    "performance_fee": r"tulospalkkio\w*|tulosperusteis\w* palkkio\w*|palkkio|performance fees?",
    "holding_period": r"suositeltu sijoitusaika|recommended holding period|holding period",
    "sri": r"riski[- ]indikaattori\w*|riski[- ]?luok\w*|risk (?:indicator|class)",
    "product_name": r"tuotteen nimi|product name|(?:sijoitus)?rahasto",
    "manufacturer": r"valmistaja|kehittäjä|manufacturer",
    "share_class": r"osuuslaji|share class",
    "benchmark": r"vertailuindeksi|benchmark",
    "intended_investor": r"tarkoitet\w+ sijoittaja\w*|sijoittajatyyppi|intended investor",
    "depositary": r"säilytysyhteisö|depositary",
    "investor_compensation": r"korvausrahasto|investor compensation",
    "minimum_return": r"vähimmäistuotto\w*|minimum return",
    "example_amount": r"esimerkkisijoitus|example (?:investment|amount)",
    "total_cost": r"kokonaiskulut|total costs?",
    "cost_impact": r"kulujen vaikutus|cost impact",
}
_ROW_LABEL = re.compile(
    r"(?<!\w)(?:" + "|".join(f"(?P<{field}>{label})" for field, label in _FIELD_LABELS.items()) + r")(?!\w)",
    re.IGNORECASE,
)
_EXPLICIT_ABSENCE = re.compile(r"\b(?:not applicable|no (?:entry|exit|transaction|performance) (?:fee|cost)s?|"
                               r"ei sovellu|ei peritä|emme veloita)\b", re.IGNORECASE)
_SCENARIO = re.compile(
    r"^\s*(?P<stress>stressi|stressinäkymä|stress)\b|^\s*(?P<unfavourable>epäsuotuis\w*|unfavou?rable)|"
    r"^\s*(?P<moderate>kohtuullis\w*|moderate)|^\s*(?P<favourable>suotuis\w*|favou?rable)",
    re.IGNORECASE,
)
_HORIZON = re.compile(r"\b([15])\s+(?:vuosi|vuotta|year|years)\b", re.IGNORECASE)
_AMOUNT_UNIT = re.compile(r"\b(?:eur|euroa?|usd|gbp|sek)\b|[€$£]", re.IGNORECASE)
_PERCENT = re.compile(r"%|\b(?:prosent\w*|percent)\b", re.IGNORECASE)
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
        source_publisher=chunk.source_publisher,
        source_retrieved=chunk.source_retrieved,
        source_version=chunk.source_version,
    )


def checked_report(
    data: dict, chunks: list[Chunk], *, verified: dict[str, dict | None] | None = None,
) -> tuple[dict, list[dict]]:
    """Update the claims carried across passes. A None entry records a verified conflict."""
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
    verified = {} if verified is None else verified
    stored: dict = {}
    dropped: list[dict] = []
    for field in REPORT_FIELDS:
        stored[field] = _report_cell(by_field[field], by_id, verified, dropped)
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
        horizons[year] = _horizon(year, horizon, by_id, verified, dropped)
    for year in ("1", "5"):
        if year not in horizons and any(field.startswith(f"performance_scenarios.{year}.") for field in verified):
            horizons[year] = _horizon(year, None, by_id, verified, dropped)
    if horizons:
        stored["performance_scenarios"] = horizons
    return stored, dropped


def _report_cell(claim: dict, chunks: dict[str, Chunk], verified: dict[str, dict | None], dropped: list[dict]) -> dict:
    field = claim["field"]
    if field in verified and verified[field] is None:
        return SheetCell(state="not_extracted").to_dict()
    cell = _cell(claim, chunks, strict_row=True)
    if claim.get("status") == "present" and cell.state == "not_extracted":
        dropped.append(_rejected(claim, chunks.get(claim.get("chunk_id", ""))))

    prior = verified.pop(field, None)
    if prior is not None:
        previous = _cell(prior, chunks, strict_row=True)
        if previous.state != "not_extracted":
            if cell.state == "not_extracted":
                verified[field] = prior
                return previous.to_dict()
            if cell.state != previous.state or (
                cell.number is not None and previous.number is not None and not same_number(cell.number, previous.number)
            ):
                verified[field] = None
                return SheetCell(state="not_extracted").to_dict()
    if cell.state != "not_extracted":
        verified[field] = claim
    return cell.to_dict()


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


def _horizon(
    year: str, horizon: dict | None, chunks: dict[str, Chunk], verified: dict[str, dict | None], dropped: list[dict],
) -> dict:
    body: dict = {}
    for path in _HORIZON_LEAVES:
        leaf = horizon
        for part in path:
            leaf = leaf.get(part) if isinstance(leaf, dict) else None
        if horizon is not None and not isinstance(leaf, dict):
            raise ValueError("A performance scenario is missing a required figure.")
        field = f"performance_scenarios.{year}." + ".".join(path)
        claim = {**(leaf or {}), "field": field}
        cursor = body
        for part in path[:-1]:
            cursor = cursor.setdefault(part, {})
        cursor[path[-1]] = _report_cell(claim, chunks, verified, dropped)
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
    return {field: _cell(by_field[field], by_id, strict_row=True) for field in COLUMNS}


def _cell(claim: dict, chunks: dict[str, Chunk], strict_row: bool = False) -> SheetCell:
    status = claim.get("status")
    chunk = chunks.get(claim.get("chunk_id", ""))
    quote = claim.get("quote", "")
    field = claim["field"]
    if status not in {"present", "absent"} or not isinstance(quote, str) or chunk is None:
        return SheetCell(state="not_extracted")
    if not quote_in_text(quote, chunk.text):
        return SheetCell(state="not_extracted")
    if strict_row and (
        not evidence_row(field, chunk, quote)
        or (not _text_field(field) and conflicting_field_values(field, list(chunks.values())))
    ):
        return SheetCell(state="not_extracted")
    if status == "absent":
        state = "not_stated" if _EXPLICIT_ABSENCE.search(quote) else "not_extracted"
        return SheetCell(state=state)
    citation = citation_for(chunk, quote)
    if _text_field(field):
        return SheetCell(state="stated", quote=citation.quote, citation=citation)
    number = claim.get("number")
    if number is None:
        if strict_row and (field in {"sri", "holding_period"} or not quote_has_unit(field, quote)):
            return SheetCell(state="not_extracted")
        return SheetCell(state="stated", quote=citation.quote, citation=citation)
    if isinstance(number, bool) or not isinstance(number, (int, float)):
        return SheetCell(state="not_extracted")
    if not one_figure_matches(quote, float(number)):
        return SheetCell(state="not_extracted")
    if strict_row and (not quote_has_unit(field, citation.quote)
                       or (field == "sri" and number not in range(1, 8))):
        return SheetCell(state="not_extracted")
    return SheetCell(state="stated", quote=citation.quote, number=float(number), citation=citation)


def _text_field(field: str) -> bool:
    name = field.rsplit(".", 1)[-1]
    if name in _SCENARIO_NUMERIC:
        return False
    return field not in NUMERIC_COLUMNS and field not in NUMERIC_REPORT_FIELDS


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


def financial_fields(text: str) -> set[str]:
    fields = {hit.lastgroup for hit in _ROW_LABEL.finditer(text)}
    if re.search(r"\bjuokseva(?:t)? kulu(?:t)?\b", text, re.I):
        fields.add("ongoing_charge")
    return fields


def financial_field(text: str) -> str:
    fields = financial_fields(text)
    return next(iter(fields)) if len(fields) == 1 else ""


def quote_has_unit(field: str, quote: str) -> bool:
    if field == "holding_period":
        return bool(re.search(r"\b(?:kuukautta|kuukausi|months?|vuotta|vuosi|years?)\b", quote, re.I))
    if field.endswith(("amount", "total_cost")):
        return bool(_AMOUNT_UNIT.search(quote))
    if field in {"ongoing_charge", "entry_cost", "exit_cost", "transaction_cost", "performance_fee"}:
        return bool(_PERCENT.search(quote) or _AMOUNT_UNIT.search(quote))
    if field.endswith(("annual_return", "cost_impact")):
        return bool(_PERCENT.search(quote))
    return True


def evidence_row(field: str, chunk: Chunk, quote: str) -> str | None:
    if field == "isin":
        from fin_docs_rag.domain.isin import is_isin

        return quote if is_isin(quote) else None
    if field == "product":
        return quote if chunk.section in {"product", "what"} and re.search(
            r"\b(?:sijoittaa|invests|investment objective|seeks to)\b", quote, re.I
        ) else None
    if field == "kid_date":
        return quote if chunk.section in {"purpose", "product", "what"} and re.fullmatch(r"\d{1,2}\.\d{1,2}\.\d{4}", quote) else None
    if field.startswith("performance_scenarios."):
        return _scenario_row(field, chunk.text, quote)
    matches = [row for row in _labelled_rows(field, chunk.text) if quote_in_text(quote, row)]
    if field == "ongoing_charge" and chunk.section == "costs":
        matches.extend(
            hit[1] for hit in _KID_ANNUAL_ROW.finditer(chunk.text)
            if quote_in_text(quote, hit[1]) and quote_in_text(hit[2], quote)
        )
    if field == "sri" and not matches and chunk.section == "risks":
        matches = [line for line in chunk.text.splitlines()
                   if re.search(r"\bmääritetty\s+[1-7]\b", line, re.I) and quote_in_text(quote, line)]
    if len(set(matches)) == 1:
        return matches[0]
    return None


def _labelled_rows(field: str, text: str):
    for line in re.split(r"\n|(?<=[.!?])\s+", text):
        labels = list(_ROW_LABEL.finditer(line))
        for index, label in enumerate(labels):
            if label.lastgroup == field:
                end = labels[index + 1].start() if index + 1 < len(labels) else len(line)
                yield line[label.start():end].strip()


def citation_unit(currency: str) -> str:
    unit = currency.casefold()
    return {"€": "eur", "euro": "eur", "euroa": "eur", "$": "usd", "£": "gbp"}.get(unit, unit)


def conflicting_field_values(field: str, chunks: list[Chunk]) -> bool:
    values = set()
    for chunk in chunks:
        if field == "ongoing_charge" and chunk.section == "costs":
            values.update((figures_in(hit[2])[0], "%") for hit in _KID_ANNUAL_ROW.finditer(chunk.text))
        for row in _labelled_rows(field, chunk.text):
            figures = figures_in(row)
            if len(figures) == 1 and quote_has_unit(field, row):
                if field == "holding_period":
                    scale = 12 if re.search(r"\b(?:years?|vuosi|vuotta)\b", row, re.I) else 1
                    values.add((figures[0] * scale, "duration"))
                else:
                    currency = _AMOUNT_UNIT.search(row)
                    unit = "%" if _PERCENT.search(row) else citation_unit(currency.group()) if currency else ""
                    values.add((figures[0], unit))
    return len(values) > 1


def _scenario_row(field: str, text: str, quote: str) -> str | None:
    _, expected_year, *path = field.split(".")
    year = ""
    scenario = ""
    matches = []
    for line in text.splitlines():
        horizons = _HORIZON.findall(line)
        if len(horizons) > 1:
            year = scenario = ""
            continue
        if horizons:
            year, scenario = horizons[0], ""
        label = _SCENARIO.search(line)
        if label:
            scenario = label.lastgroup or ""
        if year != expected_year or not quote_has_unit(field, quote):
            continue
        if len(path) == 2:
            metric_label = r"^\s*(?:mahdollinen tuotto|amount after costs)" if path[1] == "amount" else (
                r"^\s*(?:keskimääräinen tuotto vuosittain|average annual return)"
            )
            if scenario != path[0] or (not label and not re.search(metric_label, line, re.I)):
                continue
        elif financial_field(line) != path[0]:
            continue
        if quote_in_text(quote, line):
            matches.append(line.strip())
    return matches[0] if len(set(matches)) == 1 else None
