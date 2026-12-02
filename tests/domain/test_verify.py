from fin_docs_rag.domain.models import COLUMNS, Chunk
from fin_docs_rag.domain.verify import _cell, cells_from_claims, figures_in, quote_failure, quote_in_text

_CHUNK = Chunk(
    id="FI0008804729:costs:3:0",
    doc_id="FI0008804729",
    section="costs",
    page=3,
    window=0,
    text=(
        "Rahasto sijoittaa korkoihin. "
        "Hallinnolliset maksut ja muut hallinto- tai toimintakulut 0,30 %. "
        "määritetty 2. 5 vuotta."
    ),
    title="Kid",
)


def _claim(field: str, status: str, quote: str = "", number=None) -> dict:
    return {
        "field": field,
        "status": status,
        "chunk_id": _CHUNK.id,
        "quote": quote,
        "number": number,
    }


def _claims() -> list[dict]:
    return [
        _claim("product", "present", "Rahasto sijoittaa korkoihin."),
        _claim("sri", "present", "2", 2),
        _claim("holding_period", "present", "5 vuotta", 5),
        _claim("ongoing_charge", "present", "0,30 %", 0.3),
        _claim("entry_cost", "absent"),
        _claim("exit_cost", "present", "9,99 %", 9.99),
    ]


def test_quote_check_folds_case_and_whitespace_and_caps_length():
    assert quote_in_text("HALLINNOLLISET", "hallinnolliset maksut")
    assert quote_in_text("0,30\n%", "cost  0,30 % here")
    assert quote_in_text("a" * 400, "a" * 400)
    assert not quote_in_text("a" * 401, "a" * 401)
    assert not quote_in_text("missing", "hallinnolliset")


def test_quote_failure_names_the_check():
    chunks = {_CHUNK.id: _CHUNK}
    assert quote_failure("The cost is 0.30 percent.", [(_CHUNK.id, "0,30 %")], chunks) is None
    assert quote_failure("The cost is 0.30 percent.", [(_CHUNK.id, "a" * 401)], chunks) == "quote longer than 400"
    assert quote_failure("The cost is 9.99 percent.", [(_CHUNK.id, "9,99 %")], chunks) == "quote not in the chunk"
    assert quote_failure("The cost is 9.99 percent.", [(_CHUNK.id, "0,30 %")], chunks) == "figure not in the quote"


def test_one_row_has_each_cell_state():
    cells = cells_from_claims(_claims(), [_CHUNK])
    stated = cells["ongoing_charge"].to_dict()
    assert stated["state"] == "stated"
    assert stated["number"] == 0.3
    assert stated["quote"] == "0,30 %"
    assert stated["citation"]["quote"] == "0,30 %"
    assert stated["citation"]["source_id"] == "FI0008804729"
    assert "number" not in cells["product"].to_dict()
    assert cells["entry_cost"].to_dict() == {"state": "not_stated"}
    assert cells["exit_cost"].to_dict() == {"state": "not_extracted"}
    assert cells["sri"].to_dict()["number"] == 2
    assert set(cells) == set(COLUMNS)


def test_two_figures_or_a_mismatched_number_are_not_extracted():
    text = "0,30 % ja 0,9 prosenttia"
    chunk = Chunk("d:costs:1:0", "d", "costs", 1, 0, text, title="Kid")
    claims = _claims()
    claims[3] = {
        "field": "ongoing_charge",
        "status": "present",
        "chunk_id": chunk.id,
        "quote": text,
        "number": 0.3,
    }
    assert cells_from_claims(claims, [chunk])["ongoing_charge"].state == "not_extracted"
    claims[3]["quote"] = "0,30 %"
    chunk = Chunk("d:costs:1:0", "d", "costs", 1, 0, "0,30 %", title="Kid")
    claims[3]["chunk_id"] = chunk.id
    claims[3]["number"] = 1.2
    assert cells_from_claims(claims, [chunk])["ongoing_charge"].state == "not_extracted"


