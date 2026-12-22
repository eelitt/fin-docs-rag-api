import argparse
import os

from psycopg.types.json import Jsonb

from fin_docs_rag.adapters.postgres import PostgresEval, open_database
from fin_docs_rag.trace import operational_trace


def apply_retention(db) -> None:
    PostgresEval(db).prune_asks()
    rows = db.many(
        """SELECT id, trace FROM ask_traces
           WHERE trace->>'actor' <> 'public' AND trace->>'surface' = 'ask'"""
    )
    for row in rows:
        old = row["trace"]
        kept = operational_trace(old)
        kept["actor"] = old["actor"]
        kept.setdefault("retrieved_count", len(old.get("chunk_ids") or []))
        kept.setdefault("kept_count", len(old.get("kept") or []))
        if kept != old:
            db.run("UPDATE ask_traces SET trace = %s WHERE id = %s", (Jsonb(kept), row["id"]))
    db.run("DELETE FROM scorer_copies")
    db.run("UPDATE role_calls SET evidence_ids = '{}' WHERE cardinality(evidence_ids) > 0")
    db.run(
        """INSERT INTO jobs (
               id, document_id, type, status, retry_count, created, updated,
               error_code, error_message, owner, trace_id
           )
           SELECT 'delete:' || id, id, 'delete', 'queued', 0, updated, updated, '', '', '', ''
           FROM documents WHERE status = 'deleted' AND NOT predefined
           ON CONFLICT (id) DO NOTHING"""
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply database release changes as the migration role.")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--retention", action="store_true", help="Apply the approved historical diagnostic cleanup.")
    actions.add_argument("--prune", action="store_true", help="Expire Ask traces without running migrations.")
    args = parser.parse_args()
    db = open_database(
        os.environ["POSTGRES_HOST"], os.environ["POSTGRES_DATABASE"],
        os.environ["POSTGRES_USER"], os.environ["POSTGRES_PASSWORD"],
        os.environ.get("POSTGRES_SSLROOTCERT") or "system",
    )
    if args.prune:
        PostgresEval(db).prune_asks()
    else:
        db.migrate()
        if args.retention:
            apply_retention(db)


if __name__ == "__main__":
    main()
