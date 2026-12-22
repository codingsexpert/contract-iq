-- ContractIQ Supabase PostgreSQL Schema (Phase 3)
-- Run in Supabase SQL Editor or via migration tooling.

create extension if not exists "pgcrypto";

-- 1. Uploaded contract documents grouped by deal_id
create table if not exists public.contracts (
    id uuid primary key default gen_random_uuid(),
    deal_id text not null,
    filename text not null,
    doc_type text not null default 'UNKNOWN'
        check (doc_type in ('MSA', 'ORDER_FORM', 'AMENDMENT', 'UNKNOWN')),
    precedence_rank integer not null default 0,
    storage_path text,
    status text not null default 'NEEDS_REVIEW'
        check (status in ('UPLOADED', 'PROCESSING', 'NEEDS_REVIEW', 'APPROVED', 'REJECTED')),
    risk_score numeric(4, 2) not null default 0.00,
    page_count integer not null default 1,
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now()
);

create index if not exists idx_contracts_deal_id on public.contracts (deal_id);
create index if not exists idx_contracts_status on public.contracts (status);

-- 2. Extracted commercial terms with clause-level provenance & normalized bbox
create table if not exists public.extracted_terms (
    id uuid primary key default gen_random_uuid(),
    contract_id uuid not null references public.contracts (id) on delete cascade,
    deal_id text not null,
    field_name text not null,
    value_json jsonb,
    evidence_quote text,
    page_number integer check (page_number is null or page_number >= 1),
    bbox_norm jsonb, -- {"x0": 0.1, "y0": 0.2, "x1": 0.8, "y1": 0.25}
    confidence numeric(4, 3) check (confidence is null or (confidence >= 0 and confidence <= 1)),
    status text not null default 'VALID'
        check (status in ('VALID', 'CONFLICT', 'LOW_CONFIDENCE', 'MISSING', 'HUMAN_OVERRIDDEN')),
    conflict_note text,
    human_override_json jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_extracted_terms_deal_id on public.extracted_terms (deal_id);
create index if not exists idx_extracted_terms_contract_id on public.extracted_terms (contract_id);

-- 3. Final approved billing configurations + Stripe/ERP-ready payload
create table if not exists public.billing_configs (
    id uuid primary key default gen_random_uuid(),
    deal_id text not null unique,
    customer_name text not null,
    currency text not null default 'USD',
    billing_cycle text not null,
    payment_terms_days integer not null default 30,
    total_contract_value numeric(14, 2),
    annual_recurring_revenue numeric(14, 2),
    schedule_json jsonb not null default '[]'::jsonb,
    stripe_payload_json jsonb not null default '{}'::jsonb,
    approved_by text not null,
    approved_at timestamptz not null default now()
);

create index if not exists idx_billing_configs_deal_id on public.billing_configs (deal_id);

-- 4. Immutable HITL audit trail
create table if not exists public.audit_logs (
    id uuid primary key default gen_random_uuid(),
    deal_id text not null,
    contract_id uuid references public.contracts (id) on delete set null,
    field_name text,
    old_value jsonb,
    new_value jsonb,
    action text not null check (action in ('APPROVE', 'EDIT', 'REJECT', 'ANALYZE')),
    actor text not null,
    note text,
    created_at timestamptz not null default now()
);

create index if not exists idx_audit_logs_deal_id on public.audit_logs (deal_id);
create index if not exists idx_audit_logs_created_at on public.audit_logs (created_at desc);

-- Enable Row Level Security (RLS) on all tables for Supabase security hygiene
alter table public.contracts enable row level security;
alter table public.extracted_terms enable row level security;
alter table public.billing_configs enable row level security;
alter table public.audit_logs enable row level security;

-- Service role (backend FastAPI) bypasses RLS automatically.
-- Authenticated reviewers can read contracts and audit logs.
do $$
begin
    if not exists (
        select 1 from pg_policies where tablename = 'contracts' and policyname = 'Authenticated read contracts'
    ) then
        create policy "Authenticated read contracts" on public.contracts
            for select to authenticated using (true);
    end if;
    if not exists (
        select 1 from pg_policies where tablename = 'extracted_terms' and policyname = 'Authenticated read extracted_terms'
    ) then
        create policy "Authenticated read extracted_terms" on public.extracted_terms
            for select to authenticated using (true);
    end if;
    if not exists (
        select 1 from pg_policies where tablename = 'billing_configs' and policyname = 'Authenticated read billing_configs'
    ) then
        create policy "Authenticated read billing_configs" on public.billing_configs
            for select to authenticated using (true);
    end if;
    if not exists (
        select 1 from pg_policies where tablename = 'audit_logs' and policyname = 'Authenticated read audit_logs'
    ) then
        create policy "Authenticated read audit_logs" on public.audit_logs
            for select to authenticated using (true);
    end if;
end $$;
