CREATE TABLE IF NOT EXISTS users (
    subject text PRIMARY KEY,
    email text NOT NULL,
    created timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id text PRIMARY KEY,
    owner text NOT NULL,
    name text NOT NULL,
    blob_location text NOT NULL,
    type text NOT NULL,
    size integer NOT NULL,
    predefined boolean NOT NULL,
    status text NOT NULL,
    stage text NOT NULL,
    created timestamptz NOT NULL,
    updated timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS jobs (
    id text PRIMARY KEY,
    document_id text NOT NULL,
    type text NOT NULL,
    status text NOT NULL,
    retry_count integer NOT NULL,
    created timestamptz NOT NULL,
    updated timestamptz NOT NULL,
    error_code text NOT NULL,
    error_message text NOT NULL,
    owner text NOT NULL,
    trace_id text NOT NULL
);

CREATE TABLE IF NOT EXISTS stages (
    document_id text NOT NULL,
    name text NOT NULL,
    status text NOT NULL,
    measured_progress double precision,
    created timestamptz NOT NULL,
    updated timestamptz NOT NULL,
    PRIMARY KEY (document_id, name)
);

CREATE TABLE IF NOT EXISTS events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    document_id text NOT NULL,
    stage text NOT NULL,
    previous_status text NOT NULL,
    new_status text NOT NULL,
    message text NOT NULL,
    time timestamptz NOT NULL
);

CREATE TABLE IF NOT EXISTS job_events (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL,
    execution text NOT NULL,
    time timestamptz NOT NULL,
    stage text NOT NULL,
    kind text NOT NULL,
    cause text NOT NULL,
    details jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS job_events_job ON job_events (job_id, id DESC);
CREATE INDEX IF NOT EXISTS job_events_failure ON job_events (time DESC, id DESC) WHERE kind = 'failed';
CREATE INDEX IF NOT EXISTS jobs_updated ON jobs (updated DESC, id);

CREATE TABLE IF NOT EXISTS analyses (
    document_id text NOT NULL,
    version integer NOT NULL,
    status text NOT NULL,
    structured_result jsonb NOT NULL,
    time timestamptz NOT NULL,
    job_id text NOT NULL DEFAULT '',
    PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS reports (
    document_id text NOT NULL,
    analysis_version integer NOT NULL,
    blob_location text NOT NULL,
    version integer NOT NULL,
    time timestamptz NOT NULL,
    PRIMARY KEY (document_id, version)
);

CREATE TABLE IF NOT EXISTS role_calls (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job_id text NOT NULL,
    role text NOT NULL,
    prompt_version text NOT NULL,
    tokens integer NOT NULL,
    evidence_ids text[] NOT NULL,
    status text NOT NULL,
    latency_ms integer NOT NULL DEFAULT 0,
    pass_number integer,
    deployment text NOT NULL DEFAULT '',
    model_version text NOT NULL DEFAULT '',
    input_tokens integer NOT NULL DEFAULT 0,
    output_tokens integer NOT NULL DEFAULT 0,
    time timestamptz
);

CREATE INDEX IF NOT EXISTS role_calls_job ON role_calls (job_id);
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS latency_ms integer NOT NULL DEFAULT 0;
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS pass_number integer;
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS deployment text NOT NULL DEFAULT '';
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS model_version text NOT NULL DEFAULT '';
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS input_tokens integer NOT NULL DEFAULT 0;
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS output_tokens integer NOT NULL DEFAULT 0;
ALTER TABLE role_calls ADD COLUMN IF NOT EXISTS time timestamptz;

UPDATE role_calls AS c
SET time = j.updated
FROM jobs AS j
WHERE c.job_id = j.id AND c.time IS NULL;

ALTER TABLE analyses ADD COLUMN IF NOT EXISTS job_id text NOT NULL DEFAULT '';

CREATE TABLE IF NOT EXISTS scorer_copies (
    job_id text PRIMARY KEY,
    copy jsonb NOT NULL
);

CREATE TABLE IF NOT EXISTS ask_traces (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    time timestamptz NOT NULL,
    trace jsonb NOT NULL
);
CREATE INDEX IF NOT EXISTS ask_traces_time ON ask_traces (time);
CREATE INDEX IF NOT EXISTS jobs_cleanup_due ON jobs (updated, id) WHERE type = 'delete' AND status = 'queued';

CREATE TABLE IF NOT EXISTS eval_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    suite text NOT NULL,
    time timestamptz NOT NULL,
    ok boolean NOT NULL,
    report jsonb NOT NULL
);
