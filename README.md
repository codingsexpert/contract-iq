# ContractIQ — AI-Powered Contract-to-Billing Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-HITL-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_API-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-06B6D4?style=flat-square&logo=tailwindcss&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-PostgreSQL-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![Langfuse](https://img.shields.io/badge/Langfuse-Observability-18181B?style=flat-square)
![Cloud Run](https://img.shields.io/badge/Google_Cloud_Run-4285F4?style=flat-square&logo=googlecloud&logoColor=white)
![Vercel](https://img.shields.io/badge/Vercel-000000?style=flat-square&logo=vercel&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-27_passing-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** with **clause-level bounding-box evidence**, **deterministic validation**, **cross-document conflict detection**, and **human-in-the-loop (HITL) approval**.

> **Core Principle:** LLMs extract unstructured commercial language; deterministic Python code validates math, dates, and cross-clause logic; humans approve before billing activation.

## Live Demo

- **Web App (Vercel):** https://contractiq-billing.vercel.app
- **API & Swagger Docs (GCP Cloud Run, scale-to-zero):** https://contractiq-api-1070451081350.us-central1.run.app/docs

---

## Architecture

```mermaid
flowchart TD
    A["PDF Upload / Sample Deal (MSA, Order Form, Amendment)"] --> B["Hybrid PyMuPDF Parser (text + tables + Vision fallback)"]
    B --> C["Gemini Extraction (Flash / Pro fallback chain)"]
    C --> D["Deterministic Quote-to-BBox Matcher (search_for)"]
    D --> E["Pure-Python Validator & Conflict Engine (MSA < Order Form < Amendment)"]
    E -->|"Math / Date error (max 1 retry)"| C
    E --> F["LangGraph HITL Interrupt (Side-by-Side PDF Review UI)"]
    F -->|"Approve / Edit / Reject"| G["Audit Log + Billing Schedule CSV + Stripe JSON"]
```

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js (TypeScript), Tailwind CSS, `react-pdf` (Vercel) |
| **Backend API** | FastAPI, Python 3.13 (GCP Cloud Run) |
| **Workflow Orchestration** | LangGraph (stateful branching, retry loops, HITL interrupts) |
| **PDF Parsing** | PyMuPDF (`fitz`) + Gemini Vision fallback |
| **AI Extraction & Reasoning** | Gemini API (Flash + Pro model tiering) + Pydantic v2 |
| **Database, Storage & Auth** | Supabase (PostgreSQL, Storage, Auth) |
| **Observability** | Langfuse Cloud |
| **Evaluation Suite** | Custom Python + `pytest` (Field F1, Numeric Exact Match, Citation Grounding) |

---

## Roadmap

- [x] Architecture & stack finalized
- [x] GitHub repository & GCP setup
- [x] **Phase 1:** Backend scaffold, Pydantic schemas, hybrid `PyMuPDF` parser, synthetic eval contracts
- [x] **Phase 2:** Deterministic validation/conflict engine & LangGraph workflow with HITL interrupts
- [x] **Phase 3:** Next.js side-by-side PDF evidence viewer & approval workflow UI
- [x] **Phase 4:** Eval benchmarks, Langfuse tracing, Cloud Run (Buildpacks, no Docker) + Vercel deployment

---

## Live Evaluation Benchmarks

Measured via `backend/evals/run_evals.py` across 4 synthetic B2B deals (7 PDFs) using live Gemini extraction with automatic model fallback (`gemini-3.5-flash-lite` / `gemini-3-flash-preview`), deterministic validation, and Langfuse event logging ([latest_benchmark.json](backend/evals/latest_benchmark.json)):

| Metric | Score |
| :--- | :--- |
| **Field Exact Match** | **97.67%** |
| **Numeric Exact Match** | **100.0%** |
| **Cross-Doc Conflict Recall** | **100.0%** |
| **Math Error Detection Recall** | **100.0%** |
| **Citation Grounding Rate (bbox)** | **100.0%** |

| Deal | Field Accuracy | Conflicts / Errors Caught | Retry | Latency |
| :--- | :--- | :--- | :--- | :--- |
| `acme_clean` | 100.0% | Clean (0) | 0 | 34.19s |
| `globex_conflict` | 100.0% | 4 conflicts (`effective_date`, `payment_terms_days`, `renewal_notice_days`, `total_contract_value`) | 0 | 24.77s |
| `initech_math_mismatch` | 100.0% | `line_items_sum_equals_arr` | 1 | 56.33s |
| `soylent_usage_tiers` | 90.9% | Clean (0) | 0 | 6.64s |

---

## Local Quickstart

```bash
# 1. Backend API (port 8000)
cd backend
PYTHONPATH=. .venv/bin/uvicorn app.main:app --reload --port 8000

# 2. Frontend UI (port 3000)
cd frontend
npm install && npm run dev
```

Run tests:

```bash
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests/ -v
```

---

## Planned Repository Structure

```text
contract-iq/
├── backend/            # FastAPI + LangGraph + PyMuPDF + validators + evals
├── frontend/           # Next.js + Tailwind + react-pdf review UI
└── sample_contracts/   # Synthetic demo B2B PDFs (clean + planted conflicts)
```
