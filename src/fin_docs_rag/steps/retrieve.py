from collections.abc import Sequence

from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.scope import SearchScope
from fin_docs_rag.ports import DependencyFailure, Embedder, ModelCall, Searcher

_FEE_QUESTION = ("ongoing cost", "ongoing charge", "hallinnolliset maksut", "hallinnointipalkkio")
_FEE_SENTENCE = ("hallinnolliset maksut", "hallinnointipalkkio")
_FEE_LABELS = "Hallinnolliset maksut Hallinnointipalkkio"
_SKIP = {"ongoing", "cost", "charge", "what", "is", "the", "of", "not", "and"}


def retrieve(
    query: str,
    isin_filter: Sequence[str] | None,
    embedder: Embedder,
    search: Searcher,
    question: str = "",
    scope: SearchScope | None = None,
) -> tuple[list[Chunk], ModelCall]:
    try:
        vector = embedder.embed(query)
    except DependencyFailure:
        raise
    except Exception as error:
        raise DependencyFailure("embed") from error
    call = embedder.last_call
    if call is None:
        raise DependencyFailure("embed")
    isins = None if not isin_filter else list(isin_filter)
    try:
        chunks = search.hybrid(query, vector, isins, scope=scope)
        chunks = _break_fee_tie(question or query, query, chunks, vector, isins, search, scope)
    except DependencyFailure:
        raise
    except Exception as error:
        raise DependencyFailure("search") from error
    return chunks, call


def _break_fee_tie(question, query, chunks, vector, isins, search: Searcher, scope: SearchScope | None) -> list[Chunk]:
    if not _is_fee_question(question):
        return chunks
    titles, doc_ids = _fee_docs(query, chunks)
    if not doc_ids:
        return chunks
    follow = search.hybrid(_fee_query(query, titles), vector, isins, doc_ids, scope)
    return _swap_fee(chunks, follow)


def _is_fee_question(text: str) -> bool:
    folded = text.casefold()
    return any(marker in folded for marker in _FEE_QUESTION)


def _has_fee_sentence(chunk: Chunk) -> bool:
    folded = " ".join(chunk.text.casefold().split())
    return any(marker in folded for marker in _FEE_SENTENCE)


def _fee_docs(query: str, chunks: list[Chunk]) -> tuple[list[str], list[str]]:
    tokens = [word.strip("?,.()") for word in query.casefold().split()]
    tokens = [word for word in tokens if word not in _SKIP and len(word) > 2]
    scores: dict[str, int] = {}
    for chunk in chunks:
        title = " ".join(chunk.title.casefold().split())
        score = sum(token in title for token in tokens)
        if score:
            scores[chunk.doc_id] = max(scores.get(chunk.doc_id, 0), score)
    fee_docs = {chunk.doc_id for chunk in chunks if _has_fee_sentence(chunk)}
    if scores:
        best = max(scores.values())
        doc_ids = [doc_id for doc_id, score in scores.items() if score == best and doc_id not in fee_docs]
        titles = _titles_for(chunks, doc_ids)
        if doc_ids:
            return titles, doc_ids
    titles, doc_ids = _tied_titles(chunks)
    doc_ids = [doc_id for doc_id in doc_ids if doc_id not in fee_docs]
    return titles, doc_ids


def _titles_for(chunks: list[Chunk], doc_ids: list[str]) -> list[str]:
    titles: list[str] = []
    for chunk in chunks:
        if chunk.doc_id in doc_ids and chunk.title and chunk.title not in titles:
            titles.append(chunk.title)
    return titles


def _tied_titles(chunks: list[Chunk]) -> tuple[list[str], list[str]]:
    grouped: dict[str, list[str]] = {}
    for chunk in chunks:
        if chunk.title:
            grouped.setdefault(chunk.title, []).append(chunk.doc_id)
    titles: list[str] = []
    doc_ids: list[str] = []
    for title, ids in grouped.items():
        if len(ids) < 2:
            continue
        titles.append(title)
        for doc_id in ids:
            if doc_id not in doc_ids:
                doc_ids.append(doc_id)
    return titles, doc_ids


def _fee_query(query: str, titles: list[str]) -> str:
    text = query
    for title in titles:
        text = _remove_phrase(text, title)
    text = " ".join(text.split())
    return f"{text} {_FEE_LABELS}".strip()


def _remove_phrase(text: str, phrase: str) -> str:
    start = text.casefold().find(phrase.casefold())
    if start < 0:
        return text
    return text[:start] + text[start + len(phrase) :]


def _swap_fee(chunks: list[Chunk], follow: list[Chunk]) -> list[Chunk]:
    result = list(chunks)
    present = {chunk.id for chunk in result}
    for fee in follow:
        if not _has_fee_sentence(fee) or fee.id in present:
            continue
        for index in range(len(result) - 1, -1, -1):
            slot = result[index]
            if slot.doc_id == fee.doc_id and slot.title == fee.title and not _has_fee_sentence(slot):
                result[index] = fee
                present.add(fee.id)
                break
    return result
