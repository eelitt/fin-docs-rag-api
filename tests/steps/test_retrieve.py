from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.ports import ModelCall
from fin_docs_rag.steps.retrieve import retrieve

_FEE = "Hallinnolliset maksut ja muut hallinto- tai toimintakulut 0,53 % vuodessa."


class OneEmbedder:
    def __init__(self) -> None:
        self.calls = 0
        self.last_call = None

    def embed(self, text: str) -> list[float]:
        self.calls += 1
        self.last_call = ModelCall("", "fake", "fake", 1, 8, 0)
        return [0.2]


class SplitSearch:
    def __init__(self, first: list[Chunk], second: list[Chunk]) -> None:
        self.first = first
        self.second = second
        self.calls: list[dict] = []

    def hybrid(self, query, vector, isin_filter, doc_ids=None, scope=None):
        self.calls.append({"query": query, "doc_ids": None if doc_ids is None else list(doc_ids)})
        if doc_ids:
            return list(self.second)
        return list(self.first)


def _chunk(number: int, text: str, doc: str = "FI0008801907", title: str = "Pharos") -> Chunk:
    return Chunk(f"{doc}:section:{number}:0", doc, "section", number, 0, text, title)


def test_a_title_tie_swaps_in_the_fee_sentence_with_one_embedding():
    early = [_chunk(index, "Earlier section.") for index in range(8)]
    fee = _chunk(9, _FEE)
    search = SplitSearch(early, [fee])
    embedder = OneEmbedder()
    chunks, _call = retrieve(
        "Pharos",
        None,
        embedder,
        search,
        "What is the ongoing cost of Pharos, not Phoebus?",
    )
    assert embedder.calls == 1
    assert [chunk.id for chunk in chunks][-1] == fee.id
    assert search.calls[1]["doc_ids"] == ["FI0008801907"]
    assert "Hallinnolliset maksut" in search.calls[1]["query"]
    assert "Hallinnointipalkkio" in search.calls[1]["query"]
    assert "Pharos" not in search.calls[1]["query"]


def test_a_named_fund_is_searched_again_when_another_document_has_the_fee_label():
    title = "Sijoitusrahasto Eurooppa Indeksirahasto (A)"
    kid = _chunk(1, "What this product is.", "FI0008801774", title)
    report = Chunk(
        "report-2026-q3:rahaston-avaintiedot:20:0",
        "report-2026-q3",
        "rahaston-avaintiedot",
        20,
        0,
        _FEE,
        "Neljännesvuosikatsaus 3/2026",
    )
    fee = Chunk("FI0008801774:costs:3:0", "FI0008801774", "costs", 3, 0, _FEE, title)
    search = SplitSearch([kid, report], [fee])
    chunks, _call = retrieve(
        "ongoing cost Eurooppa Indeksirahasto",
        None,
        OneEmbedder(),
        search,
        "What is the ongoing cost of Eurooppa Indeksirahasto, not Eurooppa Keskisuuret?",
    )
    assert [chunk.id for chunk in chunks] == [fee.id, report.id]
    assert search.calls[1]["doc_ids"] == ["FI0008801774"]


def test_a_report_chunk_already_in_the_eight_stays():
    report = Chunk(
        "report-2026-q3:pharos:10:2",
        "report-2026-q3",
        "pharos",
        10,
        2,
        "tuotti neljänneksen aikana +0,5 %",
        "Neljännesvuosikatsaus 3/2026",
    )
    others = [_chunk(index, "Earlier section.", "report-2026-q3", report.title) for index in range(7)]
    search = SplitSearch([report, *others], [_chunk(9, _FEE, "report-2026-q3", report.title)])
    chunks, _call = retrieve(
        "Pharos quarter",
        None,
        OneEmbedder(),
        search,
        "What quarterly change for Pharos does the review print as percent?",
    )
    assert chunks[0].id == report.id
    assert len(search.calls) == 1
