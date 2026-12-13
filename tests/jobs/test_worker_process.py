from fin_docs_rag.ports import Delivery
from fin_docs_rag.worker import LockLost
from fin_docs_rag.worker_process import process_one


class OneMessage:
    def __init__(self) -> None:
        self.pending: Delivery | None = Delivery("job-1")
        self.renewed: list[str] = []
        self.completed: list[str] = []
        self.abandoned: list[str] = []

    def receive(self) -> Delivery | None:
        message, self.pending = self.pending, None
        return message

    def renew(self, job_id: str) -> None:
        self.renewed.append(job_id)

    def complete(self, job_id: str) -> None:
        self.completed.append(job_id)

    def abandon(self, job_id: str) -> None:
        self.abandoned.append(job_id)


def test_worker_process_calls_handle_once_for_one_message():
    source = OneMessage()
    seen: list[Delivery] = []
    process_one(source, seen.append)
    assert [item.job_id for item in seen] == ["job-1"]
    assert source.renewed == ["job-1"]
    assert source.completed == ["job-1"]
    assert source.abandoned == []


def test_a_lost_lock_abandons_the_message_and_does_not_complete_it():
    source = OneMessage()

    def handle(_message) -> None:
        raise LockLost()

    process_one(source, handle)
    assert source.abandoned == ["job-1"]
    assert source.completed == []
