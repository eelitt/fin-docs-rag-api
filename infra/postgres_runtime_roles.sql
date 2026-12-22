-- Run against the application database after creating the three named roles.
-- Run as the current object owner with membership in fin_docs_migrator.
BEGIN;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO fin_docs_migrator;
GRANT USAGE ON SCHEMA public TO fin_docs_web, fin_docs_worker;

ALTER TABLE public.users OWNER TO fin_docs_migrator;
ALTER TABLE public.documents OWNER TO fin_docs_migrator;
ALTER TABLE public.jobs OWNER TO fin_docs_migrator;
ALTER TABLE public.stages OWNER TO fin_docs_migrator;
ALTER TABLE public.events OWNER TO fin_docs_migrator;
ALTER TABLE public.job_events OWNER TO fin_docs_migrator;
ALTER TABLE public.analyses OWNER TO fin_docs_migrator;
ALTER TABLE public.reports OWNER TO fin_docs_migrator;
ALTER TABLE public.role_calls OWNER TO fin_docs_migrator;
ALTER TABLE public.scorer_copies OWNER TO fin_docs_migrator;
ALTER TABLE public.ask_traces OWNER TO fin_docs_migrator;
ALTER TABLE public.eval_runs OWNER TO fin_docs_migrator;

GRANT SELECT, INSERT, UPDATE ON public.users, public.documents, public.jobs, public.stages TO fin_docs_web;
GRANT SELECT, INSERT ON public.job_events TO fin_docs_web;
GRANT SELECT ON public.analyses, public.reports, public.role_calls, public.eval_runs TO fin_docs_web;
GRANT SELECT, INSERT, DELETE ON public.ask_traces TO fin_docs_web;
GRANT USAGE ON SEQUENCE public.job_events_id_seq, public.ask_traces_id_seq TO fin_docs_web;

GRANT SELECT, UPDATE ON public.documents TO fin_docs_worker;
-- The document store uses an upsert for stage updates.
GRANT INSERT ON public.documents TO fin_docs_worker;
GRANT SELECT, INSERT, UPDATE ON public.jobs TO fin_docs_worker;
GRANT SELECT, INSERT, UPDATE, DELETE ON public.stages, public.analyses, public.reports TO fin_docs_worker;
GRANT SELECT, INSERT ON public.job_events TO fin_docs_worker;
GRANT INSERT, UPDATE (evidence_ids) ON public.role_calls TO fin_docs_worker;
GRANT SELECT (job_id) ON public.role_calls, public.scorer_copies TO fin_docs_worker;
GRANT DELETE ON public.scorer_copies TO fin_docs_worker;
GRANT USAGE ON SEQUENCE public.job_events_id_seq, public.role_calls_id_seq TO fin_docs_worker;

COMMIT;
