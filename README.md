# Role-Aware Enterprise RAG System

A production-grade Retrieval-Augmented Generation (RAG) system built for enterprise use cases. The system enforces role-based access control (RBAC) at the retrieval layer, routes queries through a multi-agent LangGraph pipeline, and includes a Human-in-the-Loop (HITL) approval workflow, LLM-as-Judge evaluation, and a real-time monitoring dashboard.

---

## Overview

Enterprise knowledge spans multiple departments, and not every employee should have access to every document. This system solves that by tagging each document chunk with access metadata at ingestion time and applying RBAC filters at retrieval time, so a finance employee can never retrieve engineering logs, and an HR employee cannot see confidential executive meeting transcripts.

The system is designed to demonstrate the full lifecycle of a production RAG application: ingestion, retrieval, generation, evaluation, monitoring, and governance.

---

## Features

- **Role-Based Access Control** — RBAC enforced at the FAISS retrieval layer using metadata filters. Each document chunk carries access flags (access_hr, access_finance, etc.) set at ingestion time.
- **Multi-Agent LangGraph Pipeline** — A supervisor node classifies the query by department and routes it to one of five specialist agents: HR, Finance, Engineering, Exec, or Sales.
- **Conversational Memory** — LangGraph MemorySaver checkpointer with per-user thread IDs maintains conversation context across turns within a session.
- **Query Decomposition** — Complex multi-topic questions are broken into 2-3 focused sub-questions, each retrieved independently, then deduplicated before generation.
- **Human-in-the-Loop Approval** — Sensitive queries are flagged by the supervisor and routed to an approval queue. Approval is role-based: a user cannot approve their own request. Finance queries go to finance approvers, engineering queries go to engineering approvers, and exec/admin roles can approve cross-department.
- **LLM-as-Judge Evaluation** — Three RAGAS-style metrics evaluated by a separate, more capable model (gpt-5-mini judges answers from gpt-4o-mini to avoid self-evaluation bias): Faithfulness, Context Precision, and a holistic correctness/completeness/hallucination verdict.
- **Real-Time Monitoring Dashboard** — Token usage, cost tracking, latency percentiles (p50/p95), alert detection, and per-role usage breakdown.
- **Multi-Format Document Ingestion** — Supports TXT, CSV, JSON, XLSX, DOCX, and PDF. Each format has a dedicated loader with error handling and RBAC tagging.

---

## Architecture

```
User Query
    |
    v
Supervisor Node (gpt-4o-mini)
    |-- classifies department
    |-- detects query complexity (simple / complex)
    |-- flags sensitive queries for HITL approval
    |
    +-- HR Agent
    +-- Finance Agent
    +-- Engineering Agent        Each agent calls secure_retrieve()
    +-- Exec Agent               with the user's role as an RBAC filter
    +-- Sales Agent
    |
    v
Generate Node (gpt-4o-mini)
    |-- respects approval_status
    |-- cites source documents
    v
Answer + Traceability
```

**Evaluation pipeline (separate from answering):**
```
Question --> RAG Pipeline --> Answer + Retrieved Contexts
                                        |
                               gpt-5-mini (Judge)
                                        |
                    Faithfulness / Context Precision / LLM-as-Judge
```

---

## Tech Stack

| Component | Technology |
|-----------|-----------|
| LLM (answering) | OpenAI gpt-4o-mini |
| LLM (evaluation / judge) | OpenAI gpt-5-mini |
| Embeddings | OpenAI text-embedding-ada-002 |
| Vector store | FAISS (local) |
| Orchestration | LangGraph (StateGraph + MemorySaver) |
| Document loaders | LangChain Community (TextLoader, CSVLoader, PyPDFLoader, Docx2txtLoader) |
| XLSX loading | pandas + openpyxl |
| UI | Streamlit |
| Approval queue | Persistent JSONL file |
| Audit log | Append-only JSONL file |
| Package manager | uv |

---

## Project Structure

```
rag_enterprise/
|
|-- app.py                    Streamlit UI (4 tabs: Chat, Evaluation, Monitor, Approvals)
|-- graph.py                  LangGraph multi-agent pipeline
|-- ingestion.py              Document loading, chunking, and FAISS indexing
|-- retrieval.py              RBAC-filtered FAISS retrieval
|-- evaluator.py              LLM-as-Judge evaluation engine (3 metrics)
|-- monitor.py                Token/cost/latency metrics and alert detection
|-- approval_queue.py         HITL approval queue with role-based routing
|-- generate_data.py          Script to generate synthetic financial CSVs (100 rows each)
|-- generate_docx_xlsx.py     Script to generate data_governance_policy.docx and budget_forecast.xlsx
|
|-- data/
|   |-- hr_policies.txt               HR policies (all roles)
|   |-- employee_handbook.txt         Employee handbook (all roles)
|   |-- it_policy.docx                IT security policy (all roles)
|   |-- data_governance_policy.docx   Data governance policy (all roles)
|   |-- policy-and-procedure-workbook-update.pdf   Policy PDF (all roles)
|   |-- Unternehmenspolitik_STEP_G_englisch.pdf    Corporate policy PDF (all roles)
|   |-- financial_q1.csv              Q1 financials (finance + exec + admin)
|   |-- financial_q2.csv              Q2 financials (finance + exec + admin)
|   |-- financial_q3.csv              Q3 financials (finance + exec + admin)
|   |-- budget_forecast.xlsx          Budget forecast, headcount, risk register, FY27 targets (finance + exec + admin)
|   |-- server_logs.json              Server logs (engineering + exec + admin)
|   |-- it_security_incidents.json    Security incident log (engineering + exec + admin)
|   |-- meeting_transcripts.txt       Executive meeting transcripts (exec + admin only)
|   |-- Asdon-CRM-Business-Management-Solutions.pdf   CRM PDF (sales + finance + exec + admin)
|   |-- users.json                    User accounts with roles
|   |-- benchmark_questions.json      Evaluation benchmark questions
|
|-- faiss_db/
|   |-- index.faiss           FAISS vector index
|   |-- index.pkl             FAISS docstore
|
|-- .gitignore
|-- requirements.txt (or pyproject.toml if using uv)
```

