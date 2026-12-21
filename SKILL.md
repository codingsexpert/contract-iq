---
name: contract-iq
description: Architecture, engineering rules, data schemas, validation invariants, deployment guardrails, and phase-by-phase build playbook for ContractIQ (AI-Powered Contract-to-Billing Intelligence Platform).
---

# ContractIQ — Project Engineering Skill

## 1. Mission & Core First Principles

ContractIQ converts signed B2B contracts (MSAs, Order Forms, Amendments) into **verified, audit-ready billing configurations** before anything touches a billing system.

Always enforce these 5 invariants:

1. **Evidence-First Extraction:** Every extracted commercial term MUST include clause-level provenance (`source_doc_id`, `doc_type`, `page_number`, `bbox_norm`, `verbatim_quote`, `confidence`). Never store ungrounded values.
2. **Probabilistic AI vs. Deterministic Code:**
   - **LLM (Gemini) does:** language understanding, section identification, structured field extraction, conflict explanation.
   - **Pure Python does:** math verification, date sanity checks, quote-to-bbox coordinate matching, cross-document conflict detection, override precedence.
3. **Never Trust LLMs with Pixel Coordinates:** The LLM returns the exact `verbatim_quote`; a deterministic matcher locates that quote in `PyMuPDF` output and attaches normalized `[x0, y0, x1, y1]` coordinates (`0.0` to `1.0`).
4. **Human-in-the-Loop (HITL) Before Activation:** Finance must review, optionally edit/override, and explicitly approve any billing configuration. Every decision writes an immutable audit log entry.
5. **Measurable Quality (Evals First):** Maintain a synthetic benchmark dataset of clean contracts, multi-document overrides, math mismatches, and tiered usage tables. Track field-level F1, numeric exact-match accuracy, and citation grounding rate.

---

## 2. Locked Technology Stack

| Layer | Choice | Why |
| :--- | :--- | :--- |
| **Backend API** | Python 3.13 + **FastAPI** | Industry-standard AI backend; native Pydantic v2 support. |
| **Workflow Orchestration** | **LangGraph** | Stateful branching, bounded retries, native HITL interrupts. |
| **PDF Parsing** | **`PyMuPDF` (`fitz`)** + **Gemini Vision fallback** | Low RAM, fast C engine, exact bboxes, built-in `find_tables()`, instant PNG rendering for hard pages. Avoid heavy PyTorch parsers (Docling/Marker) on free-tier containers. |
| **AI Models** | **Gemini API** (`Flash` + `Pro` tiering) | `Flash` for classification & straightforward terms; `Pro` for complex pricing tables, multi-doc reasoning, and self-correction retries. |
| **Structured Output** | **Pydantic v2** | Strict schema validation and JSON serialization. |
| **DB / Storage / Auth** | **Supabase** (PostgreSQL + Storage + Auth) | Managed Postgres (with optional `pgvector` in V2), PDF object storage, reviewer Auth. |
| **Observability** | **Langfuse Cloud** | Per-contract token usage, latency, cost, and step-level traces. |
| **Frontend** | **Next.js (TypeScript) + Tailwind + `react-pdf`** | Side-by-side PDF highlight viewer + editable HITL approval form. |
| **Deployment** | **Vercel** (Frontend) + **GCP Cloud Run** (Backend) | Scale-to-zero (`min-instances=0`), low cost, strong production signal. |
| **Package Manager** | **`uv`** (fallback: `python3 -m venv`) | Fast, reproducible Python environments. |

> **Supabase Checkpointer Note:** When wiring LangGraph `PostgresSaver`, use Supabase's **Direct / Session Pooler** URL (avoid Transaction Pooler port `6543`, which breaks prepared statements).

---

## 3. Repository Structure

