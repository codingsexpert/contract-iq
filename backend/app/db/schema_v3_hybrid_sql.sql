-- ContractIQ V3 Migration: Server-Side Hybrid Search RPC (pgvector HNSW + GIN FTS + RRF)
-- Safe additive migration — run in Supabase SQL Editor after schema_v2_pgvector.sql.
-- Combines dense cosine similarity and Postgres full-text search via Reciprocal Rank
-- Fusion (RRF, k=60) directly inside PostgreSQL for 100k+ clause scalability.

create or replace function public.match_contract_clauses_hybrid(
    query_text text,
    query_embedding vector(768),
    match_count int default 8,
    filter_deal_id text default null,
    rrf_k int default 60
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
    similarity float,
    fts_score float,
    rrf_score float
)
language sql
stable
security invoker
set search_path = public
as $$
    with dense as (
        select
            c.id,
            1 - (c.embedding <=> query_embedding) as similarity,
            row_number() over (order by c.embedding <=> query_embedding) as dense_rank
        from public.contract_clauses c
        where c.embedding is not null
          and (filter_deal_id is null or c.deal_id = filter_deal_id)
        order by c.embedding <=> query_embedding
        limit 40
    ),
    sparse as (
        select
            c.id,
            ts_rank_cd(c.fts, plainto_tsquery('english', coalesce(query_text, ''))) as fts_score,
            row_number() over (
                order by ts_rank_cd(c.fts, plainto_tsquery('english', coalesce(query_text, ''))) desc
            ) as sparse_rank
        from public.contract_clauses c
        where coalesce(trim(query_text), '') <> ''
          and c.fts @@ plainto_tsquery('english', query_text)
          and (filter_deal_id is null or c.deal_id = filter_deal_id)
        limit 40
    ),
    fused as (
        select
            coalesce(d.id, s.id) as id,
            coalesce(d.similarity, 0.0)::float as similarity,
            coalesce(s.fts_score, 0.0)::float as fts_score,
            (
                coalesce(1.0 / (rrf_k + d.dense_rank), 0.0) +
                coalesce(1.0 / (rrf_k + s.sparse_rank), 0.0)
            )::float as rrf_score
        from dense d
        full outer join sparse s on d.id = s.id
    )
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
        f.similarity,
        f.fts_score,
        f.rrf_score
    from fused f
    join public.contract_clauses c on c.id = f.id
    order by f.rrf_score desc
    limit greatest(1, least(match_count, 50));
$$;
