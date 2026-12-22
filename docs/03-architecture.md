# Runtime and operations

[Product and API](02-product.md) · [AI pipeline](06-ai-architecture.md) · [Code map](07-code-architecture.md) · [Deployment snapshot](HANDOFF.md)

## Static portfolio

The [retirement plan](08-retirement-and-portfolio.md) supersedes the earlier public-only migration. GitHub Pages serves a separate [React entry](../frontend/portfolio/main.jsx) from the [Pages workflow](../.github/workflows/pages.yml). Run `npm run build:portfolio --prefix frontend` after installing frontend dependencies. Only the portfolio dist directory is published. Hash routes support direct links under the repository path.

The [sample board](../frontend/portfolio/SampleBoard.jsx) reuses the original board, details drawer and report reader. The default route and `#report` open the board. `#report/sample-north-lake` opens the synthetic report, and `#funds` opens the public shelf. Upload, retry and deletion change only in-memory samples. Sample chat reads saved answers and field evidence. Reloading restores the initial documents.

The [snapshot](../frontend/src/snapshot/) contains public evidence excerpts, precomputed comparison sentences, selected recordings, aggregate evaluation results and synthetic report examples. Keep private data and credentials out of these files. Test changes with `node --test frontend/portfolio.test.js` and `uv run pytest tests/domain/test_portfolio.py`. The remaining guide describes the original full service.

## Running locally

