# Handoff

Updated: 2026-12-03

`docs/prep-board/proposal.md` is what to build. `implementation.md` is the stage procedure and how to run it on this machine. `open-questions.md` is what is not decided. Numbered docs describe what is running. Do not edit them to match the plan. Update a numbered doc only when a change makes one of its sentences false. Update Now only when the running image or the live behavior changes.

Do not start a stage until the human names it. Finish that stage and stop. Do not push this branch to `main`. A push to `main` deploys unless the commit message contains `[skip ci]`. Mockups in `docs/prep-board/` are not in git.

## Now

Live app: `https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io`

Image: `ghcr.io/eelitt/fin-docs-rag-api:ada3bcbab30cd1593e72f1b0f8827b5ca2a5b569`

The live app does not use the upload queue or the database. A live upload stays `uploaded`.

Postgres `psql-fin-docs-rag` in `rg-fin-docs-rag` already exists. Database `fin_docs_rag`, admin `finadmin`. The password is not in the repo. Do not create a second server. Basic search, Service Bus, and the worker app are not created. `infra/upload.bicep` is not wired into `main.bicep` and is not deployed.

## Stage

Branch `feature/agentic-document-process`. S0–S10.3 are in the working tree and are not committed. Do not repeat a finished stage.

Next is S11, and only after the human asks to deploy and to spend model tokens.

The migration is applied on `fin_docs_rag`. Firewall rule `s10-3-dev` allows `88.148.223.158`. The live app is unchanged.

Pytest on 2026-12-03: 153 passed, 2 skipped without `POSTGRES_HOST` and `AZURE_SEARCH_API_KEY`. The Postgres claim test passed against `psql-fin-docs-rag`.
