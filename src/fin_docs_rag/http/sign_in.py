from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import datetime

from fastapi import Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.records import User, resolve_user
from fin_docs_rag.ports import UserStore


def unauthorized() -> JSONResponse:
    return JSONResponse(status_code=401, content={"error": "unauthorized"})


def signed_in_user(
    request: Request,
    sign_in: Callable[[Mapping[str, str]], tuple[str, str] | None] | None,
    users: UserStore | None,
    clock: Callable[[], datetime],
) -> User | None:
    if sign_in is None or users is None:
        return None
    pair = sign_in(request.headers)
    if pair is None:
        return None
    subject, email = pair
    if subject is None or subject == "":
        return None
    existing = users.get(subject)
    user = resolve_user(existing, subject, email, clock())
    if user is None:
        return None
    if existing is None:
        users.add(user)
    elif existing.email.casefold() == "user.mail" and "@" in email:
        user = replace(existing, email=email)
        users.add(user)
    elif email and email.casefold() != user.email.casefold():
        user = replace(user, email=email)
    return user
