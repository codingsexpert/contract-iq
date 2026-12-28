# ContractIQ — AWS Migration Blueprint (Ready When You Deploy)

> **Status:** Documentation only — ContractIQ currently runs **locally** (`localhost:3000` & `localhost:8000`). No AWS resources have been provisioned.

## Target Architecture

| Current Local Layer | AWS Target Service | Why |
| :--- | :--- | :--- |
| `LocalObjectStore` (`backend/.local_data/objects`) | **Amazon S3** (Versioning + Object Lock WORM) | Immutable signed contract PDFs |
| `DurableLocalStore` (`SQLite`) | **Amazon RDS PostgreSQL (`pgvector`)** (or keep Supabase) | Durable `contracts`, `extracted_terms`, `audit_ledger`, `pgvector` HNSW + FTS |
| `AsyncIngestionQueue` (`ThreadPoolExecutor` + DLQ) | **Amazon SQS + Dead-Letter Queue** | Resilient horizontal PDF ingestion with retries |
| FastAPI (`uvicorn`) | **AWS App Runner** or **ECS Fargate** | Managed containers / autoscaling |
| Next.js 15 Frontend | **AWS Amplify Hosting** (or S3 + CloudFront) | Managed SSR/static CDN |
| `llm_router.py` (`BedrockProvider` hook) | **Amazon Bedrock** (Claude / Nova failover) | Zero-downtime fallback alongside Gemini |
| Logs & Metrics | **CloudWatch + OpenTelemetry** | Latency, error rate, token spend |
| Secrets (`GEMINI_API_KEY`, `STRIPE_SECRET_KEY`) | **AWS Secrets Manager** | No secrets in env files or images |

## Step-by-Step When Ready
1. Create an S3 bucket with Versioning enabled (`contractiq-signed-pdfs-<account>`).
2. Provision RDS PostgreSQL 16+ (or reuse existing Supabase `pgvector`) and execute:
   - `backend/app/db/schema.sql`
   - `backend/app/db/schema_v2_pgvector.sql`
   - `backend/app/db/schema_v3_hybrid_sql.sql`
3. Create an SQS queue (`contractiq-ingest`) with a DLQ (`contractiq-ingest-dlq`, `maxReceiveCount=3`).
4. Package `backend/` with a multi-stage Python 3.13 container and deploy to **App Runner** (simplest) or **ECS Fargate** with IAM role granting least-privilege access to S3, SQS, Secrets Manager, and optionally Bedrock.
5. Deploy `frontend/` on **AWS Amplify** setting `NEXT_PUBLIC_API_URL` to the backend URL and updating `ALLOWED_ORIGINS` on the backend.
6. Set a **monthly AWS Budget Alert** (e.g., `$5`) immediately before enabling traffic.
