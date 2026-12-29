# ContractIQ — AI-Powered Contract-to-Billing Intelligence Platform

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-HITL_%2B_Agent-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_API-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![Pydantic](https://img.shields.io/badge/Pydantic_v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-pgvector-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![Langfuse](https://img.shields.io/badge/Langfuse-Observability-18181B?style=flat-square)
![AWS Live](https://img.shields.io/badge/AWS-Live_(EC2_%2B_Amplify)-FF9900?style=flat-square&logo=amazonaws&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-88_passing-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![GitHub Actions](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** with **clause-level bounding-box evidence**, **deterministic math validation**, **cross-document conflict resolution**, an **autonomous read-only Finance Copilot Agent**, and **human-in-the-loop (HITL) approval**.

> **Core Principle:** LLMs extract unstructured commercial language; deterministic Python code validates math, dates, and legal precedence (`Amendment > Order Form > MSA`); humans resolve conflicts and approve before billing activation — the original signed PDF is never altered.

## Live Deployment (AWS — Docker-Free)

- **Frontend (AWS Amplify Hosting):** [https://contract-iq.amplify.app](https://contract-iq.amplify.app)
- **Backend API (AWS EC2 + Caddy Auto-HTTPS):** [https://32.237.91.156.sslip.io](https://32.237.91.156.sslip.io) · [Swagger Docs](https://32.237.91.156.sslip.io/docs)
- **Health & Security Telemetry:** [`/health`](https://32.237.91.156.sslip.io/health) · [`/api/v1/security/status`](https://32.237.91.156.sslip.io/api/v1/security/status)
- **MCP Server (13 Tools):** `https://32.237.91.156.sslip.io/api/v1/mcp`
- **Scaling Blueprint:** [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md) (S3 Object Lock, RDS `pgvector`, SQS + DLQ, optional Bedrock failover).

---

## Key Features

### Document Intelligence & Review Workspace
- **Hybrid PDF Parsing (`PyMuPDF` + Gemini Vision Fallback):** Single-open document parsing extracts layout text blocks, pricing tables, and normalized `[0..1]` bounding boxes; automatically flags image-only/scanned pages or malformed tables for Vision fallback.
- **Parallel Multi-Document Extraction:** `ThreadPoolExecutor` extracts MSAs, Order Forms, and Amendments concurrently via Gemini (`gemini-3.1-flash-lite` / `gemini-3-flash-preview` / `gemini-3.1-pro-preview`) with client reuse, failover, and context caching.
- **Deterministic Quote-to-BBox Grounding:** LLMs emit verbatim quotes only; PyMuPDF `page.search_for()` maps them to crisp phrase-level bounding boxes with `mix-blend-multiply` highlights.
- **Synced Side-by-Side Workspace (Next.js 15):**
  - Clean `212px` labeled Sidebar, Light/Dark design tokens, frosted sticky header/footer, shimmer loading, and lazy-loaded secondary tabs (`/` `17 kB`, First Load JS `120 kB`).
  - **Active PDF Sync (`ActiveDocCard`):** Clicking `Amendment`, `Order Form`, or `MSA` instantly syncs extracted term chips, evidence quotes, line items, and an `All deal | This PDF` filter toggle.
  - **Instant PDF Rendering:** Eager prefetch of sibling docs/pages, Safari/Chrome cache-race fix, and bounded 64-page in-memory PNG LRU cache for uploaded PDFs.
  - **Human-Friendly Overrides:** Accepts formatted edits (`$50,000`, `50k`, `Net 60`, `30 days notice`, `34 months`, `3.5%`, `Semi-Annual`, `Yes`/`No`) with safe `422` validation and full **Re-Approve Changes** support on both sample and uploaded deals.

### AI Engineering & Agentic Capabilities
- **Autonomous Finance Copilot Agent (`/api/v1/ai/agent`, `/agent/stream`):**
  - Bounded Gemini native function-calling loop (`max_steps <= 5`, parallel tool batching) over **13 strictly read-only MCP tools**, with deterministic planner fallback and SSE live step streaming.
  - **Fact-Pinning Guardrail (`_pin_facts_from_tools`):** Deterministically pins `overall_status`, conflict/renewal/audit severities, and pro-rata catch-up math before rendering structured report cards.
  - **HITL Action Proposals:** Never executes writes autonomously — emits explicit approval cards (`Preview Stripe Sync`, `Download Memo PDF`, `Open Finance Calculators`).
- **Hybrid RAG + `pgvector` HNSW (`/api/v1/rag/*`):**
  - Contextual clause headers (`[Deal | Doc | Rank | Page | Section]`), bounded `OrderedDict` LRU embedding cache (`gemini-embedding-001`, 768-dim), precomputed `BM25Index` with B2B synonym expansion, Supabase `pgvector` HNSW RPC, pure **Reciprocal Rank Fusion (RRF)**, 5-min TTL versioned answer cache, and **claim-level grounding verifier** (`claim_support_rate`, `unsupported_claims`).
- **Parallel 4-Agent LangGraph Audit (`/api/v1/ai/multi-agent/{id}`):** Fan-out/fan-in pipeline (`classifier → [pricing_table || legal_risk] → critic_verifier`) with faithfulness scoring.
- **Active Learning, Calibration, Anomalies & Semantic Diff (`/api/v1/ai/*`):**
  - Jaccard + doc-type-ranked few-shot feedback store (`extraction_feedback`), cold-start hydration, leave-one-deal-out NLL temperature calibration (`Brier`, `ECE`), MAD Modified Z-Score anomaly detection, and semantic clause redlining with billing-trap risk scanning.
  - Local SQLite observability table (`ai_traces`) accessible via `GET /api/v1/ai/traces`.
- **MCP Server (`/api/v1/mcp` & `backend/mcp_server.py`):** Exposes **13 read-only tools** (`list_deals`, `get_billing_terms`, `get_open_conflicts`, `ask_contracts`, `get_deal_risks_and_anomalies`, `get_clause_diff`, `run_multi_agent_audit`, `simulate_prorata`, `simulate_ramp`, `simulate_usage`, `get_document_lineage`, `get_renewal_radar`, `verify_audit_chain`) over HTTP JSON-RPC 2.0 and optional stdio `FastMCP`.

### Finance Engine, Auditability & Exports
- **Exact `Decimal` Calculators (`/api/v1/finance/*`):** Mid-term pro-rata amendment billing, multi-year ramp schedules, graduated/volume usage-tier invoices with minimum commitment true-up, Document Lineage Graph, and 30/60/90-day Renewal Radar.
- **Tamper-Evident Audit & Durability:** SHA-256 hash-chained audit ledger (`/audit/verify`), WAL-mode SQLite local store + atomic local object storage, async ingestion queue with idempotency/retries/DLQ (`/api/v1/jobs`), XML-escaped ReportLab **Approval Memo PDF** (`/memo.pdf`), and **Stripe Sandbox** sync with canonical `Idempotency-Key` headers (dry-run preview without `sk_test_...`).

### Security & Guardrails (`/api/v1/security/status`)
- **Upload Hardening:** Safe filename check (blocks `../`, null bytes, CRLF), `.pdf` extension, `%PDF-` magic bytes, `10 MB` streaming size cap (`413` on both `/analyze` and `/analyze/stream`), `50`-page limit (`422`), and raw PDF `/Launch` / `/OpenAction + /JavaScript` exploit blocking (`400`).
- **Prompt-Injection & Jailbreak Defense:** 15 adversarial patterns, zero-width/control Unicode stripping, XML fence tag neutralization, and **active blocking before LLM forwarding** in both RAG and Copilot Agent (`guardrail-blocked`, `0` tools run).
- **PII & Secret Redaction:** Luhn-checked credit cards, SSN, PAN, Aadhaar, emails, phones, and IBAN masked automatically before LLM calls (while preserving contract dollar figures and dates); API keys (`AIza...`, `sk-...`, `AKIA...`), JWTs, and private keys masked on inputs and outputs.
- **Bad-Data & Rate-Limit Controls:** Explicit 14-field override allowlist (`ALLOWED_OVERRIDE_FIELDS`), scalar/length bounds, thread-safe per-IP sliding-window rate limits (`429 + Retry-After`) across every write/LLM/finance/MCP route, strict CORS, security HTTP headers (`nosniff`, `DENY`/`SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy`, `X-Request-ID`, `Cache-Control: no-store`), and safe global error handling.

---

## Architecture

```mermaid
flowchart TD
    A["PDF Upload / Sample Deal (MSA, Order Form, Amendment)"] --> B["Security Guardrails (PDF checks, PII/secret redaction, injection block, rate limit)"]
    B --> C["Parallel Hybrid PyMuPDF Parser (text + tables + Vision fallback)"]
    C --> D["Parallel Gemini Extraction (Flash/Pro failover + few-shot feedback)"]
    D --> E["Deterministic Quote-to-BBox Matcher (search_for)"]
    E --> F["Pure-Python Validator & Conflict Engine (MSA < Order Form < Amendment)"]
    F -->|"Math / Date error (max 1 retry)"| D
    F --> G["LangGraph HITL Interrupt (Synced Side-by-Side Review UI)"]
    G -->|"Formatted Override / Re-Approve / Idempotent Approve"| H["SHA-256 Audit Chain + SQLite + Supabase + Memo PDF + Stripe Preview"]
    E --> I["Hybrid RAG (pgvector HNSW + BM25 + RRF + Claim Verifier)"]
    E --> J["Copilot Agent (13 Read-Only MCP Tools, Fact-Pinning, HITL Proposals)"]
    E --> K["Parallel 4-Agent Audit (Classifier -> [Pricing || Legal Risk] -> Critic)"]
```

---

## Tech Stack

| Layer | Technology |
| :--- | :--- |
| **Frontend** | Next.js 15 (App Router), TypeScript, modular CSS design tokens (Light/Dark), Google Sans |
| **Backend API** | FastAPI, Python 3.13, `uvicorn`, `reportlab` (PDF memo) |
| **Orchestration** | LangGraph (HITL `interrupt()`, bounded retries, 4-agent parallel audit) + native Gemini function-calling agent |
| **PDF & Extraction** | PyMuPDF (`pymupdf`), Gemini API (`gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-3.1-pro-preview`), Pydantic v2 |
| **RAG & Protocols** | Hybrid BM25 + Gemini `gemini-embedding-001` (768-dim) + RRF + `pgvector` HNSW, MCP (`FastMCP` + JSON-RPC 2.0, 13 tools) |
| **Persistence** | Local WAL SQLite + Atomic Object Store; optional Supabase PostgreSQL (`pgvector` + RLS) |
| **Security & Evals** | Zero-dependency guardrails, Langfuse observability, LLM-as-a-Judge, RAG ablation, Agent eval, `pytest` (**88 passing**), GitHub Actions CI |
| **Cloud Target** | AWS App Runner / ECS Fargate (backend container) + AWS Amplify Hosting (frontend) |

---

## Evaluation Benchmarks

### Extraction Accuracy ([`latest_benchmark.json`](backend/evals/latest_benchmark.json))

| Metric | Score |
| :--- | :--- |
| **Field Exact Match** | **97.67%** |
| **Numeric Exact Match** | **100.0%** |
| **Cross-Doc Conflict Recall** | **100.0%** |
| **Math Error Detection Recall** | **100.0%** |
| **Citation Grounding Rate (bbox)** | **100.0%** |

### Hybrid RAG Ablation ([`latest_rag_ablation.json`](backend/evals/latest_rag_ablation.json), 20 Queries, 51 Chunks)

| Strategy | Recall@3 | Recall@5 | MRR | NDCG@5 |
| :--- | :--- | :--- | :--- | :--- |
| `BM25 Only` | `1.00` | `1.00` | `0.9000` | `0.9121` |
| `Vector Only` | `0.95` | `0.95` | `0.8917` | `0.8950` |
| **`Hybrid RRF` (selected)** | **`1.00`** | **`1.00`** | **`0.8917`** | **`0.9189`** |

### Copilot Agent Eval ([`agent_eval.py`](backend/evals/agent_eval.py), 10 Golden Cases)

| Mode | Tool Recall | Schema Pass | HITL Action Recall | Injection Guard | Numeric Exact Match |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Deterministic Planner** | **`1.00`** | **`1.00`** | **`1.00`** | **`1.00`** | **`1.00`** |
| **Live Gemini Function Calling** | **`1.00`** | **`1.00`** | **`1.00`** | **`1.00`** | `0.70` |

*Prompt-injection test case is blocked before any tool or LLM call (`model_used: "guardrail-blocked"`, `steps: 0`).*

---

## Repository Structure

```text
contract-iq/
├── .github/workflows/ci.yml        # Automated pytest + Next.js build CI
├── apprunner.yaml                  # AWS App Runner Python 3.11 config (Docker-free, repo root)
├── amplify.yml                     # AWS Amplify Hosting build config (frontend)
├── docs/AWS_DEPLOYMENT.md          # Full AWS target architecture blueprint
├── backend/
│   ├── mcp_server.py               # Optional stdio FastMCP server (13 tools)
│   ├── app/
│   │   ├── ai/                     # Feedback loop, NLL calibration, MAD anomalies, semantic diff, cache, LLM router
│   │   ├── api/                    # /parse, /analyze, /deals, /rag, /ai, /mcp, /finance, /security/status
│   │   ├── db/                     # schema.sql, schema_v2_pgvector.sql, schema_v3_hybrid_sql.sql & Supabase repo
│   │   ├── exports/                # XML-escaped ReportLab executive memo PDF
│   │   ├── extractor/              # Gemini Flash/Pro extractor + context cache + PII-safe prompts
│   │   ├── finance/                # Pro-rata, ramp, usage-tier calculators, lineage graph & renewal radar
│   │   ├── graph/                  # HITL workflow, 4-agent audit & modular Copilot Agent (schemas/grounding/agent)
│   │   ├── ingestion/              # Async ThreadPoolExecutor queue with idempotency, retries & DLQ
│   │   ├── integrations/           # Stripe Sandbox sync with canonical Idempotency-Key
│   │   ├── parser/                 # PyMuPDF parser, bbox grounding & Vision fallback router
│   │   ├── rag/                    # Contextual chunker, LRU embedder, BM25+Vector+RRF, claim verifier
│   │   ├── schemas/                # Pydantic v2 contracts, evidence, validation & billing models
│   │   ├── security/               # SHA-256 hash-chained audit ledger
│   │   ├── storage/                # WAL SQLite store & atomic local object store
│   │   ├── validators/             # Deterministic math, conflict engine & formatted human override parsers
│   │   ├── guardrails.py           # PDF checks, PII/secret redaction, injection block, allowlist & rate limits
│   │   ├── mcp_tools.py            # 13 shared read-only MCP tools
│   │   ├── config.py               # Typed pydantic-settings config
│   │   └── main.py                 # FastAPI app, security headers, strict CORS & global error handler
│   ├── evals/                      # Synthetic generator, ground truth, RAG ablation, LLM judge & agent eval
│   └── tests/                      # 88 automated unit, integration, security & hardening tests
├── frontend/
│   └── src/
│       ├── app/                    # layout.tsx, error.tsx, page.tsx
│       ├── components/
│       │   ├── layout/             # Sidebar, Topbar, icons
│       │   ├── review/             # PdfViewer, ActiveDocCard, BillingTruthCard, ConflictCard, VerifiedTerms, LineItemsCard, BillingPlanTab, ExportJsonTab, AuditHistoryTab
│       │   ├── ai/                 # AiCopilotPanel, AgentTab, RagTab, RisksDiffTabs, MultiAgentTab, FormattedText
│       │   └── finance/            # FinanceToolsPanel, CalculatorsTabs, PortfolioOpsTabs
│       ├── hooks/                  # useDealWorkspace, useKeyboardNav
│       ├── lib/                    # api.ts, format.ts, deal-helpers.ts
│       ├── styles/                 # tokens.css, workspace.css, panels.css, responsive.css
│       └── types/                  # contract.ts, finance.ts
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

Verify tests, evals, and production build:

```bash
# Full pytest suite (88 tests)
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests/ -q

# Copilot Agent evaluation (deterministic)
PYTHONPATH=backend backend/.venv/bin/python backend/evals/agent_eval.py

# Frontend typecheck & production build
cd frontend && npm run typecheck && npm run build
```

---

## Deploying to AWS (Docker-Free: App Runner + Amplify)

1. **Backend (AWS App Runner):** Connect this GitHub repo in App Runner, select **Source code repository** (no Docker!), keep source directory at `/` (repo root — uses [`apprunner.yaml`](apprunner.yaml) so `sample_contracts/` is bundled), port `8000`, health check `/health`, and configure secrets (`GEMINI_API_KEY`, `SUPABASE_*`, `ALLOWED_ORIGINS`).
2. **Frontend (AWS Amplify Hosting):** Connect this repo in Amplify (auto-detects [`amplify.yml`](amplify.yml)), set `NEXT_PUBLIC_API_URL` to your App Runner HTTPS URL, and deploy.
3. **Post-Deploy:** Update `ALLOWED_ORIGINS` on App Runner to your Amplify URL and set a **`$5` monthly AWS Budget Alert**.

Full production scaling blueprint (S3 Object Lock, RDS `pgvector`, SQS + DLQ, Bedrock failover) is in [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md).

---

## License

MIT — built for learning, experimentation, and AI Engineering portfolio showcase.
