from fin_docs_rag.adapters.search import _index, _query_filter, search_document
from fin_docs_rag.domain.models import Chunk
from fin_docs_rag.domain.scope import document_scope, owned_and_public_scope, owned_scope, shelf_scope


def test_source_title_is_searchable_and_content_stays_the_citation_text():
    fields = {field.name: field for field in _index("chunks").fields}
    assert fields["source_title"].searchable is True
    assert fields["source_title"].analyzer_name == "fi.microsoft"
    assert fields["content"].searchable is True
    assert fields["content"].analyzer_name == "fi.microsoft"
    assert fields["owner_id"].filterable is True
    assert _index("chunks").semantic_search is None


def test_shelf_filter_excludes_a_user_and_a_scoped_filter_names_the_caller():
    shelf = _query_filter(None, None, shelf_scope())
    assert shelf == "(owner_id eq 'public' or owner_id eq null)"
    assert _query_filter(None, None, None) == shelf
    assert "user-b" not in _query_filter(None, None, owned_scope("user-a"))
    document = _query_filter(None, None, document_scope("user-a", "a-1"))
    assert document == "owner_id eq 'user-a' and doc_id eq 'a-1'"
    mixed = _query_filter(None, None, owned_and_public_scope("user-a"))
    assert mixed == "(owner_id eq 'user-a' or owner_id eq 'public' or owner_id eq null)"


def test_search_document_key_is_the_document_id_and_the_chunk_index():
    chunk = Chunk(id="doc-a:costs:1:0", doc_id="doc-a", section="costs", page=1, window=0, text="fee")
    body = search_document(chunk, [0.1], "Title", ["FI0008804729"], "fi", 2, "user-a")
    assert body["chunk_key"] == "doc-a_2"
    assert body["id"] == "doc-a:costs:1:0"
    assert body["owner_id"] == "user-a"
