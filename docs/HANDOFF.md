# Handoff

Updated: 2026-12-03

`docs/prep-board/proposal.md` is what to build. `implementation.md` is the stage procedure and how to run it on this machine. `open-questions.md` is what is not decided. Numbered docs describe what is running. Do not edit them to match the plan. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes.

Do not start a stage until the human names it. Finish that stage and stop. Do not push this branch to `main`. A push to `main` deploys unless the commit message contains `[skip ci]`. Mockups in `docs/prep-board/` are not in git.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Image: `ghcr.io/eelitt/fin-docs-rag-api:778927cc5eba48c3643f8f72c13f6da67a864736`

The live app uses Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker is `ca-fin-docs-rag-worker`, minimum replicas 0. The Free search service `srch-fin-docs-rag` is still there for the return. `infra/upload.bicep` is not wired into `main.bicep`.

Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point `ca-fin-docs-rag` back at the Free search service, and re-ingest the shelf. Private uploads end with that removal. Retail USD, Sweden Central: Basic search is about $74 a month. Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4). Service Bus Basic is $0.05 per million operations and has no monthly base fee. The same list is the comment at the top of `infra/upload.bicep`.

## Stage

Branch `feature/agentic-document-process`. S11 deployed `infra/upload.bicep` with that image. `main` was not pushed.

The shelf was re-ingested onto Basic: 403 chunks. The workflow `AZURE_SEARCH_ENDPOINT` and `AZURE_SEARCH_API_KEY` secrets point at `srch-fin-docs-rag-basic`.

`live-eval` was dispatched once on `778927cc5eba48c3643f8f72c13f6da67a864736`: https://github.com/eelitt/fin-docs-rag-api/actions/runs/47091004833. `eval-run` and `eval-upload` both failed before a model call because `AZURE_OPENAI_ENDPOINT` is not a repository secret. No MLflow run was stored. It was not dispatched again.

One PDF posted to the deployed API with `x-subject: s11-live` returned `queued` and then reached `completed`. Document `71e14451-3345-4393-90a4-8978521fc8c5`.

Pytest on 2026-12-03: 164 passed, 3 skipped without `POSTGRES_HOST` and `AZURE_SEARCH_API_KEY`.

S12 waits until the human names it.
