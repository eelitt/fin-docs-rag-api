from fin_docs_rag.domain.scope import (
    chunk_index_key,
    document_scope,
    owned_and_public_scope,
    owned_scope,
    reindex_keys,
    scope_allows,
    shelf_scope,
)

CHUNKS = (
    ("public", "shelf-1"),
    (None, "shelf-old"),
    ("user-a", "a-1"),
    ("user-a", "a-2"),
    ("user-b", "b-1"),
)


def _visible(scope):
    return [item for item in CHUNKS if scope_allows(item[0], item[1], scope)]


def test_each_scope():
    assert _visible(shelf_scope()) == [("public", "shelf-1"), (None, "shelf-old")]
    assert _visible(document_scope("user-a", "a-1")) == [("user-a", "a-1")]
    assert _visible(owned_scope("user-a")) == [("user-a", "a-1"), ("user-a", "a-2")]
    assert _visible(owned_and_public_scope("user-a")) == [
        ("public", "shelf-1"),
        (None, "shelf-old"),
        ("user-a", "a-1"),
        ("user-a", "a-2"),
    ]


def test_caller_a_sees_no_chunk_of_caller_b():
    scopes = (
        shelf_scope(),
        document_scope("user-a", "a-1"),
        document_scope("user-a", "b-1"),
        owned_scope("user-a"),
        owned_and_public_scope("user-a"),
    )
    for scope in scopes:
        assert all(owner != "user-b" for owner, _doc in _visible(scope))
    assert _visible(document_scope("user-a", "b-1")) == []


def test_second_index_pass_leaves_one_set_of_keys():
    first = reindex_keys({}, "doc-a", 3)
    assert set(first) == {
        chunk_index_key("doc-a", 0),
        chunk_index_key("doc-a", 1),
        chunk_index_key("doc-a", 2),
    }
    second = reindex_keys(first, "doc-a", 2)
    assert set(second) == {chunk_index_key("doc-a", 0), chunk_index_key("doc-a", 1)}
    assert chunk_index_key("doc-a", 1) == "doc-a_1"


def test_second_upload_of_the_same_bytes_is_a_new_document_id():
    first = reindex_keys({}, "doc-a", 2)
    both = reindex_keys(first, "doc-b", 2)
    assert set(both) == {
        chunk_index_key("doc-a", 0),
        chunk_index_key("doc-a", 1),
        chunk_index_key("doc-b", 0),
        chunk_index_key("doc-b", 1),
    }