Complete the [dependency setup](../README.md#running-locally). The server reads an existing `sheet.json` from Blob Storage and queries the Azure AI Search index `chunks`. Starting the server does not ingest the shelf or start the worker.

Set the following in an untracked root `.env` or the process environment. Exported variables take precedence. See [config.py](../src/fin_docs_rag/config.py) for parsing and [composition.py](../src/fin_docs_rag/composition.py) for conditional requirements.

| Capability | Settings |
| --- | --- |
| Public web app | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `AZURE_SEARCH_ENDPOINT`, `AZURE_STORAGE_ACCOUNT`, `AZURE_STORAGE_CONTAINER` |
| Azure access | Missing `AZURE_OPENAI_API_KEY`, `AZURE_SEARCH_API_KEY` or `AZURE_STORAGE_KEY` selects Azure identity for the respective service. Use an authorized identity such as an Azure CLI login. |
| Account and job stores | Setting `POSTGRES_HOST` also requires `POSTGRES_DATABASE`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `AZURE_SERVICEBUS_NAMESPACE` and `AZURE_SERVICEBUS_QUEUE`. PostgreSQL verifies the server hostname and CA. Set `POSTGRES_SSLROOTCERT` to an absolute PEM bundle path when the default system trust is insufficient. The Azure worker template uses the image’s packaged `certifi` bundle. Service Bus uses identity. |
| Upload storage | Set `AZURE_STORAGE_UPLOADS_CONTAINER` for a separate container. Otherwise the app uses the shelf container. |
| Web sign-in | Configure the stores above, `ENTRA_CLIENT_ID` for the SPA, `ENTRA_AUTHORITY` for its external tenant, `ENTRA_API_AUDIENCE` for the API application ID, and `ENTRA_API_SCOPE` for the full delegated scope URI. Register `http://localhost:8000/` as a SPA redirect. The worker needs no Entra sign-in settings. |
| Telemetry | `APPLICATIONINSIGHTS_CONNECTION_STRING` enables export. |

```sh
npm ci --prefix frontend
npm run build --prefix frontend
uv run uvicorn fin_docs_rag.http.serve:app --host localhost --port 8000
```

Open [localhost](http://localhost:8000/). Rebuild after UI changes and restart this server after Python changes. On Windows, if a local CA bundle is needed, use an absolute path for both `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE`. Child processes can have different working directories.

## Runtime boundaries

- **Public reads.** `GET /sheet` reads the blob. `GET /compare` takes `isin_a` and `isin_b` and computes the ongoing-cost comparison. Neither calls a model.
- **Questions** use [the request envelope](02-product.md#request-envelope) to scope Search. Private results require an active document row owned by the caller before they can reach the model. This applies to every Search call, including the fee follow-up. The public shelf can answer during a PostgreSQL outage. [Report chat](06-ai-architecture.md#report-chat) uses the shelf to detect references to other funds.
- **Uploads** pass streamed byte and PDF signature checks in the web app. The worker validates and parses the PDF in a separate process before indexing. A corrupt or password-protected file fails at the parse stage. The worker allows up to 100 pages, 500,000 extracted characters, 1,000 chunks and 20 seconds for parsing. Linux also applies a 512 MiB process address-space limit and a 20-second CPU limit.
- **Deletion** marks the database row and records a cleanup job atomically. A repeat delete can resend the same job. While the web app runs, it periodically resends pending jobs. The worker removes the uploaded PDF, indexed chunks, stored report blobs and associated analysis content. The tombstone remains authoritative during cleanup or service outages.
- **Worker.** `uv run python -m fin_docs_rag.worker_process` settles dead letters and attempts one delivery. It can modify live records and consume queued work. The web server alone leaves jobs queued.
- **Limits** apply per web process. Ask, chat and upload share an early budget of 120 requests per client address and 600 total per 10 minutes. Ask and report chat share a model budget of 20 accepted requests per verified subject or public address and 80 total per 10 minutes. Version conflicts and failed report reads use only the early budget. On apps reachable solely through Azure Container Apps HTTP ingress, set `TRUST_AZURE_INGRESS=1` to use the rightmost forwarded address supplied by that ingress. Other deployments use the ASGI peer address.
- **Local tools.** [The MCP server](../src/fin_docs_rag/mcp_server.py) exposes retrieval and comparison over stdio.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| API responds but the board fails | `GET /health` checks the process. `GET /ready` reads the sheet, pings Search and checks configured PostgreSQL. The private-stack ingress uses `GET /ready/public` so PostgreSQL outages do not block public routes. Neither readiness endpoint exercises the model or queue. |
| Old UI or missing evaluation data | Rebuild the frontend. Check `/openapi.json` for `/eval/failures` and restart stale servers. Detailed history needs the event schema and a worker recording attempts. Older attempts cannot be reconstructed. |
| Sign-in works but uploads stall | Check queue permissions, worker image and delivery history. Inspect the failed stage before replacing a PDF. |

## Shelf ingestion

The [download script](../scripts/download_sources.py) populates ignored local files from the [manifest](../sources/manifest.json). Downloads and cached PDFs must match the pinned SHA-256 digest. If publisher bytes change, review the new PDF and update its manifest date and digest before distributing it or running ingestion. The following commands write to configured Azure resources. Check the target account and index first.

| Command | Effect |
| --- | --- |
| `uv run ingest index` | Verify PDFs and prepare a validated sheet, then upload PDFs and replace search chunks per document. Publish the sheet only after those writes succeed. A storage or Search failure can leave some blobs or chunks updated while the last sheet stays available. |
| `uv run ingest search` | Embed local chunks and replace them in Search. Leaves PDFs and sheet in storage untouched. |
| `uv run ingest sheet` | Recompute ongoing charge, risk indicator and holding period from local KIDs against the existing sheet, without model calls. Use after a full rebuild to enforce coverage. |

## Deployment

Before promoting grounding version 1, run the staging live suites and verify a freshly indexed public shelf. Full `ingest index` publishes the grounding version with the completed sheet. The grammar-only `ingest sheet` preserves the prior version. Lookups through `/ask` use PDF search until a current sheet is available. Release the web and worker images together. Previously saved private reports become eligible for direct chat answers after re-analysis.


| Workflow | Trigger and effect |
| --- | --- |
| [Tests](../.github/workflows/tests.yml) | Push and pull request. Downloads sources, runs Python, frontend, and deployment-script tests, and scans dependencies and the built image. |
| [Live evaluation](../.github/workflows/eval.yml) | Manual. Choose the [evaluation mode](#live-evaluation) before dispatching. Neither mode gates deployment. |
| [Deploy](../.github/workflows/deploy.yml) | Push to `main`. Runs tests, publishes and scans the image by digest, then updates and verifies both apps from the `production` environment. Both apps must exist. The worker updates first. |
| [Worker image](../.github/workflows/worker-image.yml) | Manual or matching paths on `feature/agentic-document-process`. Builds the image locally on the runner. |

Before enabling production releases, restrict the GitHub `production` environment to the `main` branch and configure independent reviewers where supported. Add the three `PRODUCTION_AZURE_*` secrets to that environment. Scope the Azure identity to reading and updating the two container apps and their revisions, bind its GitHub federation to `repo:OWNER/REPOSITORY:environment:production`, and remove legacy branch-based grants and repository deployment secrets after verifying the cutover.

[The production deploy script](../scripts/deploy_container_apps.sh) expects single-revision mode and the full `/ready` ingress probe on the serving web revision. It applies the packaged PostgreSQL CA bundle with each image update. Provide `PRODUCTION_ENTRA_API_AUDIENCE` and `PRODUCTION_ENTRA_API_SCOPE` as production environment variables when those settings need to be added or updated on the web app. Register the SPA redirect URI and API permissions in Entra before releasing. The script checks the worker revision by digest, then waits for the intended web revision and verifies `/ready` on both the candidate and public hostnames. If the candidate takes traffic and verification fails, the script copies the previous web revision and checks that it is serving. A scaled-to-zero worker can pass the revision check. Verify actual processing with a staged upload.

[Dockerfile](../Dockerfile) builds the React bundle and packages it with Python and the runtime prompts. Provision infrastructure and apply database migrations before running the production workflow. [main.bicep](../infra/main.bicep) does not include [upload.bicep](../infra/upload.bicep). The upload template assumes an existing PostgreSQL server.

### Private-stack rollout

1. Provision the private endpoint and VNet-integrated app environment in staging using [private-database-network.bicep](../infra/private-database-network.bicep). Use a non-overlapping VNet range and a delegated app subnet of at least `/27`. Use the PostgreSQL server FQDN and confirm it resolves privately from the VNet. An Azure-managed Container Apps network requires a replacement environment and parallel app names. [Container Apps networking](https://learn.microsoft.com/azure/container-apps/networking)
2. From the private network, apply schema changes explicitly with `uv run python -m fin_docs_rag.adapters.db_release` and migration credentials in the process environment. For an existing database, create separate login roles `fin_docs_web`, `fin_docs_worker` and `fin_docs_migrator` through the database administrator. Apply [the grants and ownership transfer](../infra/postgres_runtime_roles.sql) as the current object owner with membership in the migration role. Then run releases as the migration role. Ensure the runtime logins lack owner membership and cannot create schema objects.
3. Configure each app with its own PostgreSQL login using [upload.bicep](../infra/upload.bicep). Register the new SPA redirect and configure the API to issue v2 access tokens in the same Entra external tenant. Grant the SPA the API's delegated permission. Set all four Entra values on the web app and verify user `oid` stays stable. Configure the API access token's email claim for account creation. Roll out the API and frontend together. [Entra External ID SPA and protected API](https://learn.microsoft.com/en-us/samples/azure-samples/ms-identity-ciam-javascript-tutorial/ms-identity-ciam-javascript-tutorial-2-call-api-angular/)
4. Verify staging with public Ask, sign-in for an existing owner, upload, processing, report chat, deletion and cleanup. Deny a different user, an ID token, a missing API scope, a wrong database hostname and migration attempts from either runtime role. Keep only one production worker consuming the production queue during the cutover.
5. After switching web traffic, set `PRODUCTION_WEB_APP` and `PRODUCTION_WORKER_APP` in the protected GitHub environment and adjust the app-scoped deploy identity. After both new runtimes pass checks, disable the PostgreSQL public endpoint, remove all superseded firewall rules including every rule with the `0.0.0.0` Azure-wide range, and revoke or rotate the old application admin credential. An incremental Bicep deployment leaves existing firewall rules in place, so remove them explicitly during this step. [PostgreSQL private endpoints](https://learn.microsoft.com/azure/postgresql/network/concepts-networking-private-link)

### Staging acceptance checks

Use synthetic uploads and the pinned public corpus. Complete these checks before the production cutover.

| Area | Verify in staging |
| --- | --- |
| Release and evaluation access | Confirm a feature build has no production identity. Verify the approved release path and environment-bound federation, reject an unapproved baseline before the credentialed job, and confirm the staging identity is denied access to production resources. [Deployment](#deployment) · [Staging evaluation](#staging-evaluation) |
| Public provenance and model behavior | Re-index the staging shelf from pinned PDFs. Verify the served sheet and citation provenance, including publisher, date and source version where available. Run the live suites against the staged model and review changed cases for scope, refusals and grounding. Use a baseline with compatible corpus metadata and golden labels. [Shelf ingestion](#shelf-ingestion) · [Live evaluation](#live-evaluation) |
| Private access and deletion | Sign in as an existing owner, refresh the session, sign out, and verify admin access with both admin and ordinary accounts. Upload, process and chat about a synthetic report. Delete it and verify access is revoked while cleanup is pending. Confirm the queue job completes and the PDF, report blobs, Search chunks and analysis rows are removed. [Private-stack rollout](#private-stack-rollout) · [Runtime boundaries](#runtime-boundaries) |
| Request and parser limits | Verify per-client limits through the deployed ingress, including the forwarded client address when `TRUST_AZURE_INGRESS=1`. Verify the Linux worker enforces subprocess resource limits and a failed parse leaves no indexed chunks. [Runtime boundaries](#runtime-boundaries) · [Upload parser](../src/fin_docs_rag/ingest/upload_pdf.py) |
| Diagnostics and expiry | Check stored traces, admin views and telemetry exports using synthetic report text. Confirm metadata remains available and report text stays out of private diagnostics. Verify scheduled expiry, historical cleanup and the backup window. [Private diagnostic retention](#private-diagnostic-retention) |

### Private diagnostic retention

Operational Ask and report-chat traces retain timing, outcomes, model usage and prompt versions. Private traces omit conversation text, rewrites and quotes. Stored usage may include the verified subject for per-user totals. Admin Ask history can filter by surface. The normal admin views show field states and job history. Raw model scorer output is limited to synthetic evaluation.

Keep PostgreSQL Ask metadata and operational telemetry for up to 30 days. The web app prunes the PostgreSQL traces while it runs, and the admin UI samples the latest 100. For scale-to-zero periods, schedule `uv run python -m fin_docs_rag.adapters.db_release --prune` daily from the private network using the web database role. Verify Log Analytics and Application Insights retention, including individual tables and diagnostic exports. Configure the database recovery window for seven days and review storage soft-delete, copied reports, eval exports and any independent backups against the approved policy. Keep analysis content for active reports. Document cleanup removes derived content on deletion.

After the new web and worker revisions are verified, run `uv run python -m fin_docs_rag.adapters.db_release --retention` as the migration role in the approved environment. It expires old Ask traces, strips content from retained private Ask traces, clears historical scorer copies and evidence identifiers, and queues existing tombstones for cleanup. Verify with synthetic markers in staging first. Account separately for copies in cloud telemetry, exports and backups. If restoring a backup, reapply deletion and retention before opening it to traffic.

### Private-stack retirement

Keep the current private stack in service until a cutover is approved. Before retiring it, agree which users need notice, what data must be retained, and the rollback window. Preserve only authorized data for that window and verify a restore if the data is needed.

1. Populate the Free Search shelf from the pinned public corpus and validate the sheet, public Ask citations and readiness against it.
2. Disable new private uploads and drain or explicitly cancel queued processing and cleanup. Record outstanding jobs and authorized data disposition before removing any credentials.
3. Switch the public web app to Free Search and remove the private database and queue settings. Verify public sheet, Ask and readiness through the live ingress. Update the production deploy workflow to target only the public web app and remove obsolete staging or deployment grants.
4. After the agreed rollback period, remove the unused worker, Basic Search, PostgreSQL and Service Bus resources, and revoke their credentials. Expire authorized retained copies under the retention decision.

## Live evaluation

| Goal | Entry point | Prerequisites and effects |
| --- | --- | --- |
| Verify behavior locally | `uv run pytest tests/eval` | Uses fakes for Azure dependencies. |
| Smoke-test public Ask against the existing shelf | `uv run eval-run` with `EVAL_SHELF_INDEX` unset | Reads `chunks` and the existing `sheet.json`, calls Azure OpenAI, and records an eval run in PostgreSQL if `POSTGRES_HOST` is configured. |
| Check shelf extraction | `uv run eval-sheet` | Reads local corpus PDFs and calls Azure OpenAI. Writes evaluation output without publishing a sheet. |
| Check report chat against staging Search and the staged model | `uv run eval-report-chat` | Requires a clean checkout and `REPORT_CHAT_EVAL_INDEX` on staging Search. The runner writes synthetic target and decoy chunks under unique document IDs and removes them after running the cases. It logs to MLflow and to PostgreSQL when configured. |
| Run the standard live suites in GitHub | Dispatch `live-eval` on `main` with an empty `baseline_ref` | Runs public Ask, upload and report chat with staging credentials and staging indexes. |
| Compare two revisions on a frozen corpus | Dispatch `live-eval` on `main` with `baseline_ref` | Runs all four suites. A separate job resolves the baseline to a commit on the candidate's first-parent release history before the credentialed job starts. |

The upload and report-chat suites write and delete fixtures in their dedicated Search indexes. Keep the operational `chunks` index for application traffic and the shelf-only smoke test. Both manual workflow modes are defined in [eval.yml](../.github/workflows/eval.yml).

### Staging evaluation

1. Configure the GitHub `staging-evaluation` environment for `main` only. Put the `STAGING_AZURE_*` secrets and any optional `STAGING_POSTGRES_*` secrets in that environment. Use credentials that can reach only staging resources. Remove obsolete repository-level eval secrets after checking other consumers, since older workflow refs may still use them. The Bicep templates provision services and app infrastructure. Check index names on the configured Search endpoint separately.
2. Verify that the following indexes already exist on that endpoint and use the [application schema](../src/fin_docs_rag/adapters/search.py).

   | Actions variable | Required value |
   | --- | --- |
   | `EVAL_SNAPSHOT` | Identifier for the frozen staging corpus. |
   | `EVAL_SHELF_INDEX` | Populated `eval-shelf-*` index containing the public corpus. Keep it and the staging `sheet.json` fixed across both runs. |
   | `UPLOAD_EVAL_INDEX` | Dedicated `eval-upload-*` index for temporary fixtures. |
   | `REPORT_CHAT_EVAL_INDEX` | Dedicated `eval-report-chat-*` index for temporary fixtures. |

3. If any index is missing and provisioning is out of scope, stop the staging run. For public Ask only, use the shelf smoke test above.
4. Choose a trusted baseline ref that already contains the staging runner and uses the same golden labels as the candidate. A same-ref comparison exercises the workflow and Azure dependencies. Use different refs to measure revision changes.
5. Dispatch `live-eval` on `main` with the verified `baseline_ref`. The two checkouts run in sequence and share downloaded corpus files.

The `staging-evaluation` artifact contains both runs and `comparison.json` with case changes, quality and usage metrics. The comparator checks the snapshot ID, retrievable public index contents, corpus metadata, staged sheet and served model versions. The frozen index also contains embeddings, which Search does not return. Quality changes are advisory. A suite that cannot finish or clean up its fixtures fails the workflow.
