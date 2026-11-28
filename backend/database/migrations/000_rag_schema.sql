-- =========================================================
-- RAG DATABASE SETUP (Supabase + pgvector)
-- Embeddings: OpenAI text-embedding-3-small (1536 dims)
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

-- 1. Enable pgvector
create extension if not exists vector with schema extensions;

-- 2. Documents: one row per uploaded PDF (and per version)
create table if not exists public.documents (
  id            uuid primary key default gen_random_uuid(),
  title         text not null,
  version       text not null default 'v1.0',
  storage_path  text,                         -- path in Supabase Storage
  checksum      text not null unique,         -- SHA-256 of the file, prevents duplicate ingestion
  page_count    int,
  metadata      jsonb not null default '{}'::jsonb,
  created_at    timestamptz not null default now()
);

-- 3. Chunks: one row per text chunk, with its embedding
create table if not exists public.document_chunks (
  id               bigint generated always as identity primary key,
  document_id      uuid not null references public.documents(id) on delete cascade,
  chunk_index      int not null,
  content          text not null,
  section_heading  text,                      -- e.g. "Leave Policy – Sick Leave Entitlement"
  policy_id        text,                      -- e.g. "POL-HR-003"
  page_start       int,
  page_end         int,
  token_count      int,
  embedding        extensions.vector(1536),
  embedding_model  text not null default 'text-embedding-3-small',
  metadata         jsonb not null default '{}'::jsonb,
  fts              tsvector generated always as (
                     to_tsvector('english',
                       coalesce(section_heading, '') || ' ' || coalesce(policy_id, '') || ' ' || content)
                   ) stored,                  -- keyword search
  created_at       timestamptz not null default now(),
  unique (document_id, chunk_index)
);

-- 4. Indexes
create index if not exists document_chunks_embedding_idx
  on public.document_chunks
  using hnsw (embedding extensions.vector_cosine_ops);   -- fast similarity search

create index if not exists document_chunks_fts_idx
  on public.document_chunks using gin (fts);             -- fast keyword search

create index if not exists document_chunks_document_id_idx
  on public.document_chunks (document_id);

-- 5. Semantic search function
create or replace function public.match_chunks(
  query_embedding     extensions.vector(1536),
  match_count         int   default 5,
  min_similarity      float default 0.0,
  filter_document_id  uuid  default null
)
returns table (
  id bigint, document_id uuid, content text, section_heading text,
  policy_id text, page_start int, page_end int, similarity float
)
language sql stable
set search_path = public, extensions
as $$
  select c.id, c.document_id, c.content, c.section_heading,
         c.policy_id, c.page_start, c.page_end,
         1 - (c.embedding <=> query_embedding) as similarity
  from public.document_chunks c
  where (filter_document_id is null or c.document_id = filter_document_id)
    and 1 - (c.embedding <=> query_embedding) >= min_similarity
  order by c.embedding <=> query_embedding
  limit least(match_count, 50);
$$;

-- 6. Hybrid search (semantic + keyword, combined with Reciprocal Rank Fusion)
create or replace function public.hybrid_search(
  query_text        text,
  query_embedding   extensions.vector(1536),
  match_count       int   default 5,
  full_text_weight  float default 1.0,
  semantic_weight   float default 1.0,
  rrf_k             int   default 50
)
returns table (
  id bigint, document_id uuid, content text, section_heading text,
  policy_id text, page_start int, page_end int, score float
)
language sql stable
set search_path = public, extensions
as $$
  with full_text as (
    select c.id,
           row_number() over (
             order by ts_rank_cd(c.fts, websearch_to_tsquery('english', query_text)) desc
           ) as rank_ix
    from public.document_chunks c
    where c.fts @@ websearch_to_tsquery('english', query_text)
    order by rank_ix
    limit least(match_count, 30) * 2
  ),
  semantic as (
    select c.id,
           row_number() over (order by c.embedding <=> query_embedding) as rank_ix
    from public.document_chunks c
    order by rank_ix
    limit least(match_count, 30) * 2
  )
  select c.id, c.document_id, c.content, c.section_heading,
         c.policy_id, c.page_start, c.page_end,
         (coalesce(1.0 / (rrf_k + ft.rank_ix), 0.0) * full_text_weight +
          coalesce(1.0 / (rrf_k + s.rank_ix),  0.0) * semantic_weight)::float as score
  from full_text ft
  full outer join semantic s on ft.id = s.id
  join public.document_chunks c on c.id = coalesce(ft.id, s.id)
  order by score desc
  limit least(match_count, 30);
$$;

-- 7. Security: only the backend (service_role) can read or write
alter table public.documents        enable row level security;
alter table public.document_chunks  enable row level security;

revoke execute on function public.match_chunks  from public, anon, authenticated;
revoke execute on function public.hybrid_search from public, anon, authenticated;
grant  execute on function public.match_chunks  to service_role;
grant  execute on function public.hybrid_search to service_role;

-- 8. Private storage bucket for the original PDFs
insert into storage.buckets (id, name, public)
values ('policy-documents', 'policy-documents', false)
on conflict (id) do nothing;

-- Verify:
-- select table_name from information_schema.tables where table_schema = 'public';
-- select proname from pg_proc where proname in ('match_chunks', 'hybrid_search');