---

## Role and Data Access Matrix

| Role | Accessible Data |
|------|----------------|
| HR | HR Policies, Employee Handbook, IT Policy, Data Governance Policy, Policy PDFs |
| Finance | All of the above + Q1/Q2/Q3 Financials, Budget Forecast, CRM PDF |
| Engineering | All HR/Policy docs + Server Logs, Security Incidents |
| Exec | Everything + Executive Meeting Transcripts |
| Sales | All HR/Policy docs + CRM PDF |
| Admin | Everything (same as Exec) |

---

## HITL Approval Routing

When the supervisor flags a query as sensitive, it is submitted to the approval queue. The approval routing rules are:

- A user cannot approve their own request.
- Finance queries are approved by other finance-role users, or by exec/admin.
- Engineering queries are approved by other engineering-role users, or by exec/admin.
- Exec queries can only be approved by admin (since there is only one exec role).
- Exec and admin roles can approve any cross-department request.

The approval state persists in `approval_queue.jsonl` so it survives page refreshes.

---

## Evaluation Metrics

All three metrics are implemented from scratch following RAGAS definitions, without using the ragas library directly.

**Faithfulness** — Extracts every factual claim from the answer, then batch-verifies each claim against the retrieved context. Score = supported claims / total claims. A score below 0.7 is a failure.

**Context Precision** — Classifies each retrieved chunk as relevant or irrelevant to the question. Score = relevant chunks / total chunks.

**LLM-as-Judge** — Holistic verdict including correctness (1-5), completeness (1-5), hallucination detection (boolean), and one-sentence reasoning. Average score below 3.0 is a failure.

The judge model is gpt-5-mini, deliberately different from the answering model (gpt-4o-mini) to avoid self-evaluation bias.

---

## Setup

### Prerequisites

- Python 3.11+
- An OpenAI API key

### Installation

```bash
# Clone the repository
git clone https://github.com/saideepa05/Role-Aware-Enterprise-RAG-System-.git
cd Role-Aware-Enterprise-RAG-System-

# Install dependencies (using uv)
uv sync

# Or using pip
pip install -r requirements.txt
```

### Environment Variables

Create a `.env` file one level above the project directory (or in the project root):

```
OPENAI_API_KEY=your_openai_api_key_here

# Optional: LangSmith tracing
LANGCHAIN_TRACING_V2=true
LANGCHAIN_API_KEY=your_langsmith_api_key
LANGCHAIN_PROJECT=rag-enterprise
```

### Ingestion

Run ingestion once to chunk all documents and build the FAISS index:

```bash
python ingestion.py
```

This loads all files from the `data/` directory, applies RBAC metadata, splits into chunks (chunk size: 1000, overlap: 100), embeds with OpenAI, and saves the FAISS index to `faiss_db/`.

Current index: 688 documents, 798 chunks.

### Running the App

```bash
streamlit run app.py
```

The app runs on `http://localhost:8501` by default.

---

## Usage

1. Select a user from the sidebar (alice/hr, bob/finance, charlie/engineering, diana/exec, eve/sales, admin, etc.).
2. Type a question in the Chat tab. The system routes it to the appropriate agent based on the question topic and the user's role.
3. If the supervisor flags the query as sensitive, it enters the approval queue. Switch to a different user with approval authority to approve or deny it.
4. Once approved, the original user can generate the answer.
5. Use the Evaluation tab to run benchmark questions and see faithfulness, context precision, and judge scores.
6. The Monitor tab shows token usage, cost, latency percentiles, and system alerts.

---

## Demo Users

| Username | Role | Department |
|----------|------|-----------|
| alice | hr | Human Resources |
| bob | finance | Finance |
| charlie | engineering | Engineering |
| diana | exec | Executive |
| eve | sales | Sales |
| frank | sales | Sales |
| grace | finance | Finance |
| heidi | hr | Human Resources |
| ivan | engineering | Engineering |
| admin | admin | Administration |

---

## Key Design Decisions

**RBAC at the retrieval layer, not the application layer** — Access control is enforced by FAISS metadata filters, not by post-retrieval filtering. This means unauthorized documents are never retrieved or seen by the LLM, not just hidden from the UI.

**Separate judge and answering models** — Using the same model to judge its own answers introduces self-evaluation bias. The answering model (gpt-4o-mini) and the judge model (gpt-5-mini) are intentionally different.

**Persistent approval queue** — Approvals are stored in a JSONL file rather than session state, so they survive page refreshes and could be extended to a database without changing the interface.

**MemorySaver with per-user thread IDs** — Each user gets an isolated conversation thread via LangGraph's MemorySaver checkpointer, so conversation history does not leak between users.

**Evaluator uses isolated thread IDs** — The evaluation runner generates a fresh UUID thread ID per benchmark question so evaluation runs do not pollute user conversation threads.