```text
contract-iq/
├── SKILL.md                     # This engineering playbook
├── README.md                    # Public overview, architecture diagram, benchmarks
├── .gitignore
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI app + /health + API routers
│   │   ├── config.py            # pydantic-settings env config
│   │   ├── schemas/             # Pydantic v2 models (contract, evidence, billing)
│   │   ├── parser/              # PyMuPDF parser, bbox normalizer, Vision fallback router
│   │   ├── validators/          # Pure Python math, date, conflict & precedence engine
│   │   ├── graph/               # LangGraph state, nodes, conditional edges, HITL pause
│   │   ├── db/                  # SQLAlchemy models + Supabase storage/auth helpers
│   │   └── api/                 # REST endpoints (parse, analyze, review, approve, export)
│   ├── evals/
│   │   ├── generate_synthetic_contracts.py
│   │   ├── ground_truth/        # Expected JSON outputs per deal/contract
│   │   └── run_evals.py         # F1, numeric exact match, grounding score runner
│   ├── tests/                   # pytest unit & integration tests
│   ├── Dockerfile               # Lightweight Cloud Run container
│   ├── .env.example             # Template (never commit real secrets)
│   └── requirements.txt
├── frontend/                    # Next.js + Tailwind + react-pdf (Phase 3)
└── sample_contracts/            # Synthetic demo B2B PDFs (clean + conflict + math error)
```

---

## 4. Document Hierarchy & Conflict Rules

When multiple documents belong to the same `deal_id`, apply strict legal precedence (lowest to highest):

```text
MSA (1)  <  ORDER_FORM (2)  <  AMENDMENT (3)
```

Rules for deterministic conflict detection:
1. **Cross-Document Override vs. Conflict:**
   - If a higher-precedence document explicitly specifies a different value (e.g., MSA says `NET_30`, Order Form says `NET_60`), flag status as `CONFLICT` with `conflict_note` citing **both** documents, values, and page numbers — and suggest the higher-precedence value as `recommended_value` for human approval.
   - Never silently discard the overridden clause.
2. **Numeric / Math Invariants:**
   - `abs(sum(line_items.annual_amount) - annual_recurring_revenue) <= 0.01`
   - `abs(unit_price * quantity - annual_amount) <= 0.01` (when billing cycle is annual; scale appropriately for monthly/quarterly)
   - `total_contract_value` must align with `annual_recurring_revenue * term_years` (tolerance `$0.01` or `1%` rounding warning).
3. **Date Invariants:**
   - `end_date > effective_date`
   - If `auto_renew == true`, `renewal_notice_days` should be present (`> 0` and `< 365`).
4. **Mandatory Billing Fields:**
   - Flag missing critical fields: `customer_name`, `effective_date`, `billing_cycle`, `payment_terms_days`, `currency`, `total_contract_value` (or `line_items`).
5. **Confidence Threshold:**
   - Any extracted field with `confidence < 0.80` is automatically routed to `NEEDS_REVIEW` (`LOW_CONFIDENCE`).

---

## 5. Hybrid PDF Parsing Policy

For every page in a PDF:
1. Extract text blocks, word spans, and tables with **`PyMuPDF` (`fitz`)**.
2. Normalize all bounding boxes to `[0.0, 1.0]` using `(x0/width, y0/height, x1/width, y1/height)` so frontend `react-pdf` highlights stay aligned across zoom levels and screen sizes.
3. Mark `needs_vision_fallback = True` (with explicit `fallback_reasons`) when:
   - `char_count < 50` (likely scanned / image-only page), OR
   - Pricing indicators (`$`, `USD`, `annual`, `tier`, `per seat`, `per user`) appear in dense text without a clean parsed table, OR
   - Parsed table has suspiciously high empty/merged cell ratio (`> 60%`).
4. Only send flagged pages to **Gemini Vision** (rendered via `render_page_to_png_bytes()`), keeping token cost and latency low.

---

## 6. Data Model (Supabase PostgreSQL)

