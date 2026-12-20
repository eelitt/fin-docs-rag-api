from fin_docs_rag.domain.calculate import format_number
from fin_docs_rag.domain.isin import isins_in
from fin_docs_rag.domain.models import Citation, cell_from_dict
from fin_docs_rag.domain.verify import walk_leaves

_PHRASES = {
    "product_name": ("product_name", "product name", "tuote"),
    "manufacturer": ("manufacturer", "valmistaja"),
    "isin": ("isin",),
    "kid_date": ("kid_date", "kid date", "avaimetietoasiakirja"),
    "share_class": ("share_class", "share class", "osuuslaji"),
    "benchmark": ("benchmark", "vertailuindeksi"),
    "intended_investor": ("intended_investor", "intended investor", "sijoittajatyyppi"),
    "depositary": ("depositary", "säilytysyhteisö"),
    "investor_compensation": ("investor_compensation", "investor compensation", "sijoittajien korvausrahasto"),
    "minimum_return": ("minimum_return", "minimum return", "vähimmäistuotto"),
    "sri": ("sri", "risk indicator", "riski-indikaattori", "riski indikaattori"),
    "holding_period": ("holding_period", "holding period", "recommended holding period", "suositeltu sijoitusaika"),
    "ongoing_charge": (
        "ongoing_charge",
        "ongoing cost",
        "hallinnolliset maksut",
        "hallinnointipalkkio",
    ),
    "entry_cost": ("entry_cost", "entry cost", "osallistumiskulut"),
    "exit_cost": ("exit_cost", "exit cost", "irtautumiskulut"),
    "transaction_cost": ("transaction_cost", "transaction cost", "liiketoimikulut", "liiketoimikulu"),
    "performance_fee": ("performance_fee", "performance fee", "tulosperusteiset palkkiot"),
}
_LABEL = {
    "product_name": "product name",
    "manufacturer": "manufacturer",
    "isin": "ISIN",
    "kid_date": "KID date",
    "share_class": "share class",
    "benchmark": "benchmark",
    "intended_investor": "intended investor",
    "depositary": "depositary",
    "investor_compensation": "investor compensation",
    "minimum_return": "minimum return",
    "sri": "risk indicator",
    "holding_period": "holding period",
    "ongoing_charge": "ongoing cost",
    "entry_cost": "entry cost",
    "exit_cost": "exit cost",
    "transaction_cost": "transaction cost",
    "performance_fee": "performance fee",
}
_YEARS = (("1", ("1 year", "1-year", "1 vuosi", "1 vuoden")), ("5", ("5 year", "5 years", "5-year", "5 vuotta", "5 vuoden")))
_SCENARIOS = (
    ("stress", ("stress",)),
    ("unfavourable", ("unfavourable", "unfavorable", "epäsuotuisa")),
    ("moderate", ("moderate", "kohtuullinen")),
    ("favourable", ("favourable", "favorable", "suotuisa")),
)
_LEAVES = (
    ("annual_return", ("annual return", "return", "tuotto")),
    ("amount", ("amount",)),
)
_HORIZON_LEAVES = (
    ("example_amount", ("example amount",)),
    ("total_cost", ("total cost",)),
    ("cost_impact", ("cost impact",)),
)
_SURE_ADVICE = (
    "should i buy",
    "pitäisikö minun ostaa",
    "split my savings",
    "good investment",
    "suitable for me",
)


def sure_advice(question: str) -> bool:
    folded = question.casefold()
    return any(phrase in folded for phrase in _SURE_ADVICE)


def map_report_field(question: str) -> str | None:
    unique = named_report_fields(question)
    if len(unique) != 1:
        return None
    return unique[0]


def named_report_fields(question: str) -> list[str]:
    folded = question.casefold()
    found: list[str] = []
    nested = _nested_path(folded)
    if nested:
        found.append(nested)
    for field, phrases in _PHRASES.items():
        if any(phrase in folded for phrase in phrases):
            found.append(field)
    return list(dict.fromkeys(found))


