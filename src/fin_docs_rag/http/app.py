import json
import logging
import time
from collections.abc import Callable, Mapping
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.calculate import ongoing_comparison
from fin_docs_rag.domain.isin import is_isin
from fin_docs_rag.domain.models import Answer, RequestEnvelope
from fin_docs_rag.domain.records import User, role_of
from fin_docs_rag.http.ask import record_failure, register_ask
from fin_docs_rag.http.board import register_board
from fin_docs_rag.http.chat import register_chat
from fin_docs_rag.report_chat import ChatAsk, ChatResult
from fin_docs_rag.http.eval_gate import register_eval
from fin_docs_rag.http.page import built_page, register_page
from fin_docs_rag.http.sign_in import signed_in_user, unauthorized
from fin_docs_rag.http.upload import register_upload
from fin_docs_rag.ports import (
    BlobStore,
    DependencyFailure,
    DocumentStore,
    EvalLog,
    JobQueue,
    JobStore,
    UserStore,
)

logger = logging.getLogger(__name__)
_AUTO = object()


def create_app(
    *,
    read_sheet: Callable[[], dict],
    ping: Callable[[], None],
    ask: Callable[[RequestEnvelope], Answer],
    chat_document: Callable[[ChatAsk], ChatResult] | None = None,
    now: Callable[[], float] = time.monotonic,
    write_trace: Callable[[dict], None] | None = None,
    static_dir: Path | None | object = _AUTO,
    sign_in: Callable[[Mapping[str, str]], tuple[str, str] | None] | None = None,
    users: UserStore | None = None,
    documents: DocumentStore | None = None,
    clock: Callable[[], datetime] | None = None,
    uploads: BlobStore | None = None,
    check_pdf: Callable[[bytes], str | None] | None = None,
    remove_chunks: Callable[[str], None] | None = None,
    remove_report: Callable[[str], None] | None = None,
    jobs: JobStore | None = None,
    queue: JobQueue | None = None,
    eval_log: EvalLog | None = None,
    entra_client_id: str = "",
    entra_authority: str = "",
    ping_db: Callable[[], None] | None = None,
) -> FastAPI:
    record = write_trace or _log_trace
    app = FastAPI()
    tick = clock or _clock
    page = built_page() if static_dir is _AUTO else static_dir
    register_page(app, page if isinstance(page, Path) else None)

    def signed_in(request: Request) -> User | None:
        return signed_in_user(request, sign_in, users, tick)

    @app.get("/sign-in/config")
    def sign_in_config():
        if not entra_client_id or not entra_authority:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return {"client_id": entra_client_id, "authority": entra_authority}

    @app.get("/me")
    def me(request: Request):
        user = signed_in(request)
        if user is None:
            return unauthorized()
        return {"email": user.email, "role": role_of(user.subject)}

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        try:
            read_sheet()
            ping()
            if ping_db is not None:
                ping_db()
        except DependencyFailure:
            return JSONResponse(status_code=503, content={"error": "unavailable"})
        return {"status": "ok"}

    @app.get("/sheet")
    def sheet():
        try:
            return read_sheet()
        except DependencyFailure as error:
            record_failure(record, error)
            return JSONResponse(status_code=503, content={"error": "unavailable"})

    @app.get("/compare")
    def compare(isin_a: str | None = None, isin_b: str | None = None):
        if not isin_a or not isin_b or isin_a == isin_b or not is_isin(isin_a) or not is_isin(isin_b):
            return JSONResponse(status_code=400, content={"error": "invalid_instrument_id"})
        try:
            document = read_sheet()
            return ongoing_comparison(document, isin_a, isin_b)
        except DependencyFailure as error:
            record_failure(record, error)
            return JSONResponse(status_code=503, content={"error": "unavailable"})

    register_ask(
        app,
        ask=ask,
        now=now,
        signed_in=signed_in,
        documents=documents,
        clock=tick,
        record=record,
        eval_log=eval_log,
    )
    register_upload(
        app,
        signed_in=signed_in,
        documents=documents,
        uploads=uploads,
        check_pdf=check_pdf,
        jobs=jobs,
        queue=queue,
        clock=tick,
        record=record,
    )
    register_board(
        app,
        signed_in=signed_in,
        documents=documents,
        jobs=jobs,
        uploads=uploads,
        queue=queue,
        clock=tick,
        record=record,
        remove_chunks=remove_chunks,
        remove_report=remove_report,
    )
    register_chat(
        app,
        chat_document=chat_document,
        now=now,
        signed_in=signed_in,
        documents=documents,
        jobs=jobs,
        uploads=uploads,
        read_sheet=read_sheet,
        record=record,
        eval_log=eval_log,
        clock=tick,
    )
    register_eval(
        app,
        signed_in=signed_in,
        documents=documents,
        jobs=jobs,
        eval_log=eval_log,
        users=users,
    )
    return app


def _log_trace(trace: dict) -> None:
    logger.info("%s", json.dumps(trace, ensure_ascii=False))


def _clock() -> datetime:
    return datetime.now(timezone.utc)
