# ContractIQ — AI-Powered Contract-to-Billing Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-HITL-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_API-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![Langfuse](https://img.shields.io/badge/Langfuse-Observability-18181B?style=flat-square)
![Cloud Run](https://img.shields.io/badge/Google_Cloud_Run-4285F4?style=flat-square&logo=googlecloud&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=flat-square&logo=vercel&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-64_passing-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** with **clause-level bounding-box evidence**, **deterministic validation**, **cross-document conflict resolution**, and **human-in-the-loop (HITL) approval**.

> **Core Principle:** LLMs extract unstructured commercial language; deterministic Python code validates math, dates, and legal precedence; humans resolve conflicts and approve before billing activation — the original signed PDF is never altered.

## Deployment Status

- **Currently running locally** (`http://localhost:3000` & `http://localhost:8000/docs`).
- Previous GCP Cloud Run & Vercel deployments have been decommissioned cleanly.
- **AWS Migration Blueprint:** [docs/AWS_DEPLOYMENT.md](docs/AWS_DEPLOYMENT.md) (S3, RDS `pgvector`, SQS + DLQ, App Runner / ECS Fargate, Amplify, optional Bedrock).

---

## Key Features

- **Hybrid PDF Parsing (`PyMuPDF` + Gemini Vision Fallback):** Extracts layout text blocks, structured pricing tables, and normalized `[0..1]` bounding boxes; automatically flags image-only/scanned pages or malformed tables for Vision fallback.
- **Parallel Multi-Document Extraction:** `ThreadPoolExecutor` parses and extracts MSAs, Order Forms, and Amendments concurrently using Gemini (`gemini-3.1-flash-lite` / `gemini-3-flash-preview`) with a reused client, `15s` per-attempt timeout, and automatic failover across timeouts and transient errors (`~7.5s` live upload end-to-end).
- **Deterministic Quote-to-BBox Grounding:** LLMs return exact verbatim quotes only; PyMuPDF `page.search_for()` maps them to tight phrase-level coordinates so reviewers see crisp `mix-blend-multiply` highlights without obscuring text.
- **Legal Precedence & Conflict Engine:** Pure-Python validator enforces `MSA < ORDER_FORM < AMENDMENT`, detects cross-document overrides, catches line-item math discrepancies (`qty × unit_price`, `sum(line_items) == ARR/TCV`), checks date sanity, and gates low-confidence fields (`< 0.80`).
- **Stateful LangGraph HITL Workflow:** Bounded self-correction retry (`max 1`) followed by `interrupt()` human review, supporting option selection, **custom manual overrides**, and **idempotent** approval/rejection (zero duplicate audit rows).
- **Production Guardrails & Security:** `%PDF-` magic-bytes check, `10 MB` file-size cap, `50`-page limit enforced before LLM calls, per-IP sliding-window rate limiting, XML-delimited prompt-injection detection, locked CORS, and Supabase Row Level Security (RLS).
- **Observability & Auditability:** Non-blocking Supabase persistence (`billing_configs`, `audit_logs`), Langfuse telemetry (`model`, `latency_ms`, `input_tokens`, `output_tokens`, `prompt_injection_hits`), CSV billing schedules, and Stripe/ERP-ready JSON export.
- **Deep Finance Engine (`/api/v1/finance/*`):** Exact `Decimal` day-count **pro-rata mid-term amendment billing** (credit memo + net catch-up), **multi-year ramp schedules**, **graduated/volume usage-tier simulator** with minimum commitment true-up, **Document Lineage & Cross-Reference Graph**, and portfolio **Renewal Radar** (30/60/90-day notice deadlines).
- **Tamper-Evident Audit Ledger & Async Job Queue:** SHA-256 **hash-chained** append-only audit trail (`/api/v1/deals/{id}/audit/verify`), **SQLite + local object storage** durability across restarts, and a `ThreadPoolExecutor` **ingestion queue with SHA-256 content-hash idempotency, retries & DLQ** (`/api/v1/jobs`).
- **Executive PDF Memo, Stripe Sandbox & Multi-Provider LLM Router:** Downloadable **ReportLab Approval Memo PDF** (`/api/v1/deals/{id}/memo.pdf`) embedding the audit chain head hash, **Stripe Sandbox** sync with `Idempotency-Key` headers (safe dry-run preview when `sk_test_...` isn't set), **Gemini + AWS Bedrock router hook** (`/api/v1/ai/providers`), and dual-pass consensus checks.
- **RAG Ablation Benchmark (`evals/rag_ablation.py`):** 20-query golden dataset evaluating `BM25 Only` vs `Vector Only` vs `Hybrid RRF` vs `Hybrid + Heuristic Rerank` (`Recall@3/5`, `MRR`, `NDCG@5`).
- **Human-Friendly Review Console:** Next.js 15 workspace with Light/Dark themes, equal-width precedence doc tabs, live `Final Billing Truth` summary card, `ConflictCard` decision flow, collapsible `Agreed across documents` accordions, clickable **Line Items pricing table**, **Finance & Ops** workbench, `J`/`K`/`Esc` shortcuts, React error boundary, **AI Copilot** with cross-deal RAG jump, audit chain verifier, downloadable Audit Report JSON, and real-time review history.
- **Real-Time SSE Upload Progress & Durable Persistence (`/api/v1/analyze/stream`):** Streams step-by-step analysis stages via Server-Sent Events (`parsing → extracting → validating_math → grounding → complete`) while persisting `contracts`, `extracted_terms`, `billing_configs`, and `audit_logs` to Supabase (with cold-restart audit fallback).
- **Hybrid RAG & `pgvector` HNSW Search (`/api/v1/rag/*`):** Clause-aware chunking + Gemini `gemini-embedding-001` (768-dim, offline hash fallback) + precomputed `BM25Index` with B2B billing query expansion + live Supabase **`pgvector` HNSW RPC** (`match_contract_clauses`, plus optional SQL-side RRF RPC in `schema_v3_hybrid_sql.sql`) + **Reciprocal Rank Fusion (RRF)** + reranking + cross-deal diversity + cold-start hydration + 5-min TTL answer cache + citation grounding verifier (`schema_v2_pgvector.sql`).
- **Active Learning Feedback Loop & Self-Fitting Calibration (`/api/v1/ai/feedback`, `/calibration/{id}`):** Human HITL overrides persist in Supabase (`extraction_feedback`), hydrate across cold starts, and inject doc-type-aware dynamic few-shot examples into extraction prompts; pure-Python **NLL-minimizing temperature scaling** (`Brier`, `ECE`) routes fields into `auto_pass`, `spot_check`, and `needs_review` bands.
- **Anomaly Detection & Semantic Clause Diffing (`/api/v1/ai/anomalies/{id}`, `/diff/{id}`):** Modified Z-Score (MAD) + policy outlier checks flag unusual Net terms, unit pricing, or notice windows; semantic redlining with cached page text & singleton embedder flags `SUPERSEDED`/`MODIFIED`/`ADDED` clauses and commercial billing traps (price uplift caps, CPI escalators, uncapped overages).
- **Parallel 4-Agent LangGraph Audit & Context Caching (`/api/v1/ai/multi-agent/{id}`, `/cache-stats`):** Parallel fan-out/fan-in pipeline (`classifier_agent → [pricing_table_agent || legal_risk_agent] → critic_verifier_agent`) using `operator.add` state reducer, faithfulness scoring, and SHA-256 keyed Gemini Context Caching for repeated large MSAs (`≥16k` chars).
- **Unified AI Insights Endpoint (`/api/v1/ai/insights/{id}`):** Single-roundtrip endpoint bundling calibration, anomalies, semantic diff, and feedback stats paired with a client-side `Map` cache in `AiCopilotPanel`.
- **LLM-as-a-Judge & Regression Gate (`evals/llm_judge.py`):** Evaluates faithfulness, reasoning clarity, citation grounding, and hallucination (catching fabricated `$` figures, `%` rates, and `Net` terms on a 1–5 rubric) with CI regression gating via `--with-judge --regression-gate`.
- **MCP Server (`/api/v1/mcp` & `backend/mcp_server.py`):** Exposes 7 ContractIQ tools (`list_deals`, `get_billing_terms`, `get_open_conflicts`, `ask_contracts`, `get_deal_risks_and_anomalies`, `get_clause_diff`, `run_multi_agent_audit`) over both live HTTP JSON-RPC 2.0 (with `_meta.latency_ms`) and optional stdio `FastMCP`.

---

## Architecture

```mermaid
flowchart TD
    A["PDF Upload / Sample Deal (MSA, Order Form, Amendment)"] --> B["Guardrails (magic bytes, 10MB, 50 pages, rate limit)"]
    B --> C["Parallel Hybrid PyMuPDF Parser (text + tables + Vision fallback)"]
    C --> D["Parallel Gemini Extraction (Flash/Pro failover + prompt-injection defense)"]
    D --> E["Deterministic Quote-to-BBox Matcher (search_for)"]
    E --> F["Pure-Python Validator & Conflict Engine (MSA < Order Form < Amendment)"]
    F -->|"Math / Date error (max 1 retry)"| D
    F --> G["LangGraph HITL Interrupt (Side-by-Side PDF Review UI)"]
    G -->|"Resolve / Custom Override / Idempotent Approve"| H["Async Supabase Audit Log + Feedback Flywheel + Billing CSV + Stripe JSON"]
    E --> I["Hybrid RAG (pgvector HNSW + BM25Index + RRF + Rerank + TTL Cache)"]
    E --> J["Parallel Audit: Classifier -> [Pricing || Legal Risk] -> Critic"]
    I --> K["MCP Server (/api/v1/mcp JSON-RPC 2.0 & stdio FastMCP)"]
```

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js 15 (App Router), TypeScript, CSS design tokens (Light/Dark), Google Sans |
| **Backend API** | FastAPI, Python 3.13, `uvicorn` (GCP Cloud Run via Buildpacks — no Docker) |
| **Orchestration** | LangGraph (parallel execution, bounded retry loop, HITL `interrupt()`) |
| **PDF Parsing** | PyMuPDF (`pymupdf`) + Gemini Vision fallback |
| **AI Extraction** | Gemini API (`gemini-3.1-flash-lite` / `gemini-3-flash-preview` + fallback chain) & Pydantic v2 |
| **Persistence** | Supabase PostgreSQL (RLS enabled) via non-blocking async REST worker |
| **Observability** | Langfuse Cloud (latency, token usage, fallback & injection metadata) |
| **Evaluation & CI** | Custom Python eval runner, LLM-as-a-Judge + regression gate, 20-query RAG ablation suite, `pytest` (64 passing), GitHub Actions CI |
| **RAG & Protocols** | Hybrid BM25 + Gemini `gemini-embedding-001` (768-dim) + RRF + `pgvector`, MCP Server (`FastMCP` + JSON-RPC 2.0) |

---

## Evaluation Benchmarks

Measured via `backend/evals/run_evals.py` across the **4 core live Gemini-evaluated deals** ([latest_benchmark.json](backend/evals/latest_benchmark.json); full synthetic suite contains **8 deals / 12 PDFs**):

| Metric | Score |
| :--- | :--- |
| **Field Exact Match** | **97.67%** |
| **Numeric Exact Match** | **100.0%** |
| **Cross-Doc Conflict Recall** | **100.0%** |
| **Math Error Detection Recall** | **100.0%** |
| **Citation Grounding Rate (bbox)** | **100.0%** |

### RAG Retrieval Ablation (`gemini-embedding-001`, 20 Golden Queries, 51 Chunks)

Measured via `backend/evals/rag_ablation.py` ([latest_rag_ablation.json](backend/evals/latest_rag_ablation.json)):

| Strategy | Recall@3 | Recall@5 | MRR | NDCG@5 | Avg Latency |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `BM25 Only` | `1.00` | `1.00` | **`0.9000`** | `0.9034` | `6.67 ms` |
| `Vector Only` | `0.95` | `0.95` | `0.8917` | `0.8950` | `6.65 ms` |
| **`Hybrid RRF` (selected)** | **`1.00`** | **`1.00`** | `0.8917` | **`0.9183`** | `6.92 ms` |
| `Hybrid RRF + Heuristic Rerank` | `1.00` | `1.00` | `0.8667` | `0.8884` | `8.65 ms` |

*Key finding:* Running a real ablation showed heuristic score blending hurt ranking (`NDCG@5` dropped from `0.9183 → 0.8884`), so `hybrid_rank()` uses **pure RRF** as the production ranker while exposing `rerank_score` transparently as a diagnostic signal.

### Performance & Optimization Benchmarks (Local + Prior Live Runs)

| Endpoint / Flow | Result | Optimization |
| :--- | :--- | :--- |
| `GET /api/v1/ai/anomalies/{id}` (local warm) | **`99% faster`** (`11.5 ms`) | Cached PyMuPDF parses & baseline |
| `GET /api/v1/ai/insights/{id}` (4 panels → 1 call) | **`99% faster`** (`22.1 ms` server) | Single-roundtrip endpoint + client `Map` cache |
| `POST /api/v1/ai/multi-agent/{id}` (local warm) | **`96% faster`** (`29.3 ms`) | Parallel LangGraph fan-out/fan-in + cached text |
| `GET /api/v1/rag/stats` (Cloud Run cold start) | **`47% faster`** (`2.58 s`) | Direct Supabase `pgvector` hydration (0 re-embedding) |
| `POST /api/v1/rag/ask` (Cloud Run cached) | **`0.0 ms` server** | 5-min TTL answer cache + singleton `genai.Client` |
| `POST /api/v1/mcp` JSON-RPC `get_billing_terms` | **`0.4 ms` server** | Shared cached validation + `_meta.latency_ms` |
| Full `pytest` suite (`64` tests) | **`83% faster`** (`4.35–6 s`) | Shared caches & zero redundant PDF parsing |

The synthetic benchmark suite in `sample_contracts/` and `backend/evals/ground_truth/` covers **8 deals (12 PDFs)**, including clean deals, multi-document overrides (MSA / Order Form / Amendment), line-item sum and `qty × unit_price` mismatches, tiered usage commitments, multi-year EUR quarterly contracts, and an image-only scanned PDF that triggers Vision fallback.

---

## Repository Structure

```text
contract-iq/
├── .github/workflows/ci.yml        # Automated pytest + Next.js build CI
├── Procfile                        # Docker-free Cloud Run Buildpacks entrypoint
├── requirements.txt                # Root Buildpacks dependency pointer
├── backend/
│   ├── mcp_server.py               # Optional stdio FastMCP server (Claude/Cursor/Gemini CLI)
│   ├── requirements-mcp.txt        # Optional MCP SDK dependency
│   ├── app/
│   │   ├── ai/                     # Feedback loop, calibration, MAD anomalies, semantic diff, context cache
│   │   ├── api/                    # /parse, /analyze, /deals, /rag, /ai, /mcp
│   │   ├── db/                     # schema.sql, schema_v2_pgvector.sql & async Supabase repo
│   │   ├── extractor/              # Gemini Flash/Pro extractor + context cache + few-shot feedback
│   │   ├── graph/                  # HITL workflow + 4-agent LangGraph audit pipeline
│   │   ├── parser/                 # PyMuPDF parser, bbox normalizer, Vision fallback router
│   │   ├── rag/                    # Chunker, embeddings, BM25+Vector+RRF retriever, store, cited QA
│   │   ├── schemas/                # Pydantic v2 contracts, evidence, validation & billing models
│   │   ├── validators/             # Deterministic math, date, conflict & Stripe config engine
│   │   ├── mcp_tools.py            # Shared 7 MCP tool implementations
│   │   ├── config.py               # Typed pydantic-settings config
│   │   ├── guardrails.py           # File limits, prompt-injection scanner & rate limiter
│   │   └── main.py                 # FastAPI app & CORS setup
│   ├── evals/                      # Synthetic PDF generator, 8 ground-truth JSONs, LLM judge & eval runner
│   └── tests/                      # 64 unit & integration tests
├── frontend/
│   └── src/
│       ├── app/                    # layout.tsx, globals.css (Light/Dark tokens), page.tsx
│       ├── components/             # Sidebar, Topbar, PdfViewer, BillingTruthCard, ConflictCard, VerifiedTerms, AiCopilotPanel
│       └── types/                  # TypeScript API types
└── sample_contracts/               # 12 synthetic B2B contract PDFs
```

---

## Local Quickstart

```bash
# 1. Backend API (port 8000)
cd backend
cp .env.example .env            # Add GEMINI_API_KEY (Supabase & Langfuse optional)
uv venv .venv --python 3.13
uv pip install --python .venv/bin/python --only-binary cryptography -r requirements.txt
PYTHONPATH=. .venv/bin/uvicorn app.main:app --reload --port 8000

# 2. Frontend UI (port 3000)
cd frontend
npm install && npm run dev
```

Run tests and evaluation:

```bash
# Full pytest suite (64 tests)
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests/ -v

# Regenerate synthetic PDFs + ground truth
backend/.venv/bin/python backend/evals/generate_synthetic_contracts.py

# Run live Gemini evaluation benchmark + LLM-as-a-Judge + regression gate
cd backend && PYTHONPATH=. .venv/bin/python evals/run_evals.py --with-judge --regression-gate

# Optional: run local stdio FastMCP server
pip install -r backend/requirements-mcp.txt
PYTHONPATH=backend backend/.venv/bin/python backend/mcp_server.py
```

---

## License

MIT — built for learning, experimentation, and AI Engineering portfolio showcase.