def test_a_grouped_figure_keeps_its_sign_and_a_thin_space():
    assert figures_in("9 620 EUR") == [9620]
    assert figures_in("9\u2009620") == [9620]
    assert figures_in("-3,76 %") == [-3.76]
    assert figures_in("\u20103,76 %") == [-3.76]


def test_a_null_number_on_a_two_figure_quote_is_stated_text():
    quote = "normaalisti 0 %, mutta 0,50 % jos sijoitusaika alle 180 päivää."
    chunk = Chunk("d:costs:1:0", "d", "costs", 1, 0, quote, title="Kid")
    absent = _cell(_claim("exit_cost", "present", quote, None) | {"chunk_id": chunk.id}, {chunk.id: chunk})
    assert absent.state == "stated"
    assert absent.number is None
    assert absent.quote == quote
    for number in (0, 0.5):
        picked = _cell(_claim("exit_cost", "present", quote, number) | {"chunk_id": chunk.id}, {chunk.id: chunk})
        assert picked.state == "not_extracted"


def test_a_hurdle_fee_and_the_wrong_cost_row_are_not_stored():
    text = (
        "Hallinnointipalkkio ja muut hallinto- tai toimintakulut 0,9 prosenttia "
        "Kaupankäyntikulut 0,1 prosenttia. "
        "Rahastolla on 15,0 prosenttia ja 3,5 prosentin palkkio."
    )
    chunk = Chunk("d:costs:1:0", "d", "costs", 1, 0, text, title="Kid")
    chunks = {chunk.id: chunk}
    fee = "15,0 prosenttia ja 3,5 prosentin"
    stated = _cell(_claim("performance_fee", "present", fee, None) | {"chunk_id": chunk.id}, chunks, strict_row=True)
    assert stated.state == "stated" and stated.number is None
    assert _cell(_claim("performance_fee", "present", fee, 15) | {"chunk_id": chunk.id}, chunks, strict_row=True).state == "not_extracted"
    ongoing = _cell(_claim("ongoing_charge", "present", "0,9 prosenttia", 0.9) | {"chunk_id": chunk.id}, chunks, strict_row=True)
    assert ongoing.state == "stated" and ongoing.number == 0.9
    wrong = _cell(_claim("ongoing_charge", "present", "0,1 prosenttia", 0.1) | {"chunk_id": chunk.id}, chunks, strict_row=True)
    assert wrong.state == "not_extracted"
    row = (
        "Hallinnolliset maksut ja muut hallinto- tai toimintakulut 0,30 % 30 EUR "
        "Liiketoimikulut 0,07 % 7 EUR"
    )
    cost = Chunk("d:costs:1:0", "d", "costs", 1, 0, row, title="Kid")
    traded = _cell(
        _claim("ongoing_charge", "present", "0,07 %", 0.07) | {"chunk_id": cost.id},
        {cost.id: cost},
        strict_row=True,
    )
    assert traded.state == "not_extracted"


def test_a_date_and_an_isin_do_not_become_numbers():
    text = "15.6.2026 FI0008804729"
    chunk = Chunk("d:product:1:0", "d", "product", 1, 0, text, title="Kid")
    chunks = {chunk.id: chunk}
    date = _cell(_claim("kid_date", "present", "15.6.2026", 15.6) | {"chunk_id": chunk.id}, chunks)
    assert date.state == "stated" and date.number is None and date.quote == "15.6.2026"
    isin = _cell(_claim("isin", "present", "FI0008804729", 8804729) | {"chunk_id": chunk.id}, chunks)
    assert isin.number is None and isin.quote == "FI0008804729"


def test_a_repeated_column_is_rejected():
    claims = _claims()
    claims.append(_claim("sri", "absent"))
    try:
        cells_from_claims(claims, [_CHUNK])
    except ValueError as error:
        assert "each column" in str(error)
    else:
        raise AssertionError("expected ValueError")
