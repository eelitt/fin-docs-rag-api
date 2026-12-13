import logging
from pathlib import Path

from fin_docs_rag.worker import LockLost

logger = logging.getLogger(__name__)


def process_one(source, handle) -> None:
    message = source.receive()
    if message is None:
        return
    source.renew(message.job_id)
    try:
        handle(message)
    except LockLost:
        try:
            source.abandon(message.job_id)
        except Exception:
            logger.exception("abandon failed")
        return
    except Exception:
        source.abandon(message.job_id)
        raise
    source.complete(message.job_id)


def main() -> None:
    from fin_docs_rag.composition import build_worker
    from fin_docs_rag.config import load_env_file, settings_from_env
    from fin_docs_rag.worker import handle, settle_dead_letters

    load_env_file(Path.cwd() / ".env")
    deps, source = build_worker(settings_from_env())
    settle_dead_letters(source, deps)
    process_one(source, lambda delivery: handle(delivery, deps))


if __name__ == "__main__":
    main()
