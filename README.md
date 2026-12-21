# Financial Documents AI — Azure RAG & LLMOps

Compare Finnish fund key information documents (KIDs) on the public board or sign in to analyse a public or synthetic PDF. Answers cite the stored facts or passages from the selected documents. The application can abstain when evidence is missing and refuses investment advice.

[Live demo](https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io/) · [Product and API](docs/02-product.md) · [Local setup](docs/03-architecture.md#running-locally) · [Agent guide](AGENTS.md)

These docs describe the checkout. See the [operations handoff](docs/HANDOFF.md) for the dated deployment snapshot and planned changes to upload availability.

This independent engineering project provides no investment advice and has no affiliation with a financial institution.

## Quick checks

Use Python 3.12 with uv and Node.js 22 as in CI and Docker. Run from the repository root. The download script fetches public PDFs for corpus tests. Skip that command if the files from [the manifest](sources/manifest.json) are already in `data/pdfs/`.

```sh
uv sync --frozen
uv run python scripts/download_sources.py
uv run pytest --ignore=tests/integration
node --test frontend/board.test.js frontend/report.test.js
```

These checks need no Azure account. The [web app](docs/03-architecture.md#running-locally) uses configured Azure services even on localhost.

## From PDF to report

1. Sign in and choose **Upload PDF** or drop one public or synthetic PDF onto the processing board. The file limit is 15 MB.
2. Follow the document in **Board** or **List** view. Use **Failed** to find stopped jobs. Open **Details** for processing history and any available recovery action. A failure during AI analysis alone does not mean the PDF is unreadable.
3. Choose **Open report** on a completed card or **Open full report** in the details panel. Review key figures, costs, performance scenarios and product details. Select a figure or expand a row to inspect saved source references and copy the value.
4. Ask about the open report. Choose **Ask about this** to prepare a question, or type one and press **Send**. Answers cite the stored report or the document PDF. On smaller screens, switch between **Report** and **Ask**. Hiding chat keeps the conversation. Leaving the report or receiving a newer report clears it.

See the [product guide](docs/02-product.md#processing-board) for recovery, source information and report navigation, and the [report chat guide](docs/report-questions.md) for request handling and test scenarios.

## Architecture

FastAPI serves the React build and handles questions. A separate worker processes queued uploads. Both use the same Docker image. PostgreSQL holds job and document records. Blob Storage holds PDF files, the public fact sheet and uploaded document reports.

```mermaid
flowchart TB
    %% User-facing entry points
    U["Users"]
    subgraph APP["Azure Container Apps — same container image, separate workloads"]
        WEB["Web application<br/>FastAPI + React"]
        WORKER["Background worker<br/>PDF processing"]
    end

    U -->|"Browser / HTTPS"| WEB

    %% Identity and application data
    IDP["Microsoft Entra External ID"]
    DB[("Azure Database for PostgreSQL<br/>Users · documents · jobs")]
    BLOB[("Azure Blob Storage<br/>Public shelf + uploaded PDFs")]
    BUS[["Azure Service Bus<br/>Upload-job messages"]]

    WEB <-->|"Sign-in flow"| IDP
    WEB <-->|"Application records"| DB
    WEB -->|"Store uploaded PDF"| BLOB
    WEB -->|"Publish job ID"| BUS

    BUS -->|"Consume job"| WORKER
    WORKER <-->|"Read source PDF"| BLOB
    WORKER <-->|"Update job status"| DB

    %% AI and retrieval services
    AOAI["Azure OpenAI<br/>Embeddings · routing · grading · answers"]
    SEARCH[("Azure AI Search<br/>Hybrid keyword + vector index")]

    WORKER -->|"Generate document embeddings"| AOAI
    WORKER -->|"Index document chunks"| SEARCH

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

## How answers are grounded

- **Public board.** Reading the fact sheet and comparing ongoing costs use stored values. A single-turn `POST /ask` first calls the router. Eligible lookups and comparisons use the sheet. Other factual questions use hybrid search, evidence grading and citation checks.
- **Report chat.** A direct lookup can use a stated report cell. Follow-ups can trigger a rewrite. PDF retrieval stays within the signed-in owner's selected document. The browser keeps the thread for the open report version.
- **Evaluation.** Pytest exercises public questions, uploads, report chat and shelf extraction with fakes. The manual Azure workflow can compare two revisions on staging and record results in MLflow. [Staging evaluation](docs/03-architecture.md#staging-evaluation)

<details>
<summary>Example MLflow run from a previous evaluation</summary>

<img width="1873" height="900" alt="mlflowrun" src="https://github.com/user-attachments/assets/5d03e9cf-2491-4304-8fe4-6b64e2323ae1" />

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
