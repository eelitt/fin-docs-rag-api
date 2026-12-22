import json
from collections import Counter, deque
from ipaddress import ip_address

from fastapi import Request
from starlette.formparsers import MultiPartException
from starlette.requests import ClientDisconnect


class BodyTooLarge(MultiPartException):
    pass


async def limited_stream(request: Request, limit: int):
    received = 0
    async for chunk in request.stream():
        received += len(chunk)
        if received > limit:
            raise BodyTooLarge("too_large")
        yield chunk


async def limited_json(request: Request, limit: int):
    data = bytearray()
    try:
        async for chunk in limited_stream(request, limit):
            data.extend(chunk)
        return json.loads(data)
    except (ValueError, ClientDisconnect):
        return None


def client_address(request: Request) -> str:
    if request.app.state.azure_ingress:
        forwarded = request.headers.getlist("x-forwarded-for")
        if forwarded:
            try:
                address = ip_address(forwarded[-1].rsplit(",", 1)[-1].strip())
                return str(getattr(address, "ipv4_mapped", None) or address)
            except ValueError:
                pass
    return request.client.host if request.client else ""


class RequestBudget:
    def __init__(self, now, per_client: int, total: int) -> None:
        self._now = now
        self._per_client = per_client
        self._total = total
        self._accepted = deque()
        self._counts = Counter()

    def allow(self, client: str, *, consume: bool = True) -> bool:
        current = self._now()
        while self._accepted and current - self._accepted[0][0] >= 600:
            _, expired = self._accepted.popleft()
            self._counts[expired] -= 1
            if self._counts[expired] == 0:
                del self._counts[expired]
        if len(self._accepted) >= self._total or self._counts[client] >= self._per_client:
            return False
        if consume:
            self._accepted.append((current, client))
            self._counts[client] += 1
        return True
