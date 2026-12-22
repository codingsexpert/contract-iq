-- ContractIQ V2 Migration: pgvector + Full-Text Hybrid Search (RAG)
-- Safe additive migration — run in Supabase SQL Editor after schema.sql.
-- Enables cross-contract semantic search with clause-level provenance and RLS.

create extension if not exists vector;

-- 1. Clause-level chunks + 768-dim Gemini embeddings (gemini-embedding-001)
create table if not exists public.contract_clauses (
    id text primary key, -- deterministic hash: deal_id + filename + page + chunk_index
    deal_id text not null,
    customer_name text,
    source_doc_id text not null,
    doc_type text not null default 'UNKNOWN'
        check (doc_type in ('MSA', 'ORDER_FORM', 'AMENDMENT', 'UNKNOWN')),
    page_number integer not null default 1 check (page_number >= 1),
    section_title text,
    content text not null,
    bbox_norm jsonb, -- {"x0": 0.1, "y0": 0.2, "x1": 0.8, "y1": 0.25}
    embedding vector(768),
    fts tsvector generated always as (
        to_tsvector('english', coalesce(section_title, '') || ' ' || content)
    ) stored,
    metadata jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_contract_clauses_deal_id
    on public.contract_clauses (deal_id);
create index if not exists idx_contract_clauses_doc_type
    on public.contract_clauses (doc_type);
create index if not exists idx_contract_clauses_fts
    on public.contract_clauses using gin (fts);
create index if not exists idx_contract_clauses_embedding_hnsw
    on public.contract_clauses using hnsw (embedding vector_cosine_ops);

-- 2. Human feedback flywheel: store verified corrections for dynamic few-shot prompting
create table if not exists public.extraction_feedback (
    id uuid primary key default gen_random_uuid(),
    deal_id text not null,
    doc_type text not null default 'UNKNOWN'
        check (doc_type in ('MSA', 'ORDER_FORM', 'AMENDMENT', 'UNKNOWN')),
    field_name text not null,
    model_value jsonb,
    corrected_value jsonb not null,
    quote_snippet text,
    model_confidence numeric(4, 3) check (model_confidence is null or (model_confidence >= 0 and model_confidence <= 1)),
    actor text not null default 'finance-reviewer',
    created_at timestamptz not null default now()
);

create index if not exists idx_extraction_feedback_field_doc
    on public.extraction_feedback (doc_type, field_name, created_at desc);

-- 3. Enable RLS + least-privilege read policies (service_role bypasses RLS automatically)
alter table public.contract_clauses enable row level security;
alter table public.extraction_feedback enable row level security;

do $$
begin
    if not exists (
        select 1 from pg_policies where tablename = 'contract_clauses' and policyname = 'Authenticated read contract_clauses'
    ) then
        create policy "Authenticated read contract_clauses" on public.contract_clauses
            for select to authenticated using (true);
    end if;
    if not exists (
        select 1 from pg_policies where tablename = 'extraction_feedback' and policyname = 'Authenticated read extraction_feedback'
    ) then
        create policy "Authenticated read extraction_feedback" on public.extraction_feedback
            for select to authenticated using (true);
    end if;
end $$;

-- 4. Hybrid RPC (cosine similarity filter) for FastAPI REST calls
create or replace function public.match_contract_clauses(
    query_embedding vector(768),
    match_count int default 8,
    filter_deal_id text default null
)
returns table (
    id text,
    deal_id text,
    customer_name text,
    source_doc_id text,
    doc_type text,
    page_number int,
    section_title text,
    content text,
    bbox_norm jsonb,
    metadata jsonb,
    similarity float
)
language sql
stable
security invoker
set search_path = public
as $$
    select
        c.id,
        c.deal_id,
        c.customer_name,
        c.source_doc_id,
        c.doc_type,
        c.page_number,
        c.section_title,
        c.content,
        c.bbox_norm,
        c.metadata,
        1 - (c.embedding <=> query_embedding) as similarity
    from public.contract_clauses c
    where c.embedding is not null
      and (filter_deal_id is null or c.deal_id = filter_deal_id)
    order by c.embedding <=> query_embedding
    limit greatest(1, least(match_count, 50));
$$;
