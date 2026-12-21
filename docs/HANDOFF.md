# Operations handoff

## Pending infrastructure decision

The [upload infrastructure notes](../infra/upload.bicep) record a plan **before 24 December 2026** to return the website to Free Search, re-ingest the public shelf and retire Basic Search, PostgreSQL and Service Bus. This is a dated plan. Verify the decision and actual resources before any change.

Retiring that stack would interrupt private uploads and report chat and remove database history. Account for retained data, app settings, workflow secrets, worker traffic and the worker dependency in [deployment](03-architecture.md#deployment). Check public sheet, search and readiness after a switch. The date alone does not establish that a switch happened.

## Now

Last recorded snapshot from 21 December 2026, carried forward without a live check. Verify both image revisions and configuration before relying on it.

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Website image: `ghcr.io/eelitt/fin-docs-rag-api:83d336012f2b7db1227587c08d507b07392d47ff`

The app used Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker was `ca-fin-docs-rag-worker`, minimum replicas 0, on `ghcr.io/eelitt/fin-docs-rag-api:bb186267112b12c092b780ec06a35d7b0400695b`. The Free search service `srch-fin-docs-rag` was reserved for the return.

The workflow Search endpoint and key were configured for Basic. Entra External ID was configured on the web app only. The database had the additive `job_events` migration. Older jobs may lack detailed history.

## Staging evaluation preflight

During the preflight for `2332110`, Azure listed only `chunks` on each Search service, and GitHub listed no repository environments or Actions variables. The full staging run was blocked and was not dispatched. Recheck those prerequisites before dispatching. Use the existing shelf for a public Ask smoke test when provisioning is out of scope. [Live evaluation](03-architecture.md#live-evaluation)

## Useful checks

- Use [local setup and troubleshooting](03-architecture.md#running-locally) for server restarts, CA paths and stale frontend builds.
- Use [report chat checks](report-questions.md#testing) for version changes, retries and navigation. The report-chat golden suite uses fakes.
- Record a new deployment snapshot only after observing the deployed services. Keep local test counts, personal accounts and branch state out of this file.