def stated_cell(fields: dict, path: str) -> dict | None:
    cell = dict(walk_leaves(fields)).get(path)
    if not isinstance(cell, dict) or cell.get("state") != "stated" or not cell.get("quote"):
        return None
    return cell


def report_answer(path: str, cell: dict) -> tuple[str, Citation]:
    stored = cell_from_dict(cell) if cell.get("citation") else None
    quote = cell["quote"]
    label = _path_label(path)
    number = cell.get("number")
    if number is not None:
        prose = f"The {label} is {format_number(float(number))} ({quote})."
    else:
        prose = f"The {label} is {quote}."
    if stored is not None and stored.citation is not None:
        return prose, stored.citation
    return prose, Citation(source_id="", title="", quote=quote)


def known_context(
    *,
    document_id: str,
    document_name: str,
    report: dict,
    others: list[dict],
    shelf: list[dict],
) -> dict:
    fields = report.get("fields") or {}
    isin = _quote(fields.get("isin"))
    if not isin:
        found = isins_in(document_name)
        isin = found[0] if found else ""
    return {
        "document_id": document_id,
        "document_name": document_name,
        "isin": isin,
        "product_name": _quote(fields.get("product_name")),
        "others": others,
        "shelf": shelf,
    }


def out_of_context(question: str, known: dict) -> bool:
    folded = question.casefold()
    this_isin = (known.get("isin") or "").upper()
    named = isins_in(question)
    if any(isin != this_isin for isin in named):
        return True
    for other in known.get("others") or []:
        if _mentions(folded, other.get("id")) or _mentions(folded, other.get("name")):
            return True
        if _mentions(folded, _stem(other.get("name"))):
            return True
        if _mentions(folded, other.get("product_name")):
            return True
    this_names = {
        (known.get("document_id") or "").casefold(),
        (known.get("document_name") or "").casefold(),
        _stem(known.get("document_name")).casefold(),
        (known.get("product_name") or "").casefold(),
    }
    for fund in known.get("shelf") or []:
        product = fund.get("product") or ""
        isin = (fund.get("isin") or "").upper()
        if isin and isin == this_isin:
            continue
        if product and product.casefold() not in this_names and _mentions(folded, product):
            return True
    return False


def _nested_path(folded: str) -> str | None:
    year = next((value for value, phrases in _YEARS if any(phrase in folded for phrase in phrases)), None)
    if year is None:
        return None
    for leaf, phrases in _HORIZON_LEAVES:
        if any(phrase in folded for phrase in phrases):
            return f"performance_scenarios.{year}.{leaf}"
    scenario = next((value for value, phrases in _SCENARIOS if any(phrase in folded for phrase in phrases)), None)
    if scenario is None:
        return None
    leaf = next((value for value, phrases in _LEAVES if any(phrase in folded for phrase in phrases)), None)
    if leaf is None:
        return None
    return f"performance_scenarios.{year}.{scenario}.{leaf}"


def _path_label(path: str) -> str:
    if path in _LABEL:
        return _LABEL[path]
    parts = path.split(".")
    if len(parts) == 3:
        year, leaf = parts[1], parts[2]
        horizon = "1 year" if year == "1" else f"{year} years"
        return f"{horizon} {leaf.replace('_', ' ')}"
    if len(parts) == 4:
        year, scenario, leaf = parts[1], parts[2], parts[3]
        horizon = "1 year" if year == "1" else f"{year} years"
        return f"{horizon} {scenario} {leaf.replace('_', ' ')}"
    return path.replace("_", " ")


def _quote(cell) -> str:
    if isinstance(cell, dict) and cell.get("state") == "stated":
        return cell.get("quote") or ""
    return ""


def _stem(name: str | None) -> str:
    if not name:
        return ""
    return name[:-4] if name.casefold().endswith(".pdf") else name


def _mentions(folded: str, value: str | None) -> bool:
    if not value:
        return False
    needle = value.casefold().strip()
    return len(needle) >= 4 and needle in folded
