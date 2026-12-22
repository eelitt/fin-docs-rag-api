import re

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
        "ongoing charge",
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
_HORIZON = re.compile(r"([15])(?:[ -]years?| (?:vuosi|vuotta|vuoden)) (.+)")
_LOOKUP_PREFIX = re.compile(r"^(?:(?:what (?:is|are|about)|is there an?|and|mikä on|mitkä ovat|entä) )?(?:the )?")
_SUBJECT = re.compile(r" (?:of|for|in) (.+)$")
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
    "should i sell",
    "pitäisikö minun myydä",
    "pitäisikö minun ostaa",
    "split my savings",
    "good investment",
)


def sure_advice(question: str) -> bool:
    folded = question.casefold()
    return any(phrase in folded for phrase in _SURE_ADVICE)


def map_report_field(question: str, known: dict | None = None) -> str | None:
    lookup = _LOOKUP_PREFIX.sub("", _question_text(question), count=1)
    if subject := _SUBJECT.search(lookup):
        names = _current_names(known or {}) | {"this fund", "this report", "this document"}
        if subject[1].removeprefix("isin ") not in names:
            return None
        lookup = lookup[:subject.start()]
    lookup = lookup.removesuffix(" tässä rahastossa").removesuffix(" tässä raportissa")
    return _alias(lookup, _PHRASES.items()) or _nested_path(lookup)


def contextual_lookup(question: str) -> bool:
    return _question_text(question) in {
        "and that",
        "and that one",
        "and how long",
        "and how much",
        "how much is that",
        "what about that",
        "what about it",
        "entä se",
    }


def _question_text(question: str) -> str:
    return " ".join(question.casefold().split()).rstrip("?").rstrip()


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
    isins = isins_in(_quote(fields.get("isin"))) or isins_in(document_name)
    return {
        "document_id": document_id,
        "document_name": document_name,
        "isin": isins[0] if isins else "",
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
    this_names = _current_names(known)
    for other in known.get("others") or []:
        if _mentions(folded, other.get("id")) or _mentions(folded, other.get("name")):
            return True
        if _mentions(folded, _stem(other.get("name"))):
            return True
        product = other.get("product_name") or ""
        if product.casefold() not in this_names and _mentions(folded, product):
            return True
    for fund in known.get("shelf") or []:
        product = fund.get("product") or ""
        isin = (fund.get("isin") or "").upper()
        if isin and isin == this_isin:
            continue
        if product and product.casefold() not in this_names and _mentions(folded, product):
            return True
    return False


def _current_names(known: dict) -> set[str]:
    return {
        (known.get("document_id") or "").casefold(),
        (known.get("document_name") or "").casefold(),
        _stem(known.get("document_name")).casefold(),
        (known.get("product_name") or "").casefold(),
        (known.get("isin") or "").casefold(),
    } - {""}


def _alias(text, aliases) -> str | None:
    return next((value for value, phrases in aliases if text in phrases), None)


def _nested_path(lookup: str) -> str | None:
    match = _HORIZON.fullmatch(lookup)
    if match is None:
        return None
    year, field = match.groups()
    if leaf := _alias(field, _HORIZON_LEAVES):
        return f"performance_scenarios.{year}.{leaf}"
    scenario_phrase, _, metric = field.partition(" ")
    scenario = _alias(scenario_phrase, _SCENARIOS)
    leaf = _alias(metric, _LEAVES)
    if scenario and leaf:
        return f"performance_scenarios.{year}.{scenario}.{leaf}"
    return None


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
