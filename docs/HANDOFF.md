# Operations handoff

## Current work

Staging verification is pending. Configure the GitHub environments and staging-only evaluation credentials, provision the VNet-integrated staging environment, and complete the acceptance checks before production cutover. [Staging evaluation](03-architecture.md#staging-evaluation) · [Private-stack rollout](03-architecture.md#private-stack-rollout) · [Staging acceptance checks](03-architecture.md#staging-acceptance-checks)

## Private-stack decision

Keep the private-upload stack in service and prepare a later retirement. The earlier December 24 retirement date is superseded. The approved retention is up to 30 days for operational diagnostics and seven days for database backups, with analysis content removed on document deletion. The historical cleanup and retirement both need a planned rollout. [Private diagnostic retention](03-architecture.md#private-diagnostic-retention) · [Retirement procedure](03-architecture.md#private-stack-retirement)

## Now

Observed in Azure on 21 December 2026.

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

- Both apps use `ghcr.io/eelitt/fin-docs-rag-api:a3398f1e2177b076883d880a342a734d5573b909`. The ready revisions were `ca-fin-docs-rag--0000026` and `ca-fin-docs-rag-worker--0000012`.
- The website uses Basic Search `srch-fin-docs-rag-basic`, PostgreSQL `psql-fin-docs-rag` and Service Bus `sb-fin-docs-rag`. Free Search `srch-fin-docs-rag` also exists.
- Both apps share `cae-fin-docs-rag`, which has no VNet subnet. PostgreSQL public network access is enabled with two Azure-wide firewall rules. Its backup retention is already seven days.
- The web app has the SPA client ID and authority settings. The API audience and scope settings need rollout with the new image.

## Staging evaluation preflight

On 21 December 2026 GitHub listed no deployment environments and still had legacy repository-level deployment and eval secret names. An earlier preflight found only `chunks` on each Search service. Check the staging indexes and credentials before dispatching. [Live evaluation](03-architecture.md#live-evaluation)

## Useful checks

- Use [local setup and troubleshooting](03-architecture.md#running-locally) for server restarts, CA paths and stale frontend builds.
- Use [report chat checks](07-code-architecture.md#report-chat-checks) for version changes, retries and navigation.
- Record a new deployment snapshot only after observing the deployed services. Keep local test counts, personal accounts and branch state out of this file.
