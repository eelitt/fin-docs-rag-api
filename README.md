# Financial Documents AI — Azure RAG & LLMOps

![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![React 19](https://img.shields.io/badge/React-19-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![Azure OpenAI](https://img.shields.io/badge/Azure_OpenAI-0078D4?style=flat-square)
![Azure AI Search](https://img.shields.io/badge/Azure_AI_Search-0078D4?style=flat-square)

![Azure Container Apps](https://img.shields.io/badge/Azure_Container_Apps-0078D4?style=flat-square)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?style=flat-square&logo=mlflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=flat-square&logo=docker&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

Compare costs, risk indicators and holding periods across Finnish fund documents. Ask a question and inspect the source passages behind the answer. The public board is open without an account.

**[Try the live demo](https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io/)** · [Architecture](#architecture) · [Product and API](docs/02-product.md) · [Local setup](docs/03-architecture.md#running-locally)

![Azure architecture showing public questions, signed-in PDF uploads and staging evaluation](docs/architecture-overview.png)

## What it does

- **Compare funds.** A verified fact sheet powers comparisons, and Python computes differences from the stored values.
- **Ask with evidence.** Azure AI Search combines keyword and vector retrieval. The pipeline grades evidence, verifies citations and abstains when it cannot support an answer.
- **Analyse PDFs.** Sign in to upload a public or synthetic PDF, follow its progress through a background queue and chat with the completed report. Retrieval stays within the selected document in report chat.
- **Measure regressions.** Golden test cases cover public Ask, uploads, report chat and extraction. Staging evaluation compares revisions on a frozen corpus and tracks quality, latency, tokens and cost.

## Quick checks

Use Python 3.12 with uv and Node.js 22. CI uses Python 3.12, and Docker builds the frontend with Node.js 22. Run from the repository root. The download script fetches public PDFs for corpus tests. Skip that command if the files from [the manifest](sources/manifest.json) are already in `data/pdfs/`.

```sh
uv sync --frozen
uv run python scripts/download_sources.py
uv run pytest --ignore=tests/integration
node --test frontend/board.test.js frontend/report.test.js
```

These checks need no Azure account. For frontend changes, also run `npm ci --prefix frontend` on a fresh checkout and `npm run build --prefix frontend` to check the production bundle. The [web app](docs/03-architecture.md#running-locally) uses configured Azure services even on localhost.

## From PDF to report

1. Sign in and choose **Upload PDF** or drop one public or synthetic PDF onto the processing board. The limit is 15 MB per file and 20 retained PDFs per user.
2. Follow the document in **Board** or **List** view. Use **Failed** to find stopped jobs. Open **Details** for processing history and any available recovery action. A failure during AI analysis alone does not mean the PDF is unreadable.
3. Choose **Open report** on a completed card or **Open full report** in the details panel. Review key figures, costs, performance scenarios and product details. Select a figure or expand a row to inspect saved source references and copy the value.
4. Ask about the open report. Choose **Ask about this** to prepare a question, or type one and press **Send**. Answers cite the stored report or the document PDF. On smaller screens, switch between **Report** and **Ask**. Hiding chat keeps the conversation. Leaving the report or receiving a newer report clears it.

See the [product guide](docs/02-product.md#processing-board) for recovery, source information and report navigation, and the [report chat guide](docs/report-questions.md) for request handling and test scenarios.

## Architecture

FastAPI serves the React build and handles questions on the public shelf. With sign-in and upload services configured, Service Bus queues uploads for a separate worker. The web app and worker are built from the same Dockerfile. PostgreSQL holds job and document records. Blob Storage holds PDF files, the public fact sheet and uploaded document reports.

See the [operations handoff](docs/HANDOFF.md) for the dated deployment snapshot and planned changes to upload availability.

<details>
<summary>Detailed architecture diagram</summary>

```mermaid
flowchart TB
    %% User-facing entry points
    U["Users"]
    subgraph APP["Azure Container Apps — separate web and worker workloads"]
        WEB["Web application<br/>FastAPI + React"]
        WORKER["Background worker<br/>PDF processing"]
    end

    U -->|"Browser / HTTPS"| WEB

    %% Identity and application data
    IDP["Microsoft Entra External ID"]
    DB[("Azure Database for PostgreSQL<br/>Users · documents · jobs")]
    BLOB[("Azure Blob Storage<br/>Public shelf · uploaded PDFs · reports")]
    BUS[["Azure Service Bus<br/>Upload-job messages"]]

    WEB <-->|"Sign-in flow"| IDP
    WEB <-->|"Application records"| DB
    WEB <-->|"Read sheet and reports / store uploaded PDFs"| BLOB
    WEB -->|"Publish job ID"| BUS

    BUS -->|"Consume job"| WORKER
    WORKER <-->|"Read uploaded PDFs / save reports"| BLOB
    WORKER <-->|"Update job status"| DB

    %% AI and retrieval services
    AOAI["Azure OpenAI<br/>Embeddings · routing · grading · answers"]
    SEARCH[("Azure AI Search<br/>Hybrid keyword + vector index")]

    WORKER -->|"Document embeddings / analysis"| AOAI
    WORKER <-->|"Index chunks / search document evidence"| SEARCH

    WEB -->|"Query embedding / LLM tasks"| AOAI
    WEB <-->|"Hybrid retrieval"| SEARCH

    %% Engineering / delivery plane
    subgraph DELIVERY["Engineering and delivery"]
        GH["GitHub repository"]
        ACTIONS["GitHub Actions<br/>CI / evaluation / deployment"]
        GHCR["GitHub Container Registry"]
        BICEP["Azure Bicep<br/>Infrastructure as Code"]
        MLFLOW["MLflow<br/>Evaluation experiment tracking"]
    end

    GH --> ACTIONS
    ACTIONS -->|"Build and publish image"| GHCR
    ACTIONS -->|"Deploy image to both apps"| APP
    BICEP -.->|"Provision / configure Azure resources"| APP
    ACTIONS -.->|"Run evaluation / regression checks"| MLFLOW

    classDef app fill:#e8f1ff,stroke:#316ac5,color:#17365d
    classDef data fill:#eaf7ef,stroke:#34865a,color:#17452b
    classDef ai fill:#f4edff,stroke:#8055b5,color:#38205c
    classDef ops fill:#fff4df,stroke:#b47b22,color:#5a3b0b
    class WEB,WORKER app
    class DB,BLOB,BUS,SEARCH data
    class AOAI,IDP ai
    class GH,ACTIONS,GHCR,BICEP,MLFLOW ops
```

</details>

## How answers are grounded

- **Public board.** Reading the fact sheet and comparing ongoing costs use stored values. A single-turn `POST /ask` first calls the router. Eligible lookups and comparisons use the sheet when it has the current grounding version. Other factual questions use hybrid search, evidence grading and citation checks.
- **Report chat.** A direct lookup can use a cited, stated cell from a report with the current grounding version. Follow-ups can trigger a rewrite. PDF retrieval stays within the signed-in owner's selected document. The browser keeps the thread for the open report version.

## Evaluation

Pytest exercises public questions, uploads, report chat and shelf extraction with fakes. The manual `live-eval` workflow runs public Ask, upload and report chat suites and records results in MLflow. Staging comparison adds shelf extraction, runs both revisions against a frozen corpus and publishes case changes and metrics in `comparison.json`. [Live evaluation](docs/03-architecture.md#live-evaluation)

<details>
<summary>Example MLflow run from a previous evaluation</summary>

<img width="1873" height="900" alt="MLflow dashboard showing evaluation metrics from a previous run" src="https://github.com/user-attachments/assets/5d03e9cf-2491-4304-8fe4-6b64e2323ae1" />

</details>

## Documentation

| Task | Start here |
| --- | --- |
| Make or verify a code change | [Required coding principles](AGENTS.md#required-coding-principles) |
| Understand request bodies, responses or board recovery | [Product and API](docs/02-product.md) |
| Configure the app, ingest the shelf or understand deployment | [Runtime and operations](docs/03-architecture.md) |
| Change routing, chunking, grounding or scoring | [AI pipeline](docs/06-ai-architecture.md) |
| Locate modules and related tests | [Code map](docs/07-code-architecture.md) |
| Debug chat, version conflicts or conversation state | [Report chat](docs/report-questions.md) |

This independent engineering project provides no investment advice and has no affiliation with a financial institution.
