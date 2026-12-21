
# Financial Documents AI — Azure RAG & LLMOps

**An end-to-end financial document intelligence application built with Python, Azure OpenAI, Azure AI Search and MLflow.**

<img width="1536" height="1024" alt="FinDoc RAG Architecture   LLMOps Pipeline" src="https://github.com/user-attachments/assets/7504a2bd-862b-4ceb-ac30-10bceddb4c27" />

This project demonstrates the design, development and deployment of a cloud-based AI application for financial document intelligence.

It combines Retrieval-Augmented Generation (RAG), hybrid search, LLM orchestration and deterministic financial data extraction to deliver traceable, evidence-based answers over Finnish investment fund documentation.

The public fund board is accessible without an account. Signed-in users can upload public or synthetic PDF documents, follow processing, open a finished report and ask questions about that document. A separate worker container app processes uploaded documents asynchronously, while the application provides visibility into their processing status.

Beyond the RAG implementation, the project focuses on engineering reliable AI applications: automated evaluation, citation verification, experiment tracking, observability, CI/CD and secure cloud deployment.

**Live demo:** [Try the application](https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io/)

The redesigned processing board and report chat described below are available in this checkout. The live demo still runs the earlier interface.

**Disclaimer:** This is an independent engineering project using public financial documents. It is not investment advice or affiliated with any financial institution.

