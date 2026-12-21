"""Job diagnostics are optional and must never change processing decisions."""
import logging
from contextvars import ContextVar
from uuid import uuid4

from fin_docs_rag.domain.records import RoleCall
from fin_docs_rag.domain.models import REPORT_FIELDS
from fin_docs_rag.ports import DependencyFailure

log = logging.getLogger(__name__)
_observer = ContextVar("job_observer", default=None)


def model_failure(cause, attempt, retry):
    """Adapters report attempts before backoff. Only a worker has an observer."""
    history = _observer.get()
    if history is not None:
        history.cause = cause
        history.model_attempts = attempt
        history.event("model_failed", cause, model_attempt=attempt)
        if retry:
            history.event("model_retry", model_attempt=attempt + 1)


CAUSES = {
    "enqueue": "The queue did not accept the job.",
    "stale": "The job stopped updating for at least 15 minutes.",
    "dead_letter": "The queue moved the job to dead letters before completion.",
    "timeout": "The service request timed out.",
    "search": "The document search failed.",
    "empty_search": "Repeated searches returned no usable evidence.",
    "schema": "The model reply did not match the required format.",
    "rate_limit": "The model service rate limit was reached.",
    "http": "The model service returned an HTTP error.",
    "prompt": "The required prompt could not be loaded.",
    "unavailable": "A required service was unavailable.",
    "unexpected": "Processing stopped unexpectedly. Check the trace for details.",
    "validation": "The report did not pass validation.",
    "rejected": "The document failed a processing check.",
    "no_text": "The PDF has no readable text layer.",
    "lock": "The worker lost the queue lock.",
    "deleted": "The document was deleted or removed.",
}


# Only known validation messages can be copied to the append-only history.
_CHECKS = {
    "The model did not return a list of fields.",
    "The model sent a report field that is not in the report.",
    "The performance scenarios were not a list.",
    "A performance scenario was not a record.",
    "The model sent a scenario year that is not 1 or 5.",
    "A performance scenario is missing a required figure.",
    "The model did not return a list of sentences.",
    "Extraction stopped because the PDF produced no text.",
    "Intake stopped because the file is not a stored PDF.",
    *(f"The model left out {name}." for name in REPORT_FIELDS),
    *(f"The model sent the field {name} twice." for name in REPORT_FIELDS),
    *(f"The model sent the {year}-year scenario twice." for year in (1, 5)),
}


def check_message(message):
    return message if message in _CHECKS else ""


def record(store, job_id, now, stage, kind, cause="", *, execution="", **details):
    if not hasattr(store, "record_event"):
        return
    try:
        store.record_event(job_id, execution, now, stage, kind, cause, details)
    except Exception:
        log.warning("Could not save event for job %s", job_id)


def preserve_failure(store, job, stage):
    """Keep the saved reason before retry clears a pre-migration failure."""
    if not hasattr(store, "history"):
        return
    try:
        if any(row["kind"] == "failed" for row in store.history(job.id)):
            return
        cause = job.error_code if job.error_code in CAUSES else "unknown"
        if job.error_message == "The model reply did not match the required format, including after one retry.":
            cause = "schema"
        if job.error_message == "The job stopped updating.":
            cause = "stale"
        record(store, job.id, job.updated, stage, "failed", cause,
               check=check_message(job.error_message), legacy=True)
    except Exception:
        log.warning("Could not preserve failure for %s", job.id)


class History:
    def __init__(self, deps, job_id):
        self.deps = deps
        self.job_id = job_id
        self.execution = str(uuid4())
        self.pending = {}
        self.start("queued", 1)

    def start(self, stage, attempt):
        self.stage = stage
        self.attempt = attempt
        self.role = ""
        self.number = None
        self.cause = ""
        self.model_attempts = 0
        self.prompt = ""

    def event(self, kind, cause="", **details):
        if self.prompt and kind in {"model_failed", "model_retry", "failed"}:
            details["prompt"] = self.prompt
        record(self.deps.jobs, self.job_id, self.deps.clock(), self.stage, kind, cause,
               execution=self.execution, attempt=self.attempt, role=self.role,
               pass_number=self.number, **details)

    def flush(self):
        # A successful model response may be followed by a failed search,
        # validation or storage operation before the normal evidence write.
        for call in self.pending.values():
            self.save_call(call)
        self.pending.clear()

    def save_call(self, call):
        try:
            self.deps.jobs.save_role(self.job_id, call)
        except Exception:
            log.warning("Could not save diagnostic call for %s", self.job_id)

    def model(self, role, call, failed):
        if failed:
            if not self.model_attempts:
                self.event("model_failed", self.cause, model_attempt=1)
        else:
            self.event("model_ok", model_attempt=self.model_attempts + 1,
                       prompt=call.prompt_id if call else "")
            self.cause = ""
            self.model_attempts = 0
        if call or failed:
            inputs = call.input_tokens if call else 0
            outputs = call.output_tokens if call else 0
            row = RoleCall(
                role, call.prompt_id if call else self.prompt, inputs + outputs, (),
                "failed" if failed else "ok", call.latency_ms if call else 0,
                self.number, call.deployment if call else "", call.model_version if call else "",
                inputs, outputs,
            )
            if failed or self.stage == "index":
                self.save_call(row)
            else:
                self.pending[role] = row


class ObservedModel:
    """One instance per worker execution. Never use a previous request's usage."""
    def __init__(self, client, history):
        self.client = client
        self.history = history

    @property
    def last_call(self):
        return getattr(self.client, "last_call", None)

    def embed(self, text):
        return self._invoke("embed", self.client.embed, text)

    def complete(self, prompt_id, payload):
        role = {"grade_v2": "research", "analysis_v1": "analysis",
                "check_v1": "check", "report_v1": "report"}.get(prompt_id, "model")
        return self._invoke(role, self.client.complete, prompt_id, payload)

    def _invoke(self, role, fn, *args):
        h = self.history
        h.role = role
        h.prompt = "" if role == "embed" else args[0]
        h.cause = ""
        h.model_attempts = 0
        previous = self.last_call
        token = _observer.set(h)
        try:
            result = fn(*args)
        except Exception as error:
            if not h.cause or not h.model_attempts:
                h.cause = str(error) if isinstance(error, DependencyFailure) and str(error) in CAUSES else "unexpected"
            h.model(role, self.last_call if self.last_call is not previous else None, True)
            raise
        finally:
            _observer.reset(token)
        if self.last_call is not None:
            h.model(role, self.last_call, False)
        return result
