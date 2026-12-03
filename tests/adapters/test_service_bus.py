from fin_docs_rag.adapters.service_bus import _text


def test_queue_body_is_the_job_id():
    assert _text(b"job-1") == "job-1"
    assert _text([b"job-", b"1"]) == "job-1"
    assert _text("job-1") == "job-1"
