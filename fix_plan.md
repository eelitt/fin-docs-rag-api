# Fix and rollout plan for `65257f0`

The immediate goal is to resume processing the existing upload and get a verified release of the web and worker apps. The wider rollout also covers access control, deletion, diagnostics, and evidence quality. Use [the operations handoff](docs/HANDOFF.md#now) for the dated Azure observations and [the code map](docs/07-code-architecture.md) for entry points and tests.

## Production recovery decision

**Approved on 22 December 2026.** Recover the production worker first. Fix and stage the website sign-in change after worker recovery.

Recheck the live revisions and queue counts before recovery. Confirm that there is only one effective consumer of the production queue before changing worker revisions.

## 1. Restore PostgreSQL connectivity and processing

The deployed worker received a delivery and failed with `certificate verify failed` while looking up its job record. The commit changed the database client to `verify-full` with the container's system trust store. The exact cause within that trust chain remains unverified. The earlier failed analysis is independent of the queued upload because the worker looks up the delivered job ID. [PostgreSQL connection](src/fin_docs_rag/adapters/postgres.py) · [Worker delivery](src/fin_docs_rag/worker.py)

The production worker now uses the packaged `certifi` CA bundle and has processed the original upload through indexing. Report completion remains open because the model omitted `minimum_return` on both targeted retries. [Observed recovery](docs/HANDOFF.md#now)

- Check the Azure PostgreSQL FQDN and presented certificate chain from the candidate container or an equivalent network and image. Select the trusted CA bundle using Microsoft's guidance. Make the bundle available at a reproducible path and wire `POSTGRES_SSLROOTCERT` into both app definitions and any migration or evaluation runner that needs it. Keep certificate and hostname verification enabled. [Azure PostgreSQL TLS troubleshooting](https://learn.microsoft.com/en-us/azure/postgresql/security/security-tls-troubleshoot) · [App definitions](infra/upload.bicep)
- Verify that the configured connection succeeds from the candidate image, that a wrong hostname fails in staging, and that the worker's runtime login can read and claim a synthetic job. Confirm which schema and permissions are in place before starting the candidate worker.
- Apply the validated worker change through an approved production operation. Check compatibility with the serving web revision and the queue before replacing the worker. Verify that the original upload completes and has a stored report. Check worker errors and active and dead-letter counts. If the message has moved to the dead-letter queue, inspect the job status and use the supported targeted retry or recovery path. Leave the unrelated failed analysis for its owner to handle.
- Verify the web app with full `/ready` and signed-in traffic once the sign-in fix is ready. A certificate failure can prevent the new web revision from serving while the previous revision continues to answer requests.

### Report analysis follow-up

The analysis prompt requires all 17 report fields. The model response schema accepts an array with any subset of them. A local reproduction passed a 16-field response through the actual adapter, then the report validator rejected it with the production error. [Analysis prompt](prompts/analysis_v1.md) · [Model schema](src/fin_docs_rag/adapters/openai_chat.py) · [Report validation](src/fin_docs_rag/domain/verify.py) · [Production findings](docs/HANDOFF.md#now)

Require each named field in the model response schema. Preserve the existing proof requirements for values and explicit absence. Verify in staging that a quoted no-guarantee statement produces a cited text field, an unsupported value stays empty, and a response that omits a field takes the bounded schema retry path. Retry only the original upload after verifying a worker release with the corrected schema.

The local candidate uses the required-field schema. Two synthetic calls to the production worker's configured model returned all fields on the first attempt. Evidence verification kept the cited no-guarantee statement and left the field empty when the input only stated an ongoing cost. Staged upload and production promotion are pending. [Staging preflight](docs/HANDOFF.md#staging-evaluation-preflight)

## 2. Repair Entra sign-in before promoting the web revision

`openClient()` reads `scopes` even though the declaration is inside `readRole()`. The signed-out path reproduced `ReferenceError: scopes is not defined` locally. The frontend build and existing board and report tests both passed, so add coverage that actually opens a session. [Session code](frontend/src/session.js) · [Token validation](src/fin_docs_rag/adapters/entra.py)

- Move scope initialization into `openClient()` after it reads `/sign-in/config`. Validate that the browser requests the configured API scope for interactive login and silent renewal. Give an expired or interaction-required session a usable path back to sign-in.
- Configure the SPA redirect URI, v2 API access tokens, delegated permission, and the web app's `ENTRA_API_AUDIENCE` and `ENTRA_API_SCOPE`. Confirm that an existing owner keeps the same Entra `oid` and that the API receives the email claim needed for a new account. [Entra rollout steps](docs/03-architecture.md#private-stack-rollout)
- Exercise signed-out initialization, sign-in, session renewal, sign-out, new-account creation, and an existing owner opening their board and report. Check admin and ordinary users, and verify that the API rejects an ID token, a wrong audience, or a missing delegated scope.

## 3. Require a working deployment before marking the release successful

The initial deploy failed because the production secrets were absent. The environment and dedicated app-scoped OIDC identity were configured and the rerun authenticated. It went green after Azure accepted both updates, while the subsequent revision and queue checks exposed the runtime failure. [Deploy workflow](.github/workflows/deploy.yml) · [Successful rerun](https://github.com/eelitt/fin-docs-rag-api/actions/runs/50990684902/attempts/2)

- Preserve the `main`-only production environment, digest deployment, and build-only feature worker workflow. Scan the same image digest that will be promoted. Record the immutable OIDC subject `repo:eelitt@59953833/fin-docs-rag-api@1471658565:environment:production` in the deployment guide. Review legacy secrets and branch federation for removal after a verified cutover. No independent reviewer was available when the environment was configured. Confirm a reviewer with the owner if an eligible second person becomes available.
- Add bounded candidate-revision checks that compare the deployed digest and approved web revision. Confirm full `/ready` against the candidate, since the base hostname can still answer from an older revision and `/ready/public` excludes PostgreSQL. For the worker, prove a synthetic upload goes through the staged queue to completion. An idle replica count of zero can be normal for this worker.
- Define how a partial release is handled before running the production job. If the worker update succeeds and the web update fails, CI should report the failed step, the last verified revisions, and whether the two versions may safely run together. Use the verified rollback procedure if their job contracts differ. Verify production with the active web revision and a permitted queue smoke check. [Deployment guide](docs/03-architecture.md#deployment) · [Azure revision behavior](https://learn.microsoft.com/en-us/azure/container-apps/revisions)

## 4. Stage database roles, private networking, and deletion

Schema migration moved out of runtime startup. The release includes a separate migration entry point, runtime grants, a VNet-integrated app environment, and private PostgreSQL DNS. That order matters because a healthy connection alone does not prove that the schema or runtime grants are correct. [Migration entry point](src/fin_docs_rag/adapters/db_release.py) · [Runtime grants](infra/postgres_runtime_roles.sql) · [Private network template](infra/private-database-network.bicep)

- Locate or provision the staging resources described in the handoff. From the staging network, apply schema changes with the migration identity, grant the web and worker only the required runtime access, and check that both runtime logins are denied schema changes. Verify the database FQDN resolves privately. Plan the production firewall and old credential changes after both replacement runtimes pass acceptance. [Private-stack rollout](docs/03-architecture.md#private-stack-rollout)
- Test the tombstone and cleanup job with synthetic uploads. Verify access disappears immediately for board, report chat, and private Ask even while Search still has old chunks. Exercise repeat delete, deletion during processing, cross-owner access, temporary DB or queue failures, and retry. Confirm cleanup removes the uploaded PDF, indexed chunks, report blobs, and analysis rows.
- Give pending cleanup a scheduled retry path that can run during web scale-to-zero. The current resend loop runs inside the web process. Reuse the durable cleanup intent and verify recovery after a failed send or redelivery without creating multiple effective consumers. Record how stalled cleanup is detected. [Runtime boundaries](docs/03-architecture.md#runtime-boundaries) · [Cleanup persistence](src/fin_docs_rag/adapters/postgres.py) · [Cleanup worker](src/fin_docs_rag/worker.py)

## 5. Align diagnostics and enforce retention

The admin API removed quotes, numbers, and raw scorer output. The frontend still renders those fields. Background pruning also depends on runtime activity, so an idle app can miss the approved retention deadline. [Admin API](src/fin_docs_rag/http/eval_view.py) · [Admin frontend](frontend/src/EvalPage.jsx)

- Remove the empty admin columns and scorer panel while preserving field states, job events, and usage. Test a synthetic private trace through the API, stored diagnostics, and telemetry. Verify that operational metadata is available and the synthetic report text is absent.
- Schedule `db_release --prune` from the private network with the web database role. Verify the 30-day diagnostic window and the seven-day backup policy. Review telemetry exports and storage retention with the same synthetic marker.
- Rehearse `db_release --retention` in staging, review what historical records it would alter, then obtain approval for production historical cleanup after the new runtimes are verified. That operation strips stored content and queues existing tombstones. [Retention procedure](docs/03-architecture.md#private-diagnostic-retention)

## 6. Verify upload limits, provenance, and answer behavior

- **Uploads and limits.** Validate the Linux subprocess limits and ingress client addressing on the staged image. Use synthetic cases for streamed size limits, corrupt and password-protected PDFs, page and text limits, and a valid upload. Check that failed parsing leaves no indexed chunks, the board shows an intelligible error, and another upload can still run. [Upload parser](src/fin_docs_rag/ingest/upload_pdf.py) · [Request limits](src/fin_docs_rag/http/limits.py)
- **Corpus, sheet, and Search.** Verify the downloaded and cached public PDFs against their pinned digests. Validate the existing published sheet with the new reader, add and backfill the three provenance fields in staging Search, and check citations from both sheet and retrieval. The web app can reject an incompatible sheet at readiness. Stage corpus and Search writes before publishing a sheet so a partial ingestion can be detected and recovered. [Ingestion workflow](docs/03-architecture.md#shelf-ingestion) · [Sheet validation](src/fin_docs_rag/domain/sheet.py)
- **Ask and report chat.** Keep arithmetic and quote checks in the domain layer. Exercise the new field and qualifier checks against periods, dates, currencies, missing evidence, explicit and contextual follow-ups, cross-document references, and refusals. Use both current and older stored reports. Check the prompts, response schemas, traces, and golden cases together. [Report chat checks](docs/07-code-architecture.md#report-chat-checks) · [Answer pipeline](src/fin_docs_rag/pipeline.py)

## 7. Make staging evaluation comparable

The eval workflow now uses a fixed `staging-evaluation` environment and resolves the baseline to a commit on the candidate's first-parent release history. The comparator requires matching corpus and golden fingerprints. The audited commit changed the source manifest and the report-chat golden cases, so an ordinary comparison directly against `a3398f1` is incompatible. [Eval workflow](.github/workflows/eval.yml) · [Comparator](src/fin_docs_rag/eval/staging.py)

- Configure staging-only secrets and the three dedicated indexes. Confirm that staging credentials cannot reach production. Verify environment protection and baseline resolution before running a credentialed comparison.
- Run a same-ref comparison to verify workflow wiring and fixture cleanup. To measure changes against the old implementation, use a common frozen corpus, Search snapshot, and golden set with compatible fingerprints for both runs. Record the manifest and golden changes separately if those inputs must change. [Staging evaluation procedure](docs/03-architecture.md#staging-evaluation)

## Verification and closeout

- The audit ran 354 non-integration Python tests and six Node tests, and the frontend build passed. It reproduced the sign-in error using a separate session check. Live staging and the fixes above are pending.
- Run focused tests during each change, then run `uv run pytest --ignore=tests/integration`, `node --test frontend/board.test.js frontend/report.test.js`, and `npm run build --prefix frontend`. Follow the [staging acceptance checks](docs/03-architecture.md#staging-acceptance-checks) with synthetic uploads. Confirm the original production upload advances and both intended revisions are healthy before closing the incident.
- Update the relevant guide, record the observed Azure revisions and outcomes in [HANDOFF.md](docs/HANDOFF.md), and verify Markdown links and `git diff --check`. The current retention and private-stack decisions are recorded in the handoff.
