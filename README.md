# ContractIQ — AI-Powered Contract-to-Billing Intelligence Platform

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** with **clause-level bounding-box evidence**, **deterministic validation**, **cross-document conflict detection**, and **human-in-the-loop (HITL) approval**.

> **Core Principle:** LLMs extract unstructured commercial language; deterministic Python code validates math, dates, and cross-clause logic; humans approve before billing activation.

## Live Demo

- **Web App (Vercel):** https://frontend-ebon-delta-k1krk5bh1x.vercel.app
- **API & Swagger Docs (GCP Cloud Run, scale-to-zero):** https://contractiq-api-1070451081350.us-central1.run.app/docs

---

## Architecture

```text
PDF Upload (MSA / Order Form / Amendment)
        │
        ▼
1. Hybrid Layout-Aware Parser
   PyMuPDF (text + tables + normalized bboxes)
   └── Gemini Vision fallback (scanned / messy pages)
        │
        ▼
2. Document Classifier & Hierarchy Resolver
   Orders documents: MSA < Order Form < Amendment
        │
        ▼
3. Section-Targeted Structured Extraction
   Gemini Flash / Pro + Pydantic v2 strict schema
   Every field returns: { value, quote, page, bbox_norm, confidence }
        │
        ▼
4. Deterministic Validation & Conflict Engine (Pure Python)
   • Math checks (line items vs TCV, annual vs monthly)
   • Date sanity checks (effective < end, renewal notice window)
   • Cross-document conflict detection (e.g., MSA Net 30 vs Order Form Net 60)
   • Self-correction retry loop (max 1 retry via Gemini Pro)
        │
        ▼
5. Human-in-the-Loop (HITL) Review Queue (LangGraph Interrupt)
   Side-by-side PDF viewer with highlighted bbox evidence
   Approve / Edit / Reject + full audit log
        │
        ▼
6. Billing Config Generator
   Structured billing schedule + Stripe/ERP-ready JSON export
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
