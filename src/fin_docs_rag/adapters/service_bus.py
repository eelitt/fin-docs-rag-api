from azure.servicebus import ServiceBusClient, ServiceBusMessage, ServiceBusSubQueue

from fin_docs_rag.ports import Delivery


class ServiceBusQueue:
    def __init__(self, namespace: str, queue: str, credential: object) -> None:
        self._namespace = namespace if "." in namespace else f"{namespace}.servicebus.windows.net"
        self._queue = queue
        self._credential = credential
        self._service = None
        self._receiver = None
        self._held: dict[str, object] = {}
        self._dead_receiver = None
        self._dead_held: dict[str, object] = {}

    def send(self, job_id: str) -> None:
        with self._bus().get_queue_sender(self._queue) as sender:
            sender.send_messages(ServiceBusMessage(job_id))

    def renew(self, job_id: str) -> None:
        message = self._held.get(job_id)
        if message is None or self._receiver is None:
            return
        self._receiver.renew_message_lock(message)

    def receive(self) -> Delivery | None:
        messages = self._open_receiver().receive_messages(max_message_count=1, max_wait_time=5)
        if not messages:
            return None
        message = messages[0]
        job_id = _text(message.body)
        self._held[job_id] = message
        raw = getattr(message, "delivery_count", None)
        count = 0 if raw is None else int(raw)
        return Delivery(job_id=job_id, delivery_count=count, dead=False)

    def complete(self, job_id: str) -> None:
        message = self._held.pop(job_id, None)
        if message is None or self._receiver is None:
            return
        self._receiver.complete_message(message)

    def dead_letters(self) -> list[str]:
        receiver = self._bus().get_queue_receiver(
            queue_name=self._queue,
            sub_queue=ServiceBusSubQueue.DEAD_LETTER,
            max_wait_time=1,
        )
        receiver.__enter__()
        self._dead_receiver = receiver
        try:
            messages = receiver.receive_messages(max_message_count=50, max_wait_time=1)
        except Exception:
            self._close_dead()
            raise
        found = []
        for message in messages:
            job_id = _text(message.body)
            self._dead_held[job_id] = message
            found.append(job_id)
        if not found:
            self._close_dead()
        return found

    def complete_dead(self, job_id: str) -> None:
        message = self._dead_held.pop(job_id, None)
        if message is not None and self._dead_receiver is not None:
            self._dead_receiver.complete_message(message)
        if not self._dead_held:
            self._close_dead()

    def _close_dead(self) -> None:
        receiver = self._dead_receiver
        self._dead_receiver = None
        if receiver is not None:
            receiver.__exit__(None, None, None)

    def abandon(self, job_id: str) -> None:
        message = self._held.pop(job_id, None)
        if message is None or self._receiver is None:
            return
        self._receiver.abandon_message(message)

    def _bus(self):
        if self._service is None:
            self._service = ServiceBusClient(self._namespace, self._credential)
        return self._service

    def _open_receiver(self):
        if self._receiver is None:
            self._receiver = self._bus().get_queue_receiver(queue_name=self._queue, max_wait_time=5)
            self._receiver.__enter__()
        return self._receiver


def _text(body) -> str:
    if isinstance(body, str):
        return body
    if isinstance(body, (bytes, bytearray)):
        return bytes(body).decode("utf-8")
    return b"".join(bytes(part) for part in body).decode("utf-8")
