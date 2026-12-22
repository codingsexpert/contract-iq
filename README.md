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
![pytest](https://img.shields.io/badge/pytest-27_passing-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** with **clause-level bounding-box evidence**, **deterministic validation**, **cross-document conflict resolution**, and **human-in-the-loop (HITL) approval**.

> **Core Principle:** LLMs extract unstructured commercial language; deterministic Python code validates math, dates, and legal precedence; humans resolve conflicts and approve before billing activation — the original signed PDF is never altered.

## Live Demo

- **Web App (Vercel):** https://contractiq-billing.vercel.app
- **API & Swagger Docs (GCP Cloud Run, scale-to-zero):** https://contractiq-api-1070451081350.us-central1.run.app/docs

---

## Key Features

- **Hybrid PDF Parsing (`PyMuPDF` + Gemini Vision Fallback):** Extracts layout text blocks, structured pricing tables, and normalized `[0..1]` bounding boxes; automatically flags image-only/scanned pages or malformed tables for Vision fallback.
- **Parallel Multi-Document Extraction:** `ThreadPoolExecutor` parses and extracts MSAs, Order Forms, and Amendments concurrently using Gemini (`gemini-3.1-flash-lite` / `gemini-3-flash-preview`) with a reused client, `15s` per-attempt timeout, and automatic failover across timeouts and transient errors (`~7.5s` live upload end-to-end).
- **Deterministic Quote-to-BBox Grounding:** LLMs return exact verbatim quotes only; PyMuPDF `page.search_for()` maps them to tight phrase-level coordinates so reviewers see crisp `mix-blend-multiply` highlights without obscuring text.
- **Legal Precedence & Conflict Engine:** Pure-Python validator enforces `MSA < ORDER_FORM < AMENDMENT`, detects cross-document overrides, catches line-item math discrepancies (`qty × unit_price`, `sum(line_items) == ARR/TCV`), checks date sanity, and gates low-confidence fields (`< 0.80`).
- **Stateful LangGraph HITL Workflow:** Bounded self-correction retry (`max 1`) followed by `interrupt()` human review, supporting option selection, **custom manual overrides**, and **idempotent** approval/rejection (zero duplicate audit rows).
- **Production Guardrails & Security:** `%PDF-` magic-bytes check, `10 MB` file-size cap, `50`-page limit enforced before LLM calls, per-IP sliding-window rate limiting, XML-delimited prompt-injection detection, locked CORS, and Supabase Row Level Security (RLS).
- **Observability & Auditability:** Non-blocking Supabase persistence (`billing_configs`, `audit_logs`), Langfuse telemetry (`model`, `latency_ms`, `input_tokens`, `output_tokens`, `prompt_injection_hits`), CSV billing schedules, and Stripe/ERP-ready JSON export.
- **Human-Friendly Review Console:** Next.js 15 workspace with Light/Dark themes, equal-width precedence doc tabs, live `Final Billing Truth` summary card, `ConflictCard` decision flow, collapsible `Agreed across documents` accordions, zoomable PDF viewer with cached page rendering, and real-time review history.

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
    G -->|"Resolve / Custom Override / Idempotent Approve"| H["Async Supabase Audit Log + Billing Schedule CSV + Stripe JSON"]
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
| **Evaluation & CI** | Custom Python eval runner, `pytest` (27 passing), GitHub Actions CI |

---

## Evaluation Benchmarks

Measured via `backend/evals/run_evals.py` using live Gemini extraction with deterministic validation ([latest_benchmark.json](backend/evals/latest_benchmark.json)):

| Metric | Score |
| :--- | :--- |
| **Field Exact Match** | **97.67%** |
| **Numeric Exact Match** | **100.0%** |
| **Cross-Doc Conflict Recall** | **100.0%** |
| **Math Error Detection Recall** | **100.0%** |
| **Citation Grounding Rate (bbox)** | **100.0%** |

The synthetic benchmark suite in `sample_contracts/` and `backend/evals/ground_truth/` covers **8 deals (12 PDFs)**, including clean deals, multi-document overrides (MSA / Order Form / Amendment), line-item sum and `qty × unit_price` mismatches, tiered usage commitments, multi-year EUR quarterly contracts, and an image-only scanned PDF that triggers Vision fallback.

---

## Repository Structure

```text
contract-iq/
├── .github/workflows/ci.yml        # Automated pytest + Next.js build CI
├── Procfile                        # Docker-free Cloud Run Buildpacks entrypoint
├── requirements.txt                # Root Buildpacks dependency pointer
├── backend/
│   ├── app/
│   │   ├── api/                    # /parse, /analyze, /deals/{id}/approve, /samples, /audit
│   │   ├── db/                     # schema.sql (RLS) & async Supabase REST repository
│   │   ├── extractor/              # Gemini Flash/Pro extractor + Langfuse telemetry
│   │   ├── graph/                  # Parallel LangGraph workflow with HITL interrupt
│   │   ├── parser/                 # PyMuPDF parser, bbox normalizer, Vision fallback router
│   │   ├── schemas/                # Pydantic v2 contracts, evidence, validation & billing models
│   │   ├── validators/             # Deterministic math, date, conflict & Stripe config engine
│   │   ├── config.py               # Typed pydantic-settings config
│   │   ├── guardrails.py           # File limits, prompt-injection scanner & rate limiter
│   │   └── main.py                 # FastAPI app & CORS setup
│   ├── evals/                      # Synthetic PDF generator, 8 ground-truth JSONs & eval runner
│   └── tests/                      # 27 unit & integration tests (guardrails, Phases 1–4)
├── frontend/
│   └── src/
│       ├── app/                    # layout.tsx, globals.css (Light/Dark tokens), page.tsx
│       ├── components/             # Sidebar, Topbar, PdfViewer, BillingTruthCard, ConflictCard, VerifiedTerms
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
# Full pytest suite (27 tests)
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests/ -v

# Regenerate synthetic PDFs + ground truth
backend/.venv/bin/python backend/evals/generate_synthetic_contracts.py

# Run live Gemini evaluation benchmark
cd backend && PYTHONPATH=. .venv/bin/python evals/run_evals.py
```

---

## License

MIT — built for learning, experimentation, and AI Engineering portfolio showcase.
