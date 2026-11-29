from fin_docs_rag.adapters.search import _index


def test_source_title_is_searchable_and_content_stays_the_citation_text():
    fields = {field.name: field for field in _index("chunks").fields}
    assert fields["source_title"].searchable is True
    assert fields["source_title"].analyzer_name == "fi.microsoft"
    assert fields["content"].searchable is True
    assert fields["content"].analyzer_name == "fi.microsoft"
