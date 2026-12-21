import json
import threading
import time
from collections.abc import Callable
from typing import Literal

from openai import APIConnectionError, APIStatusError, APITimeoutError, AzureOpenAI
from pydantic import BaseModel, ConfigDict, ValidationError

from fin_docs_rag.domain.models import REPORT_FIELDS
from fin_docs_rag.job_history import model_failure
from fin_docs_rag.ports import DependencyFailure, ModelCall, PromptSource

_RATE_STATUSES = frozenset({429, 503})
_RATE_TRIES = 8
_COLUMNS = (
    "product",
    "sri",
    "holding_period",
    "ongoing_charge",
    "entry_cost",
    "exit_cost",
)


class RouterOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["lookup", "compare", "advice"]
    advice_confidence: Literal["high", "low"]
    funds: list[str]
    comparison_field: Literal["ongoing_charge", "sri", "holding_period", "entry_cost", "exit_cost", ""]
    search_query: str


class GradeItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    relevant: bool


class GradeOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunks: list[GradeItem]


class AnswerCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunk_id: str
    quote: str


class AnswerOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    can_answer: bool
    answer: str
    citations: list[AnswerCitation]
    reason: Literal["", "not_in_corpus", "ungrounded", "advice_refused"]


class EvidenceCitation(AnswerCitation):
    field: str


class EvidenceOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    can_answer: bool
    citations: list[EvidenceCitation]
    reason: Literal["", "not_in_corpus", "ungrounded", "advice_refused"]


class ExtractItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: Literal["product", "sri", "holding_period", "ongoing_charge", "entry_cost", "exit_cost"]
    status: Literal["present", "absent"]
    chunk_id: str
    quote: str
    number: float | None


class ExtractOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    columns: list[ExtractItem]


class AnalysisItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    field: str
    status: Literal["present", "absent"]
    chunk_id: str
    quote: str
    number: float | None


