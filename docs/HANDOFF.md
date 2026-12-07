# Handoff

Updated: 2026-12-07

`docs/prep-board/proposal.md` is what to build. `implementation.md` is the stage procedure and how to run it on this machine. `open-questions.md` is what is not decided. Numbered docs describe what is running. Do not edit them to match the plan. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes.

Do not start a stage until the human names it. Finish that stage and stop. Do not push this branch to `main`. A push to `main` deploys unless the commit message contains `[skip ci]`. Mockups in `docs/prep-board/` are not in git.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Image: `ghcr.io/eelitt/fin-docs-rag-api:778927cc5eba48c3643f8f72c13f6da67a864736`

The live app uses Basic search `srch-fin-docs-rag-basic`, Postgres `psql-fin-docs-rag`, and Service Bus `sb-fin-docs-rag`. The worker is `ca-fin-docs-rag-worker`, minimum replicas 0, image `ghcr.io/eelitt/fin-docs-rag-api:e2cfa030a4b411a2c45870a3790dbb606bc07191`. The Free search service `srch-fin-docs-rag` is still there for the return. `infra/upload.bicep` is not wired into `main.bicep`.

Before 24 December 2026, delete `srch-fin-docs-rag-basic`, `psql-fin-docs-rag`, and `sb-fin-docs-rag`, point `ca-fin-docs-rag` back at the Free search service, and re-ingest the shelf. Private uploads end with that removal. Retail USD, Sweden Central: Basic search is about $74 a month. Postgres Standard_B1ms is $0.0199 an hour (about $15 a month) plus 32 GB at $0.1369 a GB-month (about $4). Service Bus Basic is $0.05 per million operations and has no monthly base fee. The same list is the comment at the top of `infra/upload.bicep`.

## Stage

Branch `feature/agentic-document-process`. S12 is on the worker. The website image is still `778927cc5eba48c3643f8f72c13f6da67a864736` and still accepts `x-subject`. A new image is required before the live login check, and that deploy waits until the human asks. Do not deploy `infra/upload.bicep` again. Do not push `main`. The admin evaluation page is in this tree and is not deployed. The admin subject is `ecec6852-0b39-4626-81ec-eaa7e89d8e72`, the Entra object id of `flrepds@gmail.com`. The live image is unchanged.

External ID tenant `findocsrag` is in `rg-fin-docs-rag`. Tenant id `e25aeb93-3d5c-488f-8d7e-71590f1be894`. Domain `findocsrag.onmicrosoft.com`. The sign-up flow is email and password, linked to app `152e645e-9c1b-4240-a4db-a3f04dedaa85`. SMS is off. The SPA redirect is `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io/`. Do not turn on Container Apps authentication. When the human asks to deploy, set `ENTRA_CLIENT_ID` to `152e645e-9c1b-4240-a4db-a3f04dedaa85` and `ENTRA_AUTHORITY` to `https://findocsrag.ciamlogin.com/e25aeb93-3d5c-488f-8d7e-71590f1be894` on `ca-fin-docs-rag` only. Do not set them on the worker. The document owned by `s11-live` stays on that subject.

S11 deployed `infra/upload.bicep` with that image. `main` was not pushed.

The shelf was re-ingested onto Basic: 403 chunks. The workflow `AZURE_SEARCH_ENDPOINT` and `AZURE_SEARCH_API_KEY` secrets point at `srch-fin-docs-rag-basic`.

`live-eval` was dispatched once on `778927cc5eba48c3643f8f72c13f6da67a864736`: https://github.com/eelitt/fin-docs-rag-api/actions/runs/47091004833. `eval-run` and `eval-upload` both failed before a model call because `AZURE_OPENAI_ENDPOINT` is not a repository secret. No MLflow run was stored. It was not dispatched again.

One PDF posted to the deployed API with `x-subject: s11-live` returned `queued` and then reached `completed`. Document `71e14451-3345-4393-90a4-8978521fc8c5`.

Pytest on 2026-12-03: 185 passed, 3 skipped without `POSTGRES_HOST` and `AZURE_SEARCH_API_KEY`.
