from fin_docs_rag.ports import ModelCall

_CHAT_INPUT = 0.40 / 1_000_000
_CHAT_OUTPUT = 1.60 / 1_000_000
_EMBED = 0.02 / 1_000_000
_OPERATIONAL = (
    "surface", "request_id", "http_status", "reason", "latency_ms", "total_tokens", "cost_usd",
    "retrieval_attempts", "retrieval_ms", "retrieved_count", "kept_count", "source", "rewritten",
)
_MODEL = ("name", "prompt_id", "deployment", "model_version", "latency_ms", "input_tokens", "output_tokens", "tokens")
_ATTEMPT = ("latency_ms", "input_tokens", "output_tokens")


def operational_trace(trace: dict) -> dict:
    summary = {key: trace[key] for key in _OPERATIONAL if key in trace}
    children = []
    for call in trace.get("children") or []:
        child = {key: call[key] for key in _MODEL if key in call}
        attempts = call.get("attempts")
        if type(attempts) is int:
            child["attempts"] = attempts
        elif isinstance(attempts, list):
            child["attempts"] = [{key: value[key] for key in _ATTEMPT if key in value} for value in attempts]
        children.append(child)
    if "children" in trace:
        summary["children"] = children
    return summary


def cost_usd(children: list[tuple[str, ModelCall]]) -> float:
    total = 0.0
    for name, call in children:
        if name == "embed":
            total += call.input_tokens * _EMBED
        else:
            total += call.input_tokens * _CHAT_INPUT
            total += call.output_tokens * _CHAT_OUTPUT
    return total


def root_span(
    *,
    request_id: str,
    caller: str,
    instrument_ids: tuple[str, ...] | list[str],
    latency_ms: int,
    reason: str | None,
    chunk_ids: list[str],
    children: list[tuple[str, ModelCall]],
) -> dict:
    span: dict = {
        "request_id": request_id,
        "caller": caller,
        "latency_ms": latency_ms,
        "total_tokens": sum(call.input_tokens + call.output_tokens for _, call in children),
        "cost_usd": cost_usd(children),
        "chunk_ids": list(chunk_ids),
        "reason": reason,
        "children": [_child(name, call) for name, call in children],
    }
    if caller == "demo":
        span["instrument_ids"] = list(instrument_ids)
    return span


def _child(name: str, call: ModelCall) -> dict:
    body = {
        "name": name,
        "prompt_id": call.prompt_id,
        "deployment": call.deployment,
        "model_version": call.model_version,
        "latency_ms": call.latency_ms,
        "input_tokens": call.input_tokens,
        "output_tokens": call.output_tokens,
    }
    if len(call.attempt_records) > 1:
        body["attempts"] = [
            {"latency_ms": latency, "input_tokens": inputs, "output_tokens": outputs}
            for latency, inputs, outputs in call.attempt_records
        ]
    elif call.attempts != 1:
        body["attempts"] = call.attempts
    return body
