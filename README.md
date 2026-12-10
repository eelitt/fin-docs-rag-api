
# Financial Documents AI — Azure RAG & LLMOps

**An end-to-end financial document intelligence application built with Python, Azure OpenAI, Azure AI Search and MLflow.**

This project demonstrates the design, development and deployment of a cloud-based AI application for financial document intelligence.

It combines Retrieval-Augmented Generation (RAG), hybrid search, LLM orchestration and deterministic financial data extraction to deliver traceable, evidence-based answers over Finnish investment fund documentation.

The public fund board stays open with no account. A signed-in person can upload a public or synthetic PDF. A second container app processes that file, and the page shows it moving through the pipeline.

Beyond the RAG implementation, the project focuses on engineering reliable AI applications: automated evaluation, citation verification, experiment tracking, observability, CI/CD and secure cloud deployment.

**Live demo:** [Try the application](https://ca-fin-docs-rag.thankfulflower-24c321f8.swedencentral.azurecontainerapps.io/)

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
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=for-the-badge&logo=typescript&logoColor=white)
---

## Architecture

The application follows a cloud-native architecture built around Azure AI services.
<img width="1672" height="941" alt="Financial Documents RAG Architecture" src="https://github.com/user-attachments/assets/ed2c6ad2-45f6-4511-884b-980ef0803abe" />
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
| Sign-in | Microsoft Entra External ID | Accounts for upload. The app stores no password |

## Engineering highlights

### 1. Retrieval-Augmented Generation

- Hybrid keyword and vector search using Azure AI Search.
- Semantic processing through Azure OpenAI.
- Query routing between structured financial facts and document retrieval.
- Retrieval grading before answer generation.
- Evidence-based answer generation with source citations.
- Explicit abstention when the available documentation does not support an answer.

### 2. Financial data reliability

Financial information requires particular attention to accuracy and traceability.

This application uses deterministic Python extraction for key financial product attributes rather than relying entirely on LLM-generated values.

Examples include:
- Ongoing costs.
- Risk indicators.
- Recommended holding periods.

Generated answers undergo additional validation:
- Every citation must match text in the retrieved document chunks.
- Every reported numerical value must match the corresponding cited passage.
- Unsupported answers are rejected rather than presented as facts.

### 3. LLMOps and evaluation

The project includes an evaluation pipeline designed to assess individual stages of the RAG workflow.

**Evaluation capabilities:**
- Golden dataset with labelled questions and expected behaviour.
- Separate evaluation of routing, retrieval, grading and answer generation.
- Automated regression testing in CI.
- Live evaluation experiments tracked with MLflow.
- Retrieval hit-rate measurement.
- Latency, token consumption and cost tracking.

**Latest live evaluation:** See the evaluation results below.
<img width="1867" height="909" alt="mlflowlastrun" src="https://github.com/user-attachments/assets/93726cf5-bab3-40b5-938e-0480380ee6d1" />


The evaluation dataset currently contains 29 questions across structured fact retrieval, document retrieval and refusal scenarios.

### 4. Cloud engineering and deployment

The application is deployed to Azure Container Apps.

The deployment workflow includes:
- Docker-based application packaging.
- GitHub Actions CI/CD.
- Container image publishing to GitHub Container Registry.
- Infrastructure definitions using Azure Bicep.
- Separate identities and permissions for application runtime and document ingestion.

The architecture separates read-only application access from ingestion operations, reducing the permissions available to the public-facing application.

The website and the worker share one image and run as two Container Apps. The website identity stays read-only on blob and search. The worker identity can write the uploads container and the search index. An upload is stored, a job row is written, and the job id is put on Service Bus. The worker parses, chunks, embeds, and indexes that PDF. Search for a signed-in person returns that person's documents, or those documents plus the public shelf. A shelf question with no account stays on the public documents.

Sign-in in this code is Microsoft Entra External ID, email and password, with no password stored here. The account control sits at the top of the page. The linked live demo is the last deployed image. That image still has the temporary Sign in control in the side panel. Entra reaches that site when a new image is deployed and `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are set on `ca-fin-docs-rag`. The deploy workflow does not set those two.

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

## Project structure

- `src/fin_docs_rag/` — Application, ingestion, retrieval and evaluation logic.
- `eval/` — Golden evaluation dataset.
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

Open `http://localhost:8000`. Questions from the page send `caller: demo`. The public board needs no account.

Sign in on this code starts only when `ENTRA_CLIENT_ID` and `ENTRA_AUTHORITY` are in the environment, and the Entra app allows `http://localhost:8000/` as a redirect. Without those, the public board still opens and Sign in does nothing. The live demo does not run this sign-in. There is no second hosted site for this branch.

`uv run python scripts/download_sources.py` downloads the PDFs. `uv run ingest search` embeds and uploads chunks. `uv run ingest sheet` rewrites ongoing cost, risk indicator, and holding period from the local KIDs and does not call a model. `uv run ingest index` also calls the model to rebuild the sheet; run `ingest sheet` after it.

## Deployment

A push to `main` runs `.github/workflows/deploy.yml`, builds `ghcr.io/eelitt/fin-docs-rag-api:<sha>`, and updates `ca-fin-docs-rag`. A commit message that contains `[skip ci]` skips that. There is no Azure Container Registry and no second host for the page. The same workflow does not update the worker and does not set the Entra variables. Those two variables belong on `ca-fin-docs-rag` only.


## Limitations and future development

This is an independently developed portfolio project with a deliberately limited financial document corpus.

Potential areas of further development include:
- Expanding the financial document corpus and evaluation dataset.
- More comprehensive LLM observability and production monitoring.
- Advanced agent orchestration and tool integration.
- Further exploration of enterprise data and AI platforms such as Databricks.

## Purpose

This project explores the engineering challenges of developing reliable, traceable and maintainable AI applications in financial services, with particular emphasis on Azure-based RAG architectures and LLMOps.
