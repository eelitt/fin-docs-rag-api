import os
import uuid
from datetime import datetime, timezone

import pytest

from fin_docs_rag.adapters.postgres import connect_stores
from fin_docs_rag.domain.records import Job


WHEN = datetime(2026, 12, 3, 9, 0, tzinfo=timezone.utc)
LATER = datetime(2026, 12, 3, 9, 5, tzinfo=timezone.utc)


@pytest.mark.skipif(not os.environ.get("POSTGRES_HOST"), reason="Postgres is not in the environment")
def test_second_claim_changes_no_row():
    stores = connect_stores(
        os.environ["POSTGRES_HOST"],
        os.environ["POSTGRES_DATABASE"],
        os.environ["POSTGRES_USER"],
        os.environ["POSTGRES_PASSWORD"],
    )
    job_id = f"claim-{uuid.uuid4()}"
    job = Job(
        id=job_id,
        document_id="doc-1",
        type="index",
        status="queued",
        retry_count=0,
        created=WHEN,
        updated=WHEN,
        error_code="",
        error_message="",
        owner="",
        trace_id="trace-1",
    )
    try:
        stores.jobs.add(job)
        first = stores.jobs.claim(job_id, "worker-a", WHEN)
        before = stores.jobs.get(job_id)
        second = stores.jobs.claim(job_id, "worker-b", LATER)
        after = stores.jobs.get(job_id)
        third = stores.jobs.claim(job_id, "worker-c", LATER, True)
        reclaimed = stores.jobs.get(job_id)
    finally:
        stores.db.run("DELETE FROM jobs WHERE id = %s", (job_id,))
    assert first is not None and first.owner == "worker-a" and first.status == "running"
    assert second is None
    assert after == before
    assert third is not None and third.owner == "worker-c" and third.status == "running"
    assert third.retry_count == before.retry_count + 1
    assert reclaimed == third


@pytest.mark.skipif(not os.environ.get("POSTGRES_HOST"), reason="Postgres is not in the environment")
def test_queue_if_unclaimed_leaves_a_running_job():
    stores = connect_stores(
        os.environ["POSTGRES_HOST"],
        os.environ["POSTGRES_DATABASE"],
        os.environ["POSTGRES_USER"],
        os.environ["POSTGRES_PASSWORD"],
    )
    job_id = f"queue-{uuid.uuid4()}"
    job = Job(
        id=job_id,
        document_id="doc-1",
        type="index",
        status="failed",
        retry_count=0,
        created=WHEN,
        updated=WHEN,
        error_code="unavailable",
        error_message="unavailable",
        owner="",
        trace_id="trace-1",
    )
    try:
        stores.jobs.add(job)
        queued = stores.jobs.queue_if_unclaimed(job_id, LATER)
        claimed = stores.jobs.claim(job_id, "worker-a", LATER)
        missed = stores.jobs.queue_if_unclaimed(job_id, LATER)
        kept = stores.jobs.get(job_id)
    finally:
        stores.db.run("DELETE FROM jobs WHERE id = %s", (job_id,))
    assert queued is not None and queued.status == "queued" and queued.error_code == ""
    assert claimed is not None and claimed.status == "running"
    assert missed is None
    assert kept is not None and kept.status == "running" and kept.owner == "worker-a"
