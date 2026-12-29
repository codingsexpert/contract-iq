# ContractIQ

**AI-Powered Contract-to-Billing Intelligence Platform** — converts signed B2B contracts (MSAs, Order Forms, Amendments) into verified billing schedules, executive approval memos, and Stripe-ready JSON with **clause-level bounding-box evidence**, **deterministic validation**, an **autonomous read-only Copilot Agent**, and **human-in-the-loop (HITL) approval**.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=flat-square&logo=fastapi&logoColor=white)
![LangGraph](https://img.shields.io/badge/LangGraph-HITL_%2B_Agent-1C3C3C?style=flat-square&logo=langchain&logoColor=white)
![Gemini](https://img.shields.io/badge/Gemini_API-4285F4?style=flat-square&logo=googlegemini&logoColor=white)
![Next.js](https://img.shields.io/badge/Next.js-15-000000?style=flat-square&logo=nextdotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Supabase](https://img.shields.io/badge/Supabase-pgvector-3FCF8E?style=flat-square&logo=supabase&logoColor=white)
![AWS Live](https://img.shields.io/badge/AWS-EC2_%2B_Amplify-FF9900?style=flat-square&logo=amazonaws&logoColor=white)
![pytest](https://img.shields.io/badge/pytest-88_passing-0A9EDC?style=flat-square&logo=pytest&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?style=flat-square&logo=githubactions&logoColor=white)

---

## Live Deployment

| Service | URL | Stack |
| :--- | :--- | :--- |
| **Web App** | [contract-iq.amplify.app](https://contract-iq.amplify.app) | Next.js 15 static export on AWS Amplify Hosting |
| **API & Swagger** | [32.237.91.156.sslip.io/docs](https://32.237.91.156.sslip.io/docs) | FastAPI (`uvicorn` + `systemd`) on AWS EC2 + Caddy HTTP/2 HTTPS |
| **Health & Security** | [`/health`](https://32.237.91.156.sslip.io/health) · [`/api/v1/security/status`](https://32.237.91.156.sslip.io/api/v1/security/status) | Live guardrails, rate limits & event counters |
| **MCP Server** | `https://32.237.91.156.sslip.io/api/v1/mcp` | HTTP JSON-RPC 2.0 (**13 read-only tools**) |

> **Design Principle:** LLMs extract unstructured contract language; pure Python validates math, dates, and legal precedence (`Amendment > Order Form > MSA`); humans resolve conflicts and approve before billing activation — signed PDFs are never altered.

---

## Benchmarks

| Suite | Key Metrics |
| :--- | :--- |
| **Extraction** ([`latest_benchmark.json`](backend/evals/latest_benchmark.json)) | **97.67%** field exact match · **100%** numeric accuracy · **100%** conflict recall · **100%** math-error recall · **100%** bbox grounding |
| **Hybrid RAG** ([`latest_rag_ablation.json`](backend/evals/latest_rag_ablation.json)) | **0.9189** NDCG@5 · **1.00** Recall@3 · **1.00** Recall@5 (`pgvector` HNSW + BM25 + RRF, **11 deals / 65 chunks**) |
| **Copilot Agent** ([`agent_eval.py`](backend/evals/agent_eval.py), 10 cases) | **1.00** tool recall · **1.00** schema pass · **1.00** HITL action recall · **1.00** injection guard (`1.00` numeric deterministic / `0.70` live) |
| **Automated Tests** | **88 passed** (`pytest`, unit + integration + security + hardening) |

---

## Architecture

```mermaid
flowchart TD
    U["Next.js 15 Workspace (AWS Amplify)"] -->|"HTTPS / CORS"| G["Caddy HTTP/2 + FastAPI (AWS EC2)"]
    G --> S["Security Guardrails (PDF Checks, PII/Secret Redaction, Injection Block, Rate Limits)"]
    S --> P["Parallel Hybrid PyMuPDF Parser (Text, Tables, Vision Fallback)"]
    P --> E["Parallel Gemini Extraction (Flash/Pro Failover + Few-Shot Feedback)"]
    E --> B["Deterministic Quote-to-BBox Grounding (search_for)"]
    B --> V["Pure-Python Validator (MSA < Order Form < Amendment)"]
    V -->|"Math / Date Error (max 1 retry)"| E
    V --> H["LangGraph HITL Interrupt (Synced Side-by-Side Review)"]
    H -->|"Approve / Override / Re-Approve"| O["SHA-256 Audit Chain + SQLite + Supabase + Memo PDF + Stripe JSON"]
    B --> R["Hybrid RAG (pgvector HNSW + BM25 + RRF + Claim Verifier)"]
    B --> A["Copilot Agent (5-Step Loop, 13 Read-Only MCP Tools, Fact-Pinning)"]
    B --> M["Parallel 4-Agent Audit (Classifier -> Pricing + Legal -> Critic)"]
```

---

## Capabilities

| Pillar | What's Built |
| :--- | :--- |
| **Document AI & UX** | Single-open PyMuPDF parsing, Vision fallback, bbox highlighting, **Active PDF sync** (`ActiveDocCard` + `All deal / This PDF` toggle), eager PDF prefetching, 64-page PNG LRU cache, Light/Dark design tokens, formatted overrides (`$50,000`, `50k`, `Net 60`, `3.5%`, `34 months`), Re-Approve flow |
| **Agentic AI & MCP** | Bounded **5-step Gemini function-calling agent** with parallel tool batching, SSE live trace streaming, deterministic planner fallback, **fact-pinning guardrail**, HITL action proposal cards, and **13 read-only MCP tools** (`JSON-RPC 2.0` + stdio `FastMCP`) |
| **Hybrid RAG** | Contextual chunk headers, `gemini-embedding-001` (768-dim) with LRU cache, Supabase `pgvector` HNSW RPC, precomputed BM25 with B2B synonym expansion, pure **RRF**, 5-min TTL versioned answer cache, and claim-level numeric verification |
| **AI Reliability** | Parallel 4-agent LangGraph audit, active-learning few-shot feedback (Jaccard + doc-type ranked), leave-one-deal-out NLL temperature calibration (`Brier`/`ECE`), MAD anomaly detection, semantic clause diffing with billing-trap risk scan, LLM-as-a-Judge regression gate |
| **Finance & Ops** | Exact `Decimal` pro-rata mid-term amendments, multi-year ramp schedules, graduated/volume usage-tier simulator, Document Lineage Graph, 30/60/90-day Renewal Radar, XML-escaped ReportLab **Approval Memo PDF**, idempotent Stripe Sandbox sync, async ingestion queue with retries & DLQ |
| **Security & Guardrails** | Safe filenames, `%PDF-` magic bytes, 10 MB streaming cap (`413`), 50-page limit (`422`), `/Launch` + `/OpenAction + /JS` exploit blocking, **15-pattern prompt-injection blocking** before LLM calls, **7-type PII redaction** (Luhn cards, SSN, PAN, Aadhaar, IBAN, email/phone), API key/JWT masking, 14-field override allowlist, per-IP sliding-window rate limits, strict CORS, security headers |
| **Observability** | **Langfuse Cloud** extraction tracing (`model`, `latency_ms`, tokens, injection hits), local WAL **SQLite `ai_traces`** (`/api/v1/ai/traces`), `X-Request-ID` correlation, guardrail counters (`/api/v1/security/status`), **SHA-256 hash-chained audit ledger** (`/audit/verify`), Amazon CloudWatch logs |

---

## Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | Next.js 15 (`output: "export"`), TypeScript, modular CSS design tokens, Google Sans |
| **Backend** | Python 3.13, FastAPI, `uvicorn`, Pydantic v2, PyMuPDF, ReportLab |
| **AI & Agents** | Gemini API (`gemini-3.1-flash-lite`, `gemini-3-flash-preview`, `gemini-3.1-pro-preview`, `gemini-embedding-001`), LangGraph, MCP (`FastMCP` + JSON-RPC 2.0) |
| **Data & Vector** | Supabase PostgreSQL (`pgvector` HNSW + RLS), WAL SQLite, Atomic Local Object Store |
| **Cloud & CI** | AWS EC2 (Amazon Linux 2023 + `systemd` + Caddy HTTPS), AWS Amplify Hosting, GitHub Actions (`pytest` + `next build`), Langfuse |

---

## Project Structure

```text
contract-iq/
├── .github/workflows/ci.yml        # Automated pytest + Next.js build CI
├── amplify.yml                     # AWS Amplify Hosting config (frontend -> out/)
├── docs/AWS_DEPLOYMENT.md          # Scaling blueprint (S3, RDS pgvector, SQS, Bedrock)
├── backend/
│   ├── app/
│   │   ├── ai/                     # Feedback loop, calibration, anomalies, diff, cache, LLM router
│   │   ├── api/                    # /parse, /analyze, /deals, /rag, /ai, /mcp, /finance
│   │   ├── db/                     # SQL schemas (v1/v2 pgvector/v3 hybrid) & Supabase repo
│   │   ├── exports/                # ReportLab executive Approval Memo PDF
│   │   ├── extractor/              # Gemini Flash/Pro extractor + PII-safe prompts
│   │   ├── finance/                # Pro-rata, ramp, usage tiers, lineage & renewal radar
│   │   ├── graph/                  # HITL workflow, 4-agent audit & Copilot Agent
│   │   ├── ingestion/              # Async queue with idempotency, retries & DLQ
│   │   ├── integrations/           # Stripe Sandbox sync (Idempotency-Key)
│   │   ├── parser/                 # PyMuPDF parser, bbox grounding & Vision fallback
│   │   ├── rag/                    # Chunker, LRU embedder, BM25+Vector+RRF, verifier
│   │   ├── security/               # SHA-256 hash-chained audit ledger
│   │   ├── storage/                # WAL SQLite & atomic object store
│   │   ├── validators/             # Deterministic math/conflict engine & override parsers
│   │   ├── guardrails.py           # PDF checks, PII/secret redaction, injection block, rate limits
│   │   ├── mcp_tools.py            # 13 shared read-only MCP tools
│   │   └── main.py                 # FastAPI app, security headers, CORS & /security/status
│   ├── evals/                      # Benchmarks, RAG ablation, LLM judge & agent eval
│   ├── tests/                      # 88 automated unit, integration & security tests
│   └── mcp_server.py               # Optional stdio FastMCP server
├── frontend/src/
│   ├── app/                        # layout.tsx, error.tsx, page.tsx
│   ├── components/
│   │   ├── layout/                 # Sidebar, Topbar, icons
│   │   ├── review/                 # PdfViewer, ActiveDocCard, BillingTruthCard, ConflictCard, VerifiedTerms, LineItemsCard, BillingPlanTab, ExportJsonTab, AuditHistoryTab
│   │   ├── ai/                     # AiCopilotPanel, AgentTab, RagTab, RisksDiffTabs, MultiAgentTab, FormattedText
│   │   └── finance/                # FinanceToolsPanel, CalculatorsTabs, PortfolioOpsTabs
│   ├── hooks/                      # useDealWorkspace, useKeyboardNav
│   ├── lib/                        # api.ts, format.ts, deal-helpers.ts
│   ├── styles/                     # tokens.css, workspace.css, panels.css, responsive.css
│   └── types/                      # contract.ts, finance.ts
└── sample_contracts/               # 12 synthetic B2B contract PDFs
```

---

## Local Quickstart

```bash
# Backend (http://localhost:8000)
cd backend
cp .env.example .env            # Add GEMINI_API_KEY (Supabase & Langfuse optional)
uv venv .venv --python 3.13
uv pip install --python .venv/bin/python --only-binary cryptography -r requirements.txt
PYTHONPATH=. .venv/bin/uvicorn app.main:app --reload --port 8000

# Frontend (http://localhost:3000)
cd frontend
npm install && npm run dev
```

### Verification Commands

```bash
PYTHONPATH=backend backend/.venv/bin/pytest backend/tests/ -q
PYTHONPATH=backend backend/.venv/bin/python backend/evals/agent_eval.py
cd frontend && npm run typecheck && npm run build
```

---

## AWS Production Setup (Docker-Free)

- **Backend (AWS EC2, Amazon Linux 2023):** `python3.11` venv + `uvicorn` managed by `systemd` (`contractiq.service`) behind **Caddy** reverse proxy (`32.237.91.156.sslip.io`, auto Let's Encrypt HTTP/2 HTTPS).
- **Frontend (AWS Amplify Hosting):** Connected to `main` (`Root directory: frontend`, `Output directory: out`, `NEXT_PUBLIC_API_URL=https://32.237.91.156.sslip.io`).
- **Update Backend on EC2:**
  ```bash
  cd /opt/contract-iq && git pull origin main && sudo systemctl restart contractiq
  ```
- **Future Scaling Blueprint:** See [`docs/AWS_DEPLOYMENT.md`](docs/AWS_DEPLOYMENT.md) for S3 Object Lock, RDS `pgvector`, SQS + DLQ, and Amazon Bedrock failover.

---

## License

MIT — built for learning, experimentation, and AI Engineering portfolio showcase.
