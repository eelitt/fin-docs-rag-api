# fin-docs-rag

A research aid over a fixed shelf of public Finnish fund documents. It stores a cited fact sheet, and a follow-up either cites a passage or refuses.

This is not investment advice, and it is not a product of any bank or fund company.

**Demo:** [ca-fin-docs-rag](https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io)

## What it does

- **Fact sheet.** One row per fund: product, risk indicator, recommended holding period, and entry, exit, and ongoing cost. Each stated cell keeps the quote it came from. Opening the sheet does not call a model.
- **Comparison.** Two funds become one Python sentence: both figures, both holding periods, and the difference. The sentence does not rank the funds.
- **Follow-up.** One router call. A sheet fact is read back from the stored row. Anything else is hybrid search, a grade, then an answer. A request for a recommendation stops before search. A fact the documents do not support comes back as an abstention.

## What is solid

- Python reads the ongoing cost, the risk indicator, and the holding period from the KID text. Those three cells are not model output.
- A generated answer is kept only when every quote is a substring of a chunk from that turn and every figure matches the number printed in the quote. A failed check is thrown away.
- `eval/golden.json` has 29 questions, labeled `sheet`, `retrieve`, or `refuse`. A live run scores routing, retrieval, grading, and answering separately. Pull-request CI runs the file on fakes. The manual live run is an MLflow experiment.
- Latest live run, 2026-11-29: routing 28/29, retrieval 10/10, grading 9/9, answering 26/29. Hit rate at 8 is 1.0.
- Each accepted `POST /ask` records latency, tokens, cost, and chunk ids. The question is not stored.
- The web identity can read the index and call the model. It cannot write the corpus. Ingest uses a separate identity.

## Stack

| | |
| --- | --- |
| API | Python 3.12, FastAPI |
| Page | React 19, Vite. Static files, served by the same process |
| Documents | PyMuPDF, KID heading chunks, tiktoken |
| Retrieval | Azure AI Search, hybrid keyword and vector. Embeddings: `text-embedding-3-small` |
| Model | Azure OpenAI `gpt-4.1-mini` for the router, the grader, the answer, and the ingest extract |
| Host | Azure Container Apps. Image on GHCR. Bicep in `infra/` |
| Checks | pytest on fakes. Golden file above. MLflow for the live run |
| Tools | Local MCP, `retrieve` and `compare_sentence`. Not on the public URL |

## Corpus

Twelve public PRIIPs key information documents for Finnish funds, plus one quarterly review. Titles, publishers, and source URLs are in `sources/manifest.json`. The PDFs stay out of git.

## Run locally

Install [uv](https://docs.astral.sh/uv/) and Node.js. Put Azure settings in an untracked `.env`. The app reads the sheet and the index already in that account.

```
npm ci --prefix frontend
npm run build --prefix frontend
uv run uvicorn fin_docs_rag.http.serve:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000`. The page sends `caller: demo`.

`uv run python scripts/download_sources.py` downloads the PDFs. `uv run ingest search` embeds and uploads chunks. `uv run ingest sheet` rewrites ongoing cost, risk indicator, and holding period from the local KIDs and does not call a model. `uv run ingest index` also calls the model to rebuild the sheet; run `ingest sheet` after it.

## Deploy

A push to `main` runs `.github/workflows/deploy.yml`, builds `ghcr.io/eelitt/fin-docs-rag-api:<sha>`, and updates `ca-fin-docs-rag`. A commit message that contains `[skip ci]` skips that. There is no Azure Container Registry and no second host for the page.
