"""Admin reads. Stage snapshots belong to documents, never to historical jobs."""

# Keep failures even when a manual retry has changed the job's current status.
_FAILURES = """
    SELECT job_id, id, time, stage, cause, details FROM job_events WHERE kind = 'failed'
    UNION ALL
    SELECT j.id, NULL, j.updated,
           CASE WHEN d.updated = j.updated AND d.status = 'failed' THEN d.stage END,
           j.error_code, '{}'::jsonb
    FROM jobs j LEFT JOIN documents d ON d.id = j.document_id
    WHERE j.status = 'failed' AND NOT EXISTS (
        SELECT 1 FROM job_events e WHERE e.job_id = j.id AND e.kind = 'failed'
    )
"""

_LATEST = """
    SELECT DISTINCT ON (job_id) job_id, id, time, stage, cause, kind, details
    FROM job_events ORDER BY job_id, id DESC
"""


def activity(db, failures, q, status, stage, offset, limit):
    source = f"JOIN ({_FAILURES}) e ON e.job_id = j.id" if failures else f"LEFT JOIN ({_LATEST}) e ON e.job_id = j.id"
    when = "e.time" if failures else "GREATEST(j.updated, e.time)"
    step = "e.stage" if failures else """COALESCE(e.stage,
        CASE WHEN d.updated = j.updated OR j.status IN ('running','queued') THEN d.stage END)"""
    rows = db.many(f"""
        WITH activity AS (
            SELECT j.id, j.document_id, j.type, j.status, j.created, j.updated, j.trace_id,
                   j.error_code, j.error_message, j.retry_count, j.owner,
                   COALESCE(d.name, j.document_id) AS name,
                   COALESCE(u.email, NULLIF(d.owner,''), 'public') AS actor,
                   {step} AS stage, {when} AS occurred, e.id AS event_id, e.cause, e.details->>'check' AS check_message,
                   e.details->>'model_attempts' AS model_attempts
            FROM jobs j {source}
            LEFT JOIN documents d ON d.id = j.document_id
            LEFT JOIN users u ON u.subject = d.owner
        )
        SELECT * FROM activity
        WHERE (%s = '' OR status = %s) AND (%s = '' OR stage = %s)
          AND strpos(lower(name || ' ' || id || ' ' || trace_id), lower(%s)) > 0
        ORDER BY occurred DESC, event_id DESC NULLS LAST, id DESC LIMIT %s OFFSET %s
    """, (status, status, stage, stage, q, limit, offset))
    if rows:
        totals = db.many("""
            SELECT job_id, NULLIF(SUM(tokens), 0) AS tokens FROM role_calls
            WHERE job_id = ANY(%s) AND (prompt_version <> '' OR role = 'embed' OR tokens > 0)
            GROUP BY job_id
        """, ([r["id"] for r in rows],))
        tokens = {r["job_id"]: r["tokens"] for r in totals}
        for row in rows:
            row["tokens"] = tokens.get(row["id"])
    return rows


def metrics(db):
    result = db.one("""
        WITH completed AS (
            SELECT id, EXTRACT(EPOCH FROM updated - created) AS duration
            FROM jobs WHERE status = 'completed' AND type <> 'delete'
        ), retries AS (
            SELECT DISTINCT job_id FROM job_events
            WHERE kind IN ('manual_retry','stage_retry','model_retry','redelivery')
        ), passes AS (
            SELECT job_id, COUNT(*) AS n FROM role_calls
            WHERE role = 'analysis' AND status = 'ok' GROUP BY job_id
        )
        SELECT percentile_cont(0.5) WITHIN GROUP (ORDER BY duration) AS median,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY duration) AS p95,
               COUNT(retries.job_id) AS retried, AVG(passes.n) AS passes
        FROM completed LEFT JOIN retries ON retries.job_id = completed.id
        LEFT JOIN passes ON passes.job_id = completed.id
    """)
    result["retrying"] = db.one(f"""
        SELECT COUNT(*) AS n FROM jobs j JOIN ({_LATEST}) e ON e.job_id = j.id
        WHERE j.status IN ('running','queued') AND
            (e.kind IN ('manual_retry','stage_retry','model_retry','lock_lost','redelivery')
             OR (e.details->>'attempt')::integer > 1)
    """)["n"]
    result["causes"] = db.many(f"""
        SELECT f.stage, f.cause, COUNT(*) AS failures,
               COUNT(*) FILTER (WHERE j.status = 'completed') AS recovered
        FROM ({_FAILURES}) f JOIN jobs j ON j.id = f.job_id
        GROUP BY f.stage, f.cause ORDER BY failures DESC
    """)
    result["roles"] = db.many("""
        SELECT role, COUNT(*) AS calls, COUNT(*) FILTER (WHERE c.status = 'failed') AS failed,
               SUM(tokens) AS tokens, SUM(input_tokens) AS inputs, SUM(output_tokens) AS outputs,
               AVG(NULLIF(latency_ms,0)) AS latency,
               COUNT(*) FILTER (WHERE input_tokens + output_tokens = 0) AS missing,
               COUNT(*) FILTER (WHERE j.status = 'completed' AND input_tokens + output_tokens > 0) AS measured_completed,
               SUM(tokens) FILTER (WHERE j.status = 'completed') AS completed_tokens,
               SUM(input_tokens) FILTER (WHERE j.status = 'completed') AS completed_in,
               SUM(output_tokens) FILTER (WHERE j.status = 'completed') AS completed_out
        FROM role_calls c JOIN jobs j ON j.id = c.job_id
        WHERE prompt_version <> '' OR role = 'embed' OR c.status = 'failed' OR tokens > 0
        GROUP BY role ORDER BY SUM(tokens) DESC
    """)
    return result
