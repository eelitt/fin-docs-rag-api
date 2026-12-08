# Before main

Updated: 2026-12-08

Do this before pushing `feature/agentic-document-process` to `main`. This file is the gate. It is not a license to deploy.

A push to `main` runs `.github/workflows/deploy.yml`. That workflow builds `ghcr.io/<repo>:<sha>` and updates `ca-fin-docs-rag` only. A commit message that contains `[skip ci]` skips the workflow. The push does not update the worker and does not deploy `infra/upload.bicep`.

Do not push until the human asks.

Set `ENTRA_CLIENT_ID` to `152e645e-9c1b-4240-a4db-a3f04dedaa85` and `ENTRA_AUTHORITY` to `https://findocsrag.ciamlogin.com/e25aeb93-3d5c-488f-8d7e-71590f1be894` on `ca-fin-docs-rag` with the image swap. The branch image returns no user when either is unset, and it does not read `x-subject`. The live image `778927cc5eba48c3643f8f72c13f6da67a864736` still accepts `x-subject`. Do not set the variables on the worker. Do not turn on Container Apps authentication. SMS stays off.

The worker is still `ghcr.io/eelitt/fin-docs-rag-api:e3efde8f3220d0f5ea7cc9dbaf020669d00be696`, set with `az containerapp update`. `.github/workflows/worker-image.yml` builds an image on this branch and then fails Azure login, so a push does not switch the worker. If the worker must match the website commit, set that image with `az containerapp update`. Do not deploy `infra/upload.bicep` again.

`live-eval` run https://github.com/eelitt/fin-docs-rag-api/actions/runs/47091004833 failed before a model call because `AZURE_OPENAI_ENDPOINT` is not a repository secret. No MLflow run was stored. This branch changes prompts, and a prompt change is not done until one shelf run and one upload run are stored. Add the missing secret, dispatch once, and leave a red run stored. Do not dispatch again to turn it green.

Leave document `71e14451-3345-4393-90a4-8978521fc8c5` on subject `s11-live`. That upload reached `completed`.

After the new website image is live, the human checks that the account email is shown and that Sign out returns to the public board.