class ScenarioLeaf(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["present", "absent"]
    chunk_id: str
    quote: str
    number: float | None


class ScenarioOutcome(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount: ScenarioLeaf
    annual_return: ScenarioLeaf


class ScenarioHorizon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    year: Literal["1", "5"]
    example_amount: ScenarioLeaf
    stress: ScenarioOutcome
    unfavourable: ScenarioOutcome
    moderate: ScenarioOutcome
    favourable: ScenarioOutcome
    total_cost: ScenarioLeaf
    cost_impact: ScenarioLeaf


class AnalysisOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    fields: list[AnalysisItem]
    performance_scenarios: list[ScenarioHorizon]


class CheckOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    search: bool


class ReportOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    sentences: list[str]


class RewriteOut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str


_MODELS = {
    "router_v1": RouterOut,
    "grade_v2": GradeOut,
    "answer_v2": AnswerOut,
    "answer_v3": EvidenceOut,
    "extract_v1": ExtractOut,
    "analysis_v1": AnalysisOut,
    "check_v1": CheckOut,
    "report_v1": ReportOut,
    "rewrite_v1": RewriteOut,
}

_OBJECT = "object"
_STRING = {"type": "string"}


def _schema(properties: dict, required: list[str]) -> dict:
    return {
        "type": _OBJECT,
        "additionalProperties": False,
        "properties": properties,
        "required": required,
    }


_LEAF = _schema(
    {
        "status": {"type": "string", "enum": ["present", "absent"]},
        "chunk_id": _STRING,
        "quote": _STRING,
        "number": {"anyOf": [{"type": "number"}, {"type": "null"}]},
    },
    ["status", "chunk_id", "quote", "number"],
)
_OUTCOME = _schema({"amount": _LEAF, "annual_return": _LEAF}, ["amount", "annual_return"])
_HORIZON_SCHEMA = _schema(
    {
        "year": {"type": "string", "enum": ["1", "5"]},
        "example_amount": _LEAF,
        "stress": _OUTCOME,
        "unfavourable": _OUTCOME,
        "moderate": _OUTCOME,
        "favourable": _OUTCOME,
        "total_cost": _LEAF,
        "cost_impact": _LEAF,
    },
    [
        "year",
        "example_amount",
        "stress",
        "unfavourable",
        "moderate",
        "favourable",
        "total_cost",
        "cost_impact",
    ],
)


_SCHEMAS = {
    "router_v1": _schema(
        {
            "intent": {"type": "string", "enum": ["lookup", "compare", "advice"]},
            "advice_confidence": {"type": "string", "enum": ["high", "low"]},
            "funds": {"type": "array", "items": _STRING},
            "comparison_field": {
                "type": "string",
                "enum": ["ongoing_charge", "sri", "holding_period", "entry_cost", "exit_cost", ""],
                "description": "A risk indicator sets comparison_field to sri.",
            },
            "search_query": _STRING,
        },
        ["intent", "advice_confidence", "funds", "comparison_field", "search_query"],
    ),
    "grade_v2": _schema(
        {
            "chunks": {
                "type": "array",
                "items": _schema({"id": _STRING, "relevant": {"type": "boolean"}}, ["id", "relevant"]),
            }
        },
        ["chunks"],
    ),
    "answer_v2": _schema(
        {
            "can_answer": {"type": "boolean"},
            "answer": _STRING,
            "citations": {
                "type": "array",
                "items": _schema({"chunk_id": _STRING, "quote": _STRING}, ["chunk_id", "quote"]),
            },
            "reason": {
                "type": "string",
                "enum": ["", "not_in_corpus", "ungrounded", "advice_refused"],
            },
        },
        ["can_answer", "answer", "citations", "reason"],
    ),
    "answer_v3": _schema(
        {
            "can_answer": {"type": "boolean"},
            "citations": {
                "type": "array",
                "items": _schema({"chunk_id": _STRING, "quote": _STRING, "field": _STRING},
                                 ["chunk_id", "quote", "field"]),
            },
            "reason": {"type": "string", "enum": ["", "not_in_corpus", "ungrounded", "advice_refused"]},
        },
        ["can_answer", "citations", "reason"],
    ),
    "extract_v1": _schema(
        {
            "columns": {
                "type": "array",
                "items": _schema(
                    {
                        "field": {"type": "string", "enum": list(_COLUMNS)},
                        "status": {"type": "string", "enum": ["present", "absent"]},
                        "chunk_id": _STRING,
                        "quote": _STRING,
                        "number": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    },
                    ["field", "status", "chunk_id", "quote", "number"],
                ),
            }
        },
        ["columns"],
    ),
    "analysis_v1": _schema(
        {
            "fields": {
                "type": "array",
                "items": _schema(
                    {
                        "field": {"type": "string", "enum": list(REPORT_FIELDS)},
                        "status": {"type": "string", "enum": ["present", "absent"]},
                        "chunk_id": _STRING,
                        "quote": _STRING,
                        "number": {"anyOf": [{"type": "number"}, {"type": "null"}]},
                    },
                    ["field", "status", "chunk_id", "quote", "number"],
                ),
            },
            "performance_scenarios": {"type": "array", "items": _HORIZON_SCHEMA},
        },
        ["fields", "performance_scenarios"],
    ),
    "check_v1": _schema({"search": {"type": "boolean"}}, ["search"]),
    "report_v1": _schema({"sentences": {"type": "array", "items": _STRING}}, ["sentences"]),
    "rewrite_v1": _schema({"question": _STRING}, ["question"]),
}


class OpenAIChat:
    def __init__(
        self,
        endpoint: str,
        api_key: str,
        deployment: str,
        prompts: PromptSource,
        token_provider: Callable[[], str] | None = None,
    ) -> None:
        self._deployment = deployment
        self._prompts = prompts
        self._local = threading.local()
        auth = {"api_key": api_key} if api_key else {"azure_ad_token_provider": token_provider}
        self._client = AzureOpenAI(
            azure_endpoint=endpoint,
            api_version="2024-10-21",
            timeout=60.0,
            **auth,
        )

    @property
    def last_call(self) -> ModelCall | None:
        return getattr(self._local, "call", None)

    @last_call.setter
    def last_call(self, value: ModelCall | None) -> None:
        self._local.call = value

    def complete(self, prompt_id: str, payload: dict) -> dict:
        model = _MODELS[prompt_id]
        prompt = self._prompts.load(prompt_id)
        started = time.perf_counter()
        self.last_call = None
        self._local.records = []
        response = None
        schema_attempts = 0
        rate_attempts = 0
        delay = 2.0
        while True:
            attempt = schema_attempts + rate_attempts + 1
            attempt_started = time.perf_counter()
            try:
                response = self._client.chat.completions.create(
                    model=self._deployment,
                    temperature=0,
                    messages=[
                        {"role": "system", "content": prompt},
                        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
                    ],
                    response_format={
                        "type": "json_schema",
                        "json_schema": {"name": prompt_id, "strict": True, "schema": _SCHEMAS[prompt_id]},
                    },
                )
                content = response.choices[0].message.content or ""
                parsed = model.model_validate(json.loads(content))
            except (APITimeoutError, APIConnectionError) as error:
                kind = "timeout" if isinstance(error, APITimeoutError) else "unavailable"
                self._save(prompt_id, started, attempt_started, attempt, None)
                model_failure(kind, attempt, False)
                raise DependencyFailure(kind) from error
            except APIStatusError as error:
                status = getattr(error, "status_code", None)
                cause = "rate_limit" if status == 429 else "unavailable" if status == 503 else "http"
                self._save(prompt_id, started, attempt_started, attempt, None)
                model_failure(cause, attempt, status in _RATE_STATUSES and rate_attempts + 1 < _RATE_TRIES)
                if status in _RATE_STATUSES and rate_attempts + 1 < _RATE_TRIES:
                    rate_attempts += 1
                    time.sleep(min(_retry_seconds(error, delay), 60))
                    delay = min(delay * 2, 60)
                    continue
                if status in _RATE_STATUSES:
                    raise DependencyFailure("unavailable") from error
                raise DependencyFailure("http") from error
            except (json.JSONDecodeError, ValidationError) as error:
                self._save(prompt_id, started, attempt_started, attempt, response)
                model_failure("schema", attempt, schema_attempts == 0)
                schema_attempts += 1
                if schema_attempts >= 2:
                    raise DependencyFailure("schema") from error
                continue
            self._save(prompt_id, started, attempt_started, attempt, response)
            return parsed.model_dump()

    def _save(self, prompt_id: str, started: float, attempt_started: float, attempts: int, response) -> None:
        usage = getattr(response, "usage", None) if response is not None else None
        records = list(getattr(self._local, "records", []))
        records.append(
            (
                int((time.perf_counter() - attempt_started) * 1000),
                getattr(usage, "prompt_tokens", 0) or 0,
                getattr(usage, "completion_tokens", 0) or 0,
            )
        )
        self._local.records = records
        self.last_call = ModelCall(
            prompt_id=prompt_id,
            deployment=self._deployment,
            model_version=getattr(response, "model", "") or "",
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=sum(item[1] for item in records),
            output_tokens=sum(item[2] for item in records),
            attempts=attempts,
            attempt_records=tuple(records),
        )


def _retry_seconds(error: Exception, fallback: float) -> float:
    response = getattr(error, "response", None)
    headers = getattr(response, "headers", None)
    if headers is None:
        return fallback
    raw = headers.get("retry-after")
    if raw is None:
        return fallback
    try:
        return float(raw)
    except ValueError:
        return fallback
