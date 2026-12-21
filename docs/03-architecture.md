# Runtime and operations

[Product and API](02-product.md) · [AI pipeline](06-ai-architecture.md) · [Code map](07-code-architecture.md) · [Deployment snapshot](HANDOFF.md)

## Running locally

Complete the [dependency setup](../README.md#quick-checks). The server reads an existing `sheet.json` from Blob Storage and queries the Azure AI Search index `chunks`. Starting the server does not ingest the shelf or start the worker.

Set the following in an untracked root `.env` or the process environment. Exported variables take precedence. See [config.py](../src/fin_docs_rag/config.py) for parsing and [composition.py](../src/fin_docs_rag/composition.py) for conditional requirements.

| Capability | Settings |
| --- | --- |
| Public web app | `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_CHAT_DEPLOYMENT`, `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`, `AZURE_SEARCH_ENDPOINT`, `AZURE_STORAGE_ACCOUNT`, `AZURE_STORAGE_CONTAINER` |
| Azure access | Missing `AZURE_OPENAI_API_KEY`, `AZURE_SEARCH_API_KEY` or `AZURE_STORAGE_KEY` selects Azure identity for the respective service. Use an authorized identity such as an Azure CLI login. |
| Account and job stores | Setting `POSTGRES_HOST` also requires `POSTGRES_DATABASE`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `AZURE_SERVICEBUS_NAMESPACE` and `AZURE_SERVICEBUS_QUEUE`. Service Bus uses identity. |
| Upload storage | Set `AZURE_STORAGE_UPLOADS_CONTAINER` for a separate container. Otherwise the app uses the shelf container. |
| Web sign-in | Configure the stores above, `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY`. Register `http://localhost:8000/` as a redirect. The worker does not need Entra sign-in settings. |
| Telemetry | `APPLICATIONINSIGHTS_CONNECTION_STRING` enables export. |

```sh
npm ci --prefix frontend
npm run build --prefix frontend
uv run uvicorn fin_docs_rag.http.serve:app --host localhost --port 8000
```

Open [localhost](http://localhost:8000/). Rebuild after UI changes and restart this server after Python changes. On Windows, if a local CA bundle is needed, use an absolute path for both `REQUESTS_CA_BUNDLE` and `SSL_CERT_FILE`. Child processes can have different working directories.

## Runtime boundaries

- **Public reads.** `GET /sheet` reads the blob. `GET /compare` takes `isin_a` and `isin_b` and computes the ongoing-cost comparison. Neither calls a model.
- **Questions.** [The request envelope](02-product.md#request-envelope) controls the scope of `POST /ask`. The app loads the sheet even for owned-only requests. The pipeline skips sheet answers for those scopes. [Report chat](report-questions.md) uses the shelf to detect references to other funds.
- **Uploads.** `POST /upload` validates the PDF, writes the blob, creates records and queues a job ID. The web identity needs upload writes. The worker reads PDFs, writes search chunks and saves reports. PostgreSQL tracks ownership, jobs, events and report versions. See [the processing board](02-product.md#processing-board) for retry and re-analysis.
- **Worker.** `uv run python -m fin_docs_rag.worker_process` settles dead letters and attempts one delivery. It can modify live records and consume queued work. The web server alone leaves jobs queued.
- **Limits.** Public and scoped asks share a process-local bucket. Report chat has a separate bucket. Each allows 20 accepted requests per 10 minutes across users. Replicas have independent counters. A shared budget or per-user limit would need additional coordination.
- **Local tools.** [The MCP server](../src/fin_docs_rag/mcp_server.py) exposes retrieval and comparison over stdio.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| API responds but the board fails | `GET /health` checks the process. `GET /ready` reads the sheet, pings Search and checks configured PostgreSQL. It does not exercise the model or queue. |
| Old UI or missing evaluation data | Rebuild the frontend. Check `/openapi.json` for `/eval/failures` and restart stale servers. Detailed history needs the event schema and a worker recording attempts. Older attempts cannot be reconstructed. |
| Sign-in works but uploads stall | Check queue permissions, worker image and delivery history. Inspect the failed stage before replacing a PDF. |

## Shelf ingestion

The [download script](../scripts/download_sources.py) populates ignored local files from the [manifest](../sources/manifest.json). The following commands write to configured Azure resources. Check the target account and index first.

| Command | Effect |
| --- | --- |
| `uv run ingest index` | Upload PDFs, replace search chunks per document, run chat extraction with Python overrides and write the sheet. A failure before sheet publication can still leave changed blobs and chunks. |
| `uv run ingest search` | Embed local chunks and replace them in Search. Leaves PDFs and sheet in storage untouched. |
| `uv run ingest sheet` | Recompute ongoing charge, risk indicator and holding period from local KIDs against the existing sheet, without model calls. Use after a full rebuild to enforce coverage. |

## Deployment

Before promoting grounding version 1, run the staging live suites and verify a freshly indexed public shelf. Full `ingest index` publishes the grounding version with the completed sheet. The grammar-only `ingest sheet` preserves the prior version. Lookups through `/ask` use PDF search until a current sheet is available. Release the web and worker images together. Previously saved private reports become eligible for direct chat answers after re-analysis.


| Workflow | Trigger and effect |
| --- | --- |
| [Tests](../.github/workflows/tests.yml) | Push and pull request. Downloads sources, runs pytest and scans dependencies and the built image. Run Node tests separately. |
| [Live evaluation](../.github/workflows/eval.yml) | Manual. With an empty baseline ref, runs public Ask, upload and report chat with MLflow tracking. Providing `baseline_ref` runs the [staging comparison](#staging-evaluation) with shelf extraction included. These runs consume Azure resources. |
| [Deploy](../.github/workflows/deploy.yml) | Push to `main`. Publishes the SHA-tagged image to GHCR, updates the worker first and then the website. A missing worker stops the website update. Tests and live evaluation are separate workflows. |

### Staging evaluation

Configure a GitHub repository environment with the staging Azure OpenAI, Search and Storage settings used by the workflow. Set `EVAL_SNAPSHOT` to the identifier of the frozen staging corpus. Set `EVAL_SHELF_INDEX` to its `eval-shelf-*` index and keep that index and the staging `sheet.json` fixed during the run. Set `UPLOAD_EVAL_INDEX` and `REPORT_CHAT_EVAL_INDEX` to pre-existing `eval-upload-*` and `eval-report-chat-*` indexes with the application schema. The standard manual upload and report-chat runs also require their dedicated index variables.

Dispatch `live-eval` from the candidate ref, select the configured `staging_environment`, and set `baseline_ref` to a trusted ref that already supports staging evaluation and uses the same golden labels. The two checkouts run in sequence and share downloaded corpus files. The comparison checks the snapshot ID, retrievable public-index contents, corpus metadata, staged sheet and served model versions. Embeddings are part of the frozen index and are not retrievable through Search. The `staging-evaluation` artifact contains both runs and `comparison.json` with case changes and quality and usage metrics. Quality changes are advisory. A suite that cannot finish or clean up its fixtures fails the workflow.
| [Worker image](../.github/workflows/worker-image.yml) | Manual or matching paths on `feature/agentic-document-process`. Check this workflow when the deployed images differ. |

[Dockerfile](../Dockerfile) builds the React bundle and packages it with Python and the runtime prompts. Deployment updates images on existing apps. It does not provision infrastructure, migrate PostgreSQL or set Entra configuration. [main.bicep](../infra/main.bicep) does not include [upload.bicep](../infra/upload.bicep). The upload template assumes an existing PostgreSQL server.
