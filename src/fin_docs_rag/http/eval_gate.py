from collections.abc import Callable

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from fin_docs_rag.domain.records import User, role_of
from fin_docs_rag.http.eval_view import job_detail, overview, run_view
from fin_docs_rag.http.sign_in import unauthorized
from fin_docs_rag.ports import DocumentStore, EvalLog, JobStore, UserStore


def register_eval(
    app: FastAPI,
    *,
    signed_in: Callable[[Request], User | None],
    documents: DocumentStore | None,
    jobs: JobStore | None,
    eval_log: EvalLog | None,
    users: UserStore | None,
) -> None:
    def _admin(request: Request):
        user = signed_in(request)
        if user is None:
            return unauthorized()
        if role_of(user.subject) != "admin":
            return JSONResponse(status_code=403, content={"error": "forbidden"})
        return None

    @app.get("/eval/overview")
    def eval_overview(request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        return overview(documents, jobs, eval_log, users)

    @app.get("/eval/jobs/{job_id}")
    def eval_job(job_id: str, request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        if jobs is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        job = jobs.get(job_id)
        if job is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return job_detail(job, documents, jobs, users)

    @app.get("/eval/runs/{run_id}")
    def eval_run(run_id: int, request: Request):
        refused = _admin(request)
        if refused is not None:
            return refused
        found = None if eval_log is None else eval_log.run(run_id)
        if found is None:
            return JSONResponse(status_code=404, content={"error": "not_found"})
        return run_view(found)
