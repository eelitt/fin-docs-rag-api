# Operations handoff

## Current work

Follow [retirement and portfolio](08-retirement-and-portfolio.md). December 22, 2026. Retirement supersedes the recovery rollout and earlier keep-running decision. Preserve the External ID directory and production group. No private archive.

- Completed — disabled GitHub deployment, live evaluation and image workflows. Tagged source b9a6e7f locally. Saved the public sheet from revision 0000026, 462 verified comparisons, ten selected public recordings, aggregate evaluation data and [desktop](azure-board-1440.png) and [mobile](azure-board-390.png) screenshots.
- Completed — confirmed zero active and dead-letter messages, stopped both apps, ran cleanup for 28 document rows including old tombstones. Observed zero active upload blobs, private chunks on either Search service, analyses, reports and scorer copies. No private archive. PostgreSQL backups and blob soft deletion were configured for seven days. Provider-managed copies may remain.
- Completed — verified staging group removal, both GitHub deployment registrations removed, repository and production Azure secrets cleared. Enabled GitHub Pages.
- Published — [GitHub Pages](https://eelitt.github.io/fin-docs-rag-api/) passed [deployment checks](https://github.com/eelitt/fin-docs-rag-api/actions/runs/51056266303). The original backend is tagged `azure-source-2026-12-22`. Verified the deployed tour, keyboard selection, report tabs, replay, mobile widths and hash refresh in Edge with no API calls.
- Demo data — three cited recordings, four failed verification examples, two missing-evidence cases and one advice refusal. The holding-period recording repeats a sentence. The synthetic report uses the original report component. The separate November 29 MLflow figures describe an older evaluation, not the ten recordings.
- Follow up December 24 — check daily Actual Cost by resource group for usage after December 22 in Azure Cost Management. The December 22 query still included earlier usage. If trial access has expired, record the limitation. Leave the spending limit on and preserve the External ID directory and its billing link pending separate review. Check provider retention before making any permanent-erasure claim.

### Azure inventory on December 22

The staging group is gone. Deletion of the Container Apps environment completed on December 22. The final production inventory returned only `findocsrag` (preserved External ID). Keep its resource group and subscription linkage intact. The remaining retirement check is delayed billing.

The project-scoped Foundry grant and custom deployment role were removed. Subscription-wide Owner and Foundry User permissions were left unchanged. Both log workspaces had 30-day default retention before deletion.

### Portfolio workspace

The demo now opens on the original processing board. The sidebar, public document cards, document panel and full report reuse the Azure application's React components. Sample actions are local and reset on reload. Use [the synthetic report](https://eelitt.github.io/fin-docs-rag-api/#report/sample-north-lake) for performance scenarios and follow-ups. See [static portfolio](03-architecture.md#static-portfolio) for the routes and checks. Keep account screenshots out of public artifacts.

## Historical recovery notes

The [fix and rollout plan for `65257f0`](../fix_plan.md) describes the previous recovery decision. The following notes describe the former environment. Do not resume its rollout.

Staging verification is pending. Configure the GitHub environments and staging-only evaluation credentials, provision the VNet-integrated staging environment, and complete the acceptance checks before production cutover. [Staging evaluation](03-architecture.md#staging-evaluation) · [Private-stack rollout](03-architecture.md#private-stack-rollout) · [Staging acceptance checks](03-architecture.md#staging-acceptance-checks)

## Historical private-stack decision (superseded)

Keep the private-upload stack in service and prepare a later retirement. The earlier December 24 retirement date is superseded. The approved retention is up to 30 days for operational diagnostics and seven days for database backups, with analysis content removed on document deletion. The historical cleanup and retirement both need a planned rollout. [Private diagnostic retention](03-architecture.md#private-diagnostic-retention) · [Retirement procedure](03-architecture.md#private-stack-retirement)

## Before shutdown

On 22 December 2026, the public hostname still served web revision `ca-fin-docs-rag--0000026`. Inside candidate `ca-fin-docs-rag--0000028`, `/ready/public` returned 200 and `/ready` returned 503. A PostgreSQL read failed certificate verification with the current configuration and succeeded with the packaged CA bundle under `verify-full`. Azure listed worker revision `ca-fin-docs-rag-worker--0000014` as ready on the report-schema image with the packaged CA configured. [Recovery plan](../fix_plan.md#1-restore-postgresql-connectivity-and-processing)

A completed report from that worker had 27 of 28 fields marked `not_extracted`. The current verifier accepted evidence for four of the missing fields when tested directly against the stored index. Local reproduction confirmed that a later analysis pass could discard a field verified on an earlier pass. [Upload path](06-ai-architecture.md#upload-path)

On 22 December 2026, worker revision `ca-fin-docs-rag-worker--pg-ca-20261222` restored PostgreSQL connectivity on the same image by using its packaged CA bundle with `verify-full`. The original upload exhausted its initial queue delivery. Two targeted retries reached analysis, where report validation rejected both model responses for omitting `minimum_return`. The upload remains failed without a report. Service Bus showed zero active messages and zero dead letters. Web revision `ca-fin-docs-rag--0000026` remained the ready revision. [Recovery plan](../fix_plan.md#1-restore-postgresql-connectivity-and-processing)

The original PDF's extracted text explicitly says that a minimum return is not guaranteed. Production diagnostics on 22 December showed two jobs with missing-field validation failures in the preceding 30 days. [Report analysis follow-up](../fix_plan.md#report-analysis-follow-up)

On 22 December 2026, the deploy rerun authenticated through the new `production` OIDC identity and updated the image on both apps. The new web revision `ca-fin-docs-rag--0000027` returned HTTP 503 from its readiness probe. The previous revision `ca-fin-docs-rag--0000026` continued serving. Worker revision `ca-fin-docs-rag-worker--0000013` failed PostgreSQL certificate verification when reading a queued job. Service Bus showed one active message and zero dead letters. [Deploy rerun](https://github.com/eelitt/fin-docs-rag-api/actions/runs/50990684902/attempts/2) · [Recovery plan](../fix_plan.md#1-restore-postgresql-connectivity-and-processing)

Observed in Azure on 21 December 2026.

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

- Both apps use `ghcr.io/eelitt/fin-docs-rag-api:a3398f1e2177b076883d880a342a734d5573b909`. The ready revisions were `ca-fin-docs-rag--0000026` and `ca-fin-docs-rag-worker--0000012`.
- The website uses Basic Search `srch-fin-docs-rag-basic`, PostgreSQL `psql-fin-docs-rag` and Service Bus `sb-fin-docs-rag`. Free Search `srch-fin-docs-rag` also exists.
- Both apps share `cae-fin-docs-rag`, which has no VNet subnet. PostgreSQL public network access is enabled with two Azure-wide firewall rules. Its backup retention is already seven days.
- The web app has the SPA client ID and authority settings. The API audience and scope settings need rollout with the new image.

## Historical staging evaluation preflight

On 22 December 2026, the base staging deployment in `rg-fin-docs-rag-staging` succeeded with separate Search, model deployments, storage and telemetry. The end-to-end web, worker and sign-in acceptance checks are pending. [Staging acceptance checks](03-architecture.md#staging-acceptance-checks)

On 22 December 2026, the Azure subscription listed only the production web and worker apps. The GitHub repository listed only the `production` environment. The report schema candidate still needs its staged upload check before worker promotion. [Report analysis follow-up](../fix_plan.md#report-analysis-follow-up)

On 21 December 2026 GitHub listed no deployment environments and still had legacy repository-level deployment and eval secret names. An earlier preflight found only `chunks` on each Search service. Check the staging indexes and credentials before dispatching. [Live evaluation](03-architecture.md#live-evaluation)

## Useful checks

- Use [local setup and troubleshooting](03-architecture.md#running-locally) for server restarts, CA paths and stale frontend builds.
- Use [report chat checks](07-code-architecture.md#report-chat-checks) for version changes, retries and navigation.
- Record a new deployment snapshot only after observing the deployed services. Keep local test counts, personal accounts and branch state out of this file.