![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)
![Azure](https://img.shields.io/badge/Azure-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)
![Azure OpenAI](https://img.shields.io/badge/Azure_OpenAI-0078D4?style=for-the-badge&logo=openai&logoColor=white)
![Azure AI Search](https://img.shields.io/badge/Azure_AI_Search-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![MLflow](https://img.shields.io/badge/MLflow-0194E2?style=for-the-badge&logo=mlflow&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Azure Container Apps](https://img.shields.io/badge/Azure_Container_Apps-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)
![Bicep](https://img.shields.io/badge/Bicep-0078D4?style=for-the-badge&logo=microsoftazure&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)
![React](https://img.shields.io/badge/React-20232A?style=for-the-badge&logo=react&logoColor=61DAFB)
---

## From PDF to report

1. Sign in and choose **Upload PDF** or drop one public or synthetic PDF onto the processing board. The file limit is 15 MB.
2. Follow the document in **Board** or **List** view. Use **Failed** to find stopped jobs. Open **Details** for processing history and any available recovery action. A failure during AI analysis alone does not mean the PDF is unreadable.
3. Choose **Open report** on a completed card or **Open full report** in the details panel. Review key figures, costs, performance scenarios and product details. Select a figure or expand a row to inspect saved source references and copy the value.
4. Ask about the open report. Choose **Ask about this** to prepare a question, or type one and press **Send**. Answers cite the stored report or the document PDF. On smaller screens, switch between **Report** and **Ask**. Hiding chat keeps the conversation. Leaving the report or receiving a newer report clears it.

See the [product guide](docs/02-product.md#processing-board) for recovery, source information and report navigation, and the [report chat guide](docs/report-questions.md) for request handling and test scenarios.

## Report chat

A signed-in owner can ask multi-turn questions about one finished upload. The public question box on the fund board stays single-turn. The report conversation lives in the browser for the open report version. The server does not store the questions.

A clear question about one stated report field is answered from the stored quote, without search. Other questions search that document’s PDF, then grade the retrieved passages and check the citations. A follow-up is rewritten as a standalone question before the answer is generated. Each answer is marked as coming from the report or from the PDF.

The page refuses investment advice, declines a question about another fund or another owned document, and abstains when this report and this PDF do not state the fact. Chat is available only when a stored report exists.

```mermaid
flowchart TD
    A["Signed-in owner asks about an open report"] --> B["Check sign-in, ownership and report version"]
    B --> C["Rewrite a follow-up when earlier turns exist"]
    C --> D{"Clear lookup of one stated report field?"}
    D -->|"Yes"| E["Answer from the stored report quote"]
    D -->|"No"| F["Search this document PDF"]
    F --> G["Grade, answer and verify citations"]
    E --> H["Return the answer with its source"]
    G --> H

    classDef input fill:#e8f1ff,stroke:#316ac5,color:#17365d
    classDef retrieval fill:#eaf7ef,stroke:#34865a,color:#17452b
    classDef validate fill:#fff4df,stroke:#b47b22,color:#5a3b0b
    class A,B,H input
    class F retrieval
    class C,D,E,G validate
```

## Architecture

The application follows a cloud-native architecture built around Azure AI services.
The architecture consists of three main areas:

1. Document ingestion and indexing.
2. Application runtime and query processing.
3. Evaluation, LLMOps and cloud deployment.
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

The application uses two Azure Container Apps running the same container image:

Web application: Serves the FastAPI backend and React frontend, handles user requests and orchestrates query processing, including signed-in report chat.

Background worker: Processes uploaded documents asynchronously, including PDF parsing, chunking, embedding generation and indexing.

Azure Service Bus decouples document uploads from background processing, while Azure Blob Storage and Azure Database for PostgreSQL maintain uploaded files and application records.
   
Design Principles

The architecture follows several important principles:

1. Deterministic extraction where possible
Financial facts that can be extracted reliably should not depend unnecessarily on LLM-generated interpretations.

2. Grounded generation
Answers should be supported by retrieved source material rather than model knowledge alone.

3. Verifiable financial information
Citations and numerical-value validation help establish traceability between answers and source documents.

4. Explicit uncertainty
When evidence is insufficient, the system should be able to abstain rather than fabricate an answer.

5. Separation of responsibilities
Ingestion, query processing, evaluation and deployment have distinct responsibilities.

6. Least-privilege access
Runtime and ingestion identities have separate permissions based on their responsibilities.

### Azure infrastructure

| Component | Technology | Responsibility |
|---|---|---|
| Application API | FastAPI | Application endpoints, the page, and orchestration |
| Worker | Azure Container Apps | One upload job at a time, minimum replicas 0 |
| LLM services | Azure OpenAI | Routing, grading, answering and extraction |
| Vector database | Azure AI Search | Hybrid keyword and vector retrieval |
| Embeddings | text-embedding-3-small | Document and query embeddings |
| Documents | Azure Blob Storage | Shelf PDFs and uploaded PDFs |
| Records | Azure Database for PostgreSQL | Users, documents, jobs, and reports |
| Job queue | Azure Service Bus | One message per upload job |
| Application hosting | Azure Container Apps | `ca-fin-docs-rag` serves the API and the page |
| Container registry | GitHub Container Registry | Application image storage |
| Infrastructure | Azure Bicep | Infrastructure as Code |
| Identity | Azure managed/workload identities | Service authentication and access separation |
| Sign-in | Microsoft Entra External ID | Accounts for upload and report chat. The app stores no password |

## Engineering highlights

1. Retrieval-Augmented Generation

Hybrid keyword and vector search using Azure AI Search.
Semantic processing through Azure OpenAI.
Query routing between structured financial facts and document retrieval.
Retrieval grading before answer generation.
Evidence-based answer generation with source citations.
Explicit abstention when the available documentation does not support an answer.
Separation between the public document shelf and user-specific uploaded documents.

Query processing routes structured financial questions to deterministic extraction and document questions through hybrid retrieval, evidence grading and answer validation. Report chat uses the same citation checks. A stated report field is returned from the stored report. A PDF fallback stays inside the open document and that owner's chunks.
```mermaid
flowchart TD
    A["User submits a question"] --> B["FastAPI receives request"]
    B --> C["Resolve caller and document access scope"]

    C --> D{"Question type / route"}
    D -->|"Known structured financial fact"| E["Deterministic financial-data lookup"]
    D -->|"Document question"| F["Create query embedding<br/>and run hybrid search"]

    F --> G["Azure AI Search<br/>keyword + vector retrieval"]
    G --> H["Retrieve permitted document chunks"]
    H --> I["Grade retrieved evidence"]
    I --> J{"Evidence sufficient?"}

    J -->|"No"| K["Abstain / explain insufficient evidence"]
    J -->|"Yes"| L["Azure OpenAI generates<br/>grounded answer"]

    E --> M["Assemble answer and evidence"]
    L --> M
    M --> N["Verify citations against retrieved chunks"]
    N --> O["Validate numerical claims<br/>against cited passages"]
    O --> P{"Validation passed?"}

    P -->|"No"| Q["Reject unsupported answer"]
    P -->|"Yes"| R["Return answer with source citations"]

    K --> S["Response to frontend"]
    Q --> S
    R --> S

    T["Unauthenticated caller"] -.->|"Public documents only"| C
    V["Signed-in caller"] -.->|"Own documents, optionally plus public shelf"| C

    classDef input fill:#e8f1ff,stroke:#316ac5,color:#17365d
    classDef retrieval fill:#eaf7ef,stroke:#34865a,color:#17452b
    classDef llm fill:#f4edff,stroke:#8055b5,color:#38205c
    classDef validate fill:#fff4df,stroke:#b47b22,color:#5a3b0b
    class A,B,T,V,S input
    class F,G,H retrieval
    class D,E,I,L llm
    class J,N,O,P,K,Q,R validate

```
2. Financial data reliability

Financial information requires particular attention to accuracy and traceability.
This application uses deterministic Python extraction for key financial product attributes rather than relying entirely on LLM-generated values.

Examples include:

Ongoing costs.
Risk indicators.
Recommended holding periods.
Generated answers undergo additional validation:
Every citation must match text in the retrieved document chunks.
Every reported numerical value must match the corresponding cited passage.
Unsupported answers are rejected rather than presented as facts.

This approach combines deterministic extraction for known financial attributes with LLM-based retrieval and generation for questions requiring broader document understanding.

3. LLMOps and evaluation

The project includes an evaluation pipeline designed to assess individual stages of the RAG workflow.

Evaluation capabilities:

Golden dataset with labelled questions and expected behaviour.
Separate evaluation of routing, retrieval, grading and answer generation.
Automated regression testing in CI.
Live evaluation experiments tracked with MLflow.
Retrieval hit-rate measurement.
Latency, token consumption and cost tracking.

A recorded evaluation run is shown below.

<img width="1867" height="909" alt="mlflowlastrun" src="https://github.com/user-attachments/assets/93726cf5-bab3-40b5-938e-0480380ee6d1" />

The evaluation dataset currently contains 29 questions across structured fact retrieval, document retrieval and refusal scenarios. A separate report-chat golden file covers stated report fields, PDF fallback, follow-ups, advice, out-of-context questions and abstention. Pytest runs those cases with fakes.

4. Cloud engineering and deployment

The application is deployed to Azure Container Apps.

The deployment workflow includes:

Docker-based application packaging.
GitHub Actions CI/CD.
Container image publishing to GitHub Container Registry.
Infrastructure definitions using Azure Bicep.
Separate identities and permissions for application runtime and document ingestion.
Asynchronous background processing using Azure Service Bus.

The architecture separates read-only application access from ingestion operations, reducing the permissions available to the public-facing application.

The website and the worker share one image and run as two Container Apps. The website identity stays read-only on Blob Storage and Azure AI Search. The worker identity can write to the uploads container and the search index.

Document ingestion is asynchronous: the API stores the upload and queues a job, while the worker parses, chunks, embeds and indexes the document independently.
```mermaid
flowchart TD
    A["Signed-in user selects a PDF"] --> B["FastAPI validates upload"]
    B --> C["Store PDF in Azure Blob Storage"]
    C --> D["Create document/job record in PostgreSQL"]
    D --> E["Publish message containing job ID<br/>to Azure Service Bus"]

    E --> F["Background worker consumes message"]
    F --> G["Load job and source PDF"]
    G --> H["Parse PDF text"]
    H --> I["Split text into chunks"]
    I --> J["Generate embeddings<br/>using Azure OpenAI"]
    J --> K["Index chunks and metadata<br/>in Azure AI Search"]
    K --> L["Update document/job status<br/>in PostgreSQL"]
    L --> M["Document becomes available<br/>for retrieval"]

    N["User checks processing status"] --> O["FastAPI reads job/document status<br/>from PostgreSQL"]
    O --> P["Frontend displays current status"]
    L -.->|"Status is now updated"| O

    classDef user fill:#e8f1ff,stroke:#316ac5,color:#17365d
    classDef storage fill:#eaf7ef,stroke:#34865a,color:#17452b
    classDef processing fill:#f4edff,stroke:#8055b5,color:#38205c
    class A,N,P user
    class C,D,E,L,O storage
    class F,G,H,I,J,K processing
```
Search for a signed-in person returns that person's documents, or those documents together with the public shelf. A question from an unauthenticated visitor is restricted to public documents.

Sign-in uses Microsoft Entra External ID with email and password authentication. The application does not store passwords. The account control sits at the top of the page.

The linked live demo runs that sign-in. `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are set on `ca-fin-docs-rag`. The deployment workflow does not set those two variables.

## Technology stack

| Area | Technologies |
|---|---|
| Language | Python 3.12 |
| API | FastAPI |
| Generative AI | Azure OpenAI |
| RAG | Azure AI Search, hybrid retrieval |
| Records | Azure Database for PostgreSQL |
| Queue | Azure Service Bus |
| Embeddings | text-embedding-3-small |
| Document processing | PyMuPDF, tiktoken |
| Evaluation | Python, pytest, golden dataset |
| Experiment tracking | MLflow |
| Frontend | React 19, Vite |
| Cloud | Microsoft Azure |
| Hosting | Azure Container Apps |
| Infrastructure as Code | Bicep |
| Containerization | Docker |
| CI/CD | GitHub Actions |
| Package management | uv |

## Evaluation results

<img width="1873" height="900" alt="mlflowrun" src="https://github.com/user-attachments/assets/5d03e9cf-2491-4304-8fe4-6b64e2323ae1" />

Evaluation is performed against a curated dataset of financial document questions. The results are intended to demonstrate the behaviour of this implementation, not general-purpose LLM accuracy.

```mermaid
flowchart TB
    subgraph QUALITY["Quality and evaluation"]
        DATA["Golden dataset<br/>29 labelled questions"]
        RUN["Evaluation pipeline"]
        ROUTE["Routing evaluation"]
        RETRIEVE["Retrieval / hit-rate evaluation"]
        GRADE["Retrieval grading evaluation"]
        ANSWER["Answer and refusal evaluation"]
        RESULTS["Metrics and evaluation results"]
        TRACK["MLflow experiment tracking"]

        DATA --> RUN
        RUN --> ROUTE
        RUN --> RETRIEVE
        RUN --> GRADE
        RUN --> ANSWER
        ROUTE --> RESULTS
        RETRIEVE --> RESULTS
        GRADE --> RESULTS
        ANSWER --> RESULTS
        RESULTS --> TRACK
    end

    subgraph DELIVERY["CI/CD and Azure deployment"]
        PUSH["Developer pushes to main"]
        CI["GitHub Actions workflow"]
        CHECKS["Build / tests / evaluation checks"]
        BUILD["Build Docker image"]
        PUBLISH["Publish image to GHCR"]
        DEPLOYW["Update worker Container App"]
        DEPLOYAPI["Update web Container App"]
        LIVE["Azure Container Apps deployment"]

        PUSH --> CI
        CI --> CHECKS
        CHECKS --> BUILD
        BUILD --> PUBLISH
        PUBLISH --> DEPLOYW
        DEPLOYW --> DEPLOYAPI
        DEPLOYAPI --> LIVE
    end

    INFRA["Azure Bicep<br/>Infrastructure definitions"] -.-> LIVE
    RESULTS -.->|"Evaluation evidence"| CI

    classDef quality fill:#f4edff,stroke:#8055b5,color:#38205c
    classDef delivery fill:#e8f1ff,stroke:#316ac5,color:#17365d
    classDef infra fill:#eaf7ef,stroke:#34865a,color:#17452b
    class DATA,RUN,ROUTE,RETRIEVE,GRADE,ANSWER,RESULTS,TRACK quality
    class PUSH,CI,CHECKS,BUILD,PUBLISH,DEPLOYW,DEPLOYAPI,LIVE delivery
    class INFRA infra

```
## Project structure

- `src/fin_docs_rag/` — Application, ingestion, retrieval and evaluation logic.
- `eval/` — Golden evaluation datasets for public questions and report chat.
- `infra/` — Azure infrastructure definitions.
- `frontend/` — React application.
- `sources/` — Financial document source manifest.
- `tests/` — Automated tests.
- `.github/workflows/` — CI/CD automation.
- `docs/` — Supporting documentation.

## Running locally
Install [uv](https://docs.astral.sh/uv/) and Node.js. Put Azure settings in an untracked `.env`. The app reads the sheet and the index already in that account.

```
npm ci --prefix frontend
npm run build --prefix frontend
uv run uvicorn fin_docs_rag.http.serve:app --host localhost --port 8000
```

Open `http://localhost:8000`. FastAPI serves the built files in `frontend/dist`. After a UI change, repeat `npm run build --prefix frontend`. After a Python change, restart uvicorn. The command above runs without automatic reload.

Admins can open **Evaluation** in the top bar or **View failure** on a failed processing card. If Evaluation says only recent records are available, check that `http://localhost:8000/openapi.json` lists `/eval/failures`. If it is missing, restart uvicorn from the updated checkout and refresh the page. Detailed processing history also requires the updated worker. Restarting the website alone cannot reconstruct past attempts.

Public board questions use `POST /ask` with `caller: demo`. Report chat uses the signed-in owner's `POST /documents/{id}/chat` route.

Run the frontend unit tests from the repository root with `node --test frontend/board.test.js frontend/report.test.js`. These checks use local fixtures. The [report chat guide](docs/report-questions.md#testing) also lists browser checks.

Sign in locally starts only when `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are in the environment, and the Entra app allows `http://localhost:8000/` as a redirect. Without those, the public board still opens and Sign in does nothing. The live demo runs this sign-in. There is one hosted site.

`uv run python scripts/download_sources.py` downloads the PDFs. `uv run ingest search` embeds and uploads chunks. `uv run ingest sheet` rewrites ongoing cost, risk indicator, and holding period from the local KIDs and does not call a model. `uv run ingest index` also calls the model to rebuild the sheet; run `ingest sheet` after it.

## Deployment

A push to `main` runs `.github/workflows/deploy.yml`, builds `ghcr.io/eelitt/fin-docs-rag-api:<sha>`, and updates `ca-fin-docs-rag-worker`, then `ca-fin-docs-rag`. A commit message that contains `[skip ci]` skips that. There is no Azure Container Registry and no second host for the page. The workflow does not set the Entra variables. Those two variables belong on `ca-fin-docs-rag` only.


Scalability considerations

The current architecture separates interactive query processing from asynchronous document ingestion. This provides a foundation for scaling the two workloads independently as usage grows.

Several design choices support this approach:

Independent application and worker workloads: The web application handles user requests while the worker performs resource-intensive PDF processing and embedding generation.
Asynchronous job processing: Azure Service Bus decouples document uploads from processing, allowing jobs to be queued rather than requiring users to wait for ingestion to finish.
Scale-to-zero background processing: The worker currently uses a minimum replica count of zero, avoiding continuously running compute when there are no ingestion jobs.
Stateless application execution: Application instances can be scaled horizontally without relying on local container storage for persistent documents or application records.

Managed data services: Blob Storage, PostgreSQL and Azure AI Search provide separate storage and retrieval capabilities rather than requiring these responsibilities to run inside the application container.

Potential improvements as workload and user demand increase:

Worker concurrency: Introduce controlled parallel job processing and configurable concurrency limits to increase ingestion throughput while respecting Azure OpenAI and search service quotas.
Queue-based scaling: Scale worker replicas according to Service Bus queue depth and message age, rather than relying only on a fixed replica configuration.
Query workload scaling: Scale the web application independently based on HTTP traffic, concurrent requests and response latency.
Search performance: Monitor Azure AI Search query latency, indexing throughput and service capacity. Adjust service resources and indexing strategies as the document corpus grows.
Embedding throughput: Batch embedding requests where appropriate, while applying rate limits, retries and backoff to handle model throttling.
Database capacity: Monitor PostgreSQL connection usage, query performance and storage growth. Consider connection pooling and database scaling as concurrent users and job volumes increase.
Resilience and retries: Add or extend retry policies, idempotent job handling and dead-letter queue processing to handle transient failures without duplicating document ingestion.
Observability: Track queue depth, processing duration, failed jobs, API latency, token consumption and cost to identify bottlenecks before they affect users.

These are scalability considerations rather than claims that all of these optimizations are already implemented. The current implementation provides the separation of workloads and managed-service foundation on which they can be developed.

Report chat today runs on one website copy. Many people asking at once share that process. Each ask cap lives in memory and is 20 per 10 minutes for the whole process, not per user. Public `/ask` and report chat have separate buckets. A question call can block other requests while the model runs. A later scale-out would need more than one website copy, a shared ask cap in the database, a per-user cap so one person cannot use the whole budget, chat work that does not block the process, and a check of model tokens-per-minute, search capacity, and Postgres connections. Idle cost can stay low if `minReplicas` stays 0. Cost rises when extra copies are actually running, and when more chats call the model. The thread can stay in the browser, so a later scale-out would not need sticky sessions. After 24 December 2026, report chat depends on uploads returning.

Limitations and future development

This is an independently developed portfolio project with a deliberately limited financial document corpus.

Potential areas of further development include:

Expanding the financial document corpus and evaluation dataset.
More comprehensive LLM observability and production monitoring.
Improved worker concurrency and queue-based autoscaling.
Advanced agent orchestration and tool integration.
Further exploration of enterprise data and AI platforms such as Databricks.
Scaling report chat beyond one website copy, with a shared ask cap and a per-user budget.

## Purpose

This project explores the engineering challenges of developing reliable, traceable and maintainable AI applications in financial services, with particular emphasis on Azure-based RAG architectures and LLMOps.
