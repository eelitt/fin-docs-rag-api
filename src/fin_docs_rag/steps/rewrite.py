from fin_docs_rag.ports import Chat, DependencyFailure, ModelCall


def rewrite_followup(question: str, history: list[dict], chat: Chat) -> tuple[str, ModelCall]:
    data = chat.complete(
        "rewrite_v1", {"question": question, "history": [{"question": turn["question"]} for turn in history]}
    )
    call = chat.last_call
    if call is None:
        raise DependencyFailure("rewrite")
    rewritten = data.get("question")
    if not isinstance(rewritten, str):
        raise DependencyFailure("schema")
    return rewritten, call
