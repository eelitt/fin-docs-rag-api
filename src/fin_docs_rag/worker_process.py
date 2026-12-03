from pathlib import Path


def process_one(source, handle) -> None:
    message = source.receive()
    if message is None:
        return
    source.renew(message.job_id)
    try:
        handle(message)
    except Exception:
        source.abandon(message.job_id)
        raise
    source.complete(message.job_id)


def main() -> None:
    from fin_docs_rag.composition import build_worker
    from fin_docs_rag.config import load_env_file, settings_from_env
    from fin_docs_rag.worker import handle

    load_env_file(Path.cwd() / ".env")
    deps, source = build_worker(settings_from_env())
    process_one(source, lambda delivery: handle(delivery, deps))


if __name__ == "__main__":
    main()