1. **`contracts`** — `id`, `deal_id`, `filename`, `doc_type`, `precedence_rank`, `storage_path`, `status` (`UPLOADED`, `PROCESSING`, `NEEDS_REVIEW`, `APPROVED`, `REJECTED`), `risk_score`, `created_at`.
2. **`extracted_terms`** — `id`, `contract_id`, `field_name`, `value_json`, `evidence_quote`, `page_number`, `bbox_norm`, `confidence`, `status` (`VALID`, `CONFLICT`, `LOW_CONFIDENCE`, `MISSING`, `HUMAN_OVERRIDDEN`), `conflict_note`, `human_override_json`.
3. **`billing_configs`** — `id`, `deal_id`, `schedule_json`, `stripe_payload_json`, `approved_by`, `approved_at`.
4. **`audit_logs`** — `id`, `deal_id`, `contract_id`, `field_name`, `old_value`, `new_value`, `action` (`APPROVE`, `EDIT`, `REJECT`), `actor`, `created_at`.

---

## 7. Security, Secrets & GCP Guardrails

- **GCP Project:** `project-314253cb-6893-4bb6-b60`
- **Cloud Run defaults:** Always deploy with `--min-instances=0` (scale-to-zero) to stay within free tier / preserve `$300` trial credit.
- **No static SA keys:** Use `gcloud auth application-default login` locally and an attached least-privilege service account on Cloud Run.
- **Secrets:** Keep `GEMINI_API_KEY`, `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `LANGFUSE_*` in local `.env` (gitignored) and GCP Secret Manager / Cloud Run secrets in production. Never commit `.env` or tokens.
- **API Key Hygiene:** Restrict Gemini API key in GCP Console to only the required API.

---

## 8. Git & Commit Discipline

Use **Conventional Commits** at the end of every phase (or logical milestone):

- `feat(phase-1): ...` — new functionality
- `test(phase-1): ...` — unit/eval tests
- `chore: ...` — repo setup, config, dependencies
- `docs: ...` — README / SKILL.md updates
- `fix(...): ...` — bug fixes

Rules:
1. Run `pytest` (and frontend typecheck/build in Phase 3+) **before** every commit.
2. Verify `git status` shows no `.env`, `.venv`, keys, or temp files.
3. Push to `origin main` after each verified phase.

---

## 9. Phase-by-Phase Roadmap & Definition of Done

- **Phase 1 — Foundation & Hybrid Parser (Current)**
  - `backend/` scaffold (`requirements.txt`, `.env.example`, `config.py`, FastAPI `/health` + `/api/v1/parse`)
  - Pydantic v2 contract, evidence, line item, and parsed document schemas
  - Hybrid `PyMuPDF` parser + normalized bboxes + quote-to-bbox matcher + Vision fallback flagging + PNG renderer
  - Synthetic B2B PDF dataset (clean MSA/Order Form, conflicting MSA/Order Form/Amendment, math mismatch, usage tiers) + ground-truth JSON
  - Passing `pytest` suite committed & pushed

- **Phase 2 — AI Extraction, Deterministic Validator & LangGraph**
  - Gemini Flash/Pro structured extraction client (`google-genai` SDK) + Vision fallback call
  - Pure Python validation & cross-document conflict engine
  - LangGraph stateful workflow with bounded self-correction retry + HITL interrupt
  - Eval runner scoring Field F1, Numeric Exact Match, and Citation Grounding

- **Phase 3 — Full-Stack HITL Review UI + Supabase Integration**
  - Supabase schema migrations + PDF storage upload + reviewer auth + audit log persistence
  - Next.js + Tailwind + `react-pdf` side-by-side viewer with clickable bbox highlights
  - Approve / Edit / Reject controls + Stripe/ERP-ready billing JSON export
  - Pre-loaded sample deals so recruiters can test in 1 click

- **Phase 4 — Observability, Evaluation Dashboard & Live Deployment**
  - Langfuse tracing on every LLM node (latency, tokens, cost)
  - Model comparison benchmarks in `README.md`
  - Dockerized FastAPI deployed to GCP Cloud Run (`min-instances=0`)
  - Next.js deployed to Vercel + polished demo README
