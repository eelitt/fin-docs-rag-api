import pytest
from azure.core.exceptions import ServiceResponseError

from fin_docs_rag.adapters.search import AzureSearch, _index, _query_filter, search_document
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.scope import document_scope, owned_and_public_scope, owned_scope, shelf_scope
from fin_docs_rag.ports import DependencyFailure


class _ReadError:
    def __init__(self, error: Exception) -> None:
        self._error = error

    def search(self, **_kwargs):
        raise self._error
        yield


def test_source_title_is_searchable_and_content_stays_the_citation_text():
    fields = {field.name: field for field in _index("chunks").fields}
    assert fields["source_title"].searchable is True
    assert fields["source_title"].analyzer_name == "fi.microsoft"
    assert fields["content"].searchable is True
    assert fields["content"].analyzer_name == "fi.microsoft"
    assert fields["owner_id"].filterable is True
    assert _index("chunks").semantic_search is None


def test_document_chunks_checks_the_document_and_owner_and_limits_the_read():
    class Docs:
        def search(self, **kwargs):
            assert kwargs["filter"] == "owner_id eq 'user-a' and doc_id eq 'doc-a'"
            assert kwargs["search_text"] == "*"
            assert kwargs["top"] == 17
            hit = {"id": "doc-a:product:1:0", "doc_id": "doc-a", "owner_id": "user-a", "section": "product",
                   "page": 1, "content": "product", "chunk_key": "doc-a_2"}
            later = {**hit, "id": "doc-a:costs:2:0", "content": "costs", "chunk_key": "doc-a_10"}
            return [later, hit, {**hit, "owner_id": "user-b"}, {**hit, "doc_id": "doc-b"}]

    search = AzureSearch.__new__(AzureSearch)
    search._docs = Docs()
    with pytest.raises(ValueError, match="document scope"):
        search.document_chunks(owned_scope("user-a"), 17)
    assert [chunk.text for chunk in search.document_chunks(document_scope("user-a", "doc-a"), 17)] == ["product", "costs"]


def test_shelf_filter_excludes_a_user_and_a_scoped_filter_names_the_caller():
    shelf = _query_filter(None, None, shelf_scope())
    assert shelf == "owner_id eq 'public'"
    assert _query_filter(None, None, None) == shelf
    assert "user-b" not in _query_filter(None, None, owned_scope("user-a"))
    document = _query_filter(None, None, document_scope("user-a", "a-1"))
    assert document == "owner_id eq 'user-a' and doc_id eq 'a-1'"
    mixed = _query_filter(None, None, owned_and_public_scope("user-a"))
    assert mixed == "(owner_id eq 'user-a' or owner_id eq 'public')"


def test_search_document_key_is_the_document_id_and_the_chunk_index():
    chunk = Chunk(id="doc-a:costs:1:0", doc_id="doc-a", section="costs", page=1, window=0, text="fee")
    body = search_document(chunk, [0.1], "Title", ["FI0008804729"], "fi", 2, "user-a")
    assert body["chunk_key"] == "doc-a_2"
    assert body["id"] == "doc-a:costs:1:0"
    assert body["owner_id"] == "user-a"


def test_a_shelf_id_is_quoted_and_a_comma_or_an_apostrophe_is_rejected():
    quoted = _query_filter(None, ["report-2026-q3", "FI0008804729"], shelf_scope())
    assert quoted == "search.in(doc_id, 'report-2026-q3,FI0008804729', ',') and owner_id eq 'public'"
    with pytest.raises(ValueError):
        _query_filter(["NOPE"], None, None)
    for bad in ("", "o'brien", "a,b"):
        with pytest.raises(ValueError):
            _query_filter(None, [bad], None)
    for bad in ("o'brien", "a,b"):
        with pytest.raises(ValueError):
            _query_filter(None, None, owned_scope(bad))
        with pytest.raises(ValueError):
            _query_filter(None, None, document_scope("user-a", bad))


def test_a_search_blip_while_reading_is_a_dependency_failure():
    def hybrid(search):
        search.hybrid("costs", [0.1], None)

    def delete(search):
        search._delete_document("doc-1")

    def ping(search):
        search.ping()

    for read in (hybrid, delete, ping):
        search = AzureSearch.__new__(AzureSearch)
        search._docs = _ReadError(ServiceResponseError("down"))
        with pytest.raises(DependencyFailure) as raised:
            read(search)
        assert str(raised.value) == "search"


def test_a_search_read_that_is_not_transient_propagates():
    search = AzureSearch.__new__(AzureSearch)
    search._docs = _ReadError(ValueError("bad"))
    with pytest.raises(ValueError):
        search.hybrid("costs", [0.1], None)
