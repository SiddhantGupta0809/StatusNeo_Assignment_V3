-- =========================================================
-- RAG ENGINE: knowledge bases, sections, ingestion runs, query logs
-- Builds on 000_rag_schema.sql (documents, document_chunks, search functions)
-- and 001_bot_registry.sql (bots, set_bot_registry_updated_at()).
-- Run 000 and 001 first. Safe to run more than once.
-- NOTE: documents and document_chunks must be EMPTY (they get NOT NULL columns).
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

create extension if not exists vector with schema extensions;

-- 1. knowledge_bases: a collection of documents that a bot can search
create table if not exists public.knowledge_bases (
  kb_id            int generated always as identity primary key,
  slug             text not null unique,            -- matches bot folder name and API route
  name             text not null,
  description      text,
  embedding_model  text not null default 'text-embedding-3-small',  -- one model per KB, never mixed
  embedding_dims   int  not null default 1536,
  chunking_config  jsonb not null default '{}'::jsonb,              -- settings used for current chunks
  is_active        boolean not null default true,
  created_at       timestamptz not null default now(),
  updated_at       timestamptz not null default now()
);

drop trigger if exists knowledge_bases_set_updated_at on public.knowledge_bases;
create trigger knowledge_bases_set_updated_at
  before update on public.knowledge_bases
  for each row execute function public.set_bot_registry_updated_at();

-- 2. bot_knowledge_bases: which bots may use which knowledge bases
create table if not exists public.bot_knowledge_bases (
  bot_id      int not null references public.bots (bot_id) on delete cascade,
  kb_id       int not null references public.knowledge_bases (kb_id) on delete cascade,
  created_at  timestamptz not null default now(),
  primary key (bot_id, kb_id)
);

create index if not exists bot_knowledge_bases_kb_id_idx on public.bot_knowledge_bases (kb_id);

-- 3. Changes to documents
alter table public.documents
  add column if not exists kb_id int not null references public.knowledge_bases (kb_id) on delete cascade,
  add column if not exists status text not null default 'pending'
      check (status in ('pending', 'processing', 'ready', 'failed')),
  add column if not exists source_type text not null default 'pdf'
      check (source_type in ('pdf', 'web')),
  add column if not exists source_url text,                      -- for future web documents
  add column if not exists is_current boolean not null default true;

-- The same file may live in two different knowledge bases, so uniqueness is per KB
alter table public.documents drop constraint if exists documents_checksum_key;
create unique index if not exists documents_kb_id_checksum_uidx
  on public.documents (kb_id, checksum);
create index if not exists documents_kb_id_is_current_idx
  on public.documents (kb_id, is_current);

-- 4. document_sections: parent sections for small-to-big retrieval
create table if not exists public.document_sections (
  section_id         bigint generated always as identity primary key,
  document_id        uuid not null references public.documents (id) on delete cascade,
  kb_id              int  not null references public.knowledge_bases (kb_id) on delete cascade,
  parent_section_id  bigint references public.document_sections (section_id) on delete cascade,
  level              int  not null,                -- 1 = policy / appendix, 2 = subsection
  section_order      int  not null,                -- order within the document
  heading            text not null,
  section_path       text not null,                -- "Leave Policy (POL-HR-003) > Sick Leave > Timelines"
  policy_id          text,                         -- e.g. POL-HR-003
  content            text not null,                -- full section text
  token_count        int,
  page_start         int,
  page_end           int,
  created_at         timestamptz not null default now()
);

create index if not exists document_sections_document_order_idx
  on public.document_sections (document_id, section_order);
create index if not exists document_sections_kb_id_idx
  on public.document_sections (kb_id);

-- 5. Changes to document_chunks
alter table public.document_chunks
  add column if not exists kb_id int not null references public.knowledge_bases (kb_id) on delete cascade,
  add column if not exists section_id bigint references public.document_sections (section_id) on delete cascade,
  add column if not exists chunk_type text not null default 'text'
      check (chunk_type in ('text', 'faq', 'table_row', 'glossary', 'contacts')),
  add column if not exists embed_text text not null,   -- exact text that was embedded (header + content)
  add column if not exists content_hash text;          -- SHA-256 of embed_text

create index if not exists document_chunks_kb_id_idx on public.document_chunks (kb_id);
create index if not exists document_chunks_section_id_idx on public.document_chunks (section_id);

-- The generated fts column from 000 already covers section_heading, policy_id and
-- content, so it does not need to be rebuilt.

-- 6. ingestion_runs: one row per ingestion attempt
create table if not exists public.ingestion_runs (
  run_id            uuid primary key default gen_random_uuid(),
  kb_id             int not null references public.knowledge_bases (kb_id) on delete cascade,
  document_id       uuid references public.documents (id) on delete set null,
  status            text not null default 'running'
                    check (status in ('running', 'succeeded', 'failed', 'skipped')),
  chunks_created    int,
  sections_created  int,
  tokens_embedded   int,
  chunking_config   jsonb,                          -- snapshot of the settings used
  error             text,
  started_at        timestamptz not null default now(),
  finished_at       timestamptz
);

create index if not exists ingestion_runs_kb_started_idx
  on public.ingestion_runs (kb_id, started_at desc);

-- 7. query_logs: one row per question asked (evidence + latency for the Audit App)
create table if not exists public.query_logs (
  query_id            uuid primary key default gen_random_uuid(),
  bot_id              int references public.bots (bot_id) on delete set null,
  kb_id               int not null references public.knowledge_bases (kb_id) on delete cascade,
  question            text not null,
  history_turns       int,
  retrieved_chunk_ids bigint[],
  similarity_scores   float8[],
  answer              text,
  refused             boolean,                      -- true when the bot said it could not find the answer
  model               text,
  prompt_tokens       int,
  completion_tokens   int,
  retrieval_ms        int,
  generation_ms       int,
  total_ms            int,
  error               text,
  created_at          timestamptz not null default now()
);

create index if not exists query_logs_bot_created_idx
  on public.query_logs (bot_id, created_at desc);

-- 8. Search functions: replace the 000 versions (they had no KB filter)
drop function if exists public.match_chunks(extensions.vector, int, float, uuid);
drop function if exists public.hybrid_search(text, extensions.vector, int, float, float, int);

-- 8a. Semantic search, limited to ONE knowledge base
create or replace function public.match_chunks(
  filter_kb_id     int,
  query_embedding  extensions.vector(1536),
  match_count      int   default 5,
  min_similarity   float default 0.0
)
returns table (
  id bigint, document_id uuid, document_title text, content text,
  section_heading text, policy_id text, page_start int, page_end int,
  chunk_type text, section_id bigint, section_path text, similarity float
)
language plpgsql
set search_path = public, extensions
as $$
begin
  -- Filtered HNSW searches can return fewer than k rows; iterative scan fixes that (pgvector >= 0.8)
  if coalesce((select string_to_array(e.extversion, '.')::int[] >= array[0, 8, 0]
               from pg_extension e where e.extname = 'vector'), false) then
    perform set_config('hnsw.iterative_scan', 'relaxed_order', true);   -- true = this transaction only
  end if;

  return query
  select c.id, c.document_id, d.title, c.content,
         c.section_heading, c.policy_id, c.page_start, c.page_end,
         c.chunk_type, c.section_id, s.section_path,
         (1 - (c.embedding <=> query_embedding))::float as similarity
  from public.document_chunks c
  join public.documents d on d.id = c.document_id
  left join public.document_sections s on s.section_id = c.section_id
  where c.kb_id = filter_kb_id
    and d.is_current and d.status = 'ready'
    and 1 - (c.embedding <=> query_embedding) >= min_similarity
  order by c.embedding <=> query_embedding
  limit least(match_count, 50);
end;
$$;

-- 8b. Hybrid search (semantic + keyword, Reciprocal Rank Fusion), limited to ONE knowledge base.
--     Returns both the fused rank score and the true cosine similarity of each chunk.
create or replace function public.hybrid_search(
  query_text        text,
  query_embedding   extensions.vector(1536),
  filter_kb_id      int,
  match_count       int   default 5,
  full_text_weight  float default 1.0,
  semantic_weight   float default 1.0,
  rrf_k             int   default 50
)
returns table (
  id bigint, document_id uuid, document_title text, content text,
  section_heading text, policy_id text, page_start int, page_end int,
  chunk_type text, section_id bigint, section_path text,
  similarity float, score float
)
language plpgsql
set search_path = public, extensions
as $$
declare
  ft_query tsquery;
begin
  if coalesce((select string_to_array(e.extversion, '.')::int[] >= array[0, 8, 0]
               from pg_extension e where e.extname = 'vector'), false) then
    perform set_config('hnsw.iterative_scan', 'relaxed_order', true);
  end if;

  -- websearch_to_tsquery ANDs every word, which rarely matches a natural-language
  -- question. Turn the ANDs into ORs; ts_rank_cd still ranks chunks matching more words higher.
  ft_query := replace(websearch_to_tsquery('english', query_text)::text, '&', '|')::tsquery;

  return query
  with full_text as (
    select c.id,
           row_number() over (order by ts_rank_cd(c.fts, ft_query) desc) as rank_ix
    from public.document_chunks c
    join public.documents d on d.id = c.document_id
    where c.kb_id = filter_kb_id
      and d.is_current and d.status = 'ready'
      and c.fts @@ ft_query
    order by rank_ix
    limit least(match_count, 30) * 2
  ),
  semantic as (
    select c.id,
           row_number() over (order by c.embedding <=> query_embedding) as rank_ix
    from public.document_chunks c
    join public.documents d on d.id = c.document_id
    where c.kb_id = filter_kb_id
      and d.is_current and d.status = 'ready'
    order by c.embedding <=> query_embedding
    limit least(match_count, 30) * 2
  )
  select c.id, c.document_id, d.title, c.content,
         c.section_heading, c.policy_id, c.page_start, c.page_end,
         c.chunk_type, c.section_id, sec.section_path,
         (1 - (c.embedding <=> query_embedding))::float as similarity,
         (coalesce(1.0 / (rrf_k + ft.rank_ix), 0.0) * full_text_weight +
          coalesce(1.0 / (rrf_k + s.rank_ix),  0.0) * semantic_weight)::float as score
  from full_text ft
  full outer join semantic s on ft.id = s.id
  join public.document_chunks c on c.id = coalesce(ft.id, s.id)
  join public.documents d on d.id = c.document_id
  left join public.document_sections sec on sec.section_id = c.section_id
  order by score desc
  limit least(match_count, 30);
end;
$$;

-- 9. Security: RLS on, NO policies (only the backend connection can read or write)
alter table public.knowledge_bases     enable row level security;
alter table public.bot_knowledge_bases enable row level security;
alter table public.document_sections   enable row level security;
alter table public.ingestion_runs      enable row level security;
alter table public.query_logs          enable row level security;

revoke execute on function public.match_chunks(int, extensions.vector, int, float)
  from public, anon, authenticated;
revoke execute on function public.hybrid_search(text, extensions.vector, int, int, float, float, int)
  from public, anon, authenticated;
grant execute on function public.match_chunks(int, extensions.vector, int, float) to service_role;
grant execute on function public.hybrid_search(text, extensions.vector, int, int, float, float, int) to service_role;

-- 10. Seed data (on conflict do nothing: safe to re-run)
insert into public.knowledge_bases (slug, name, description)
values ('company_hr_policy', 'Company HR Policy',
        'Company Internal Policy Handbook: HR, IT and compliance policies.')
on conflict (slug) do nothing;

insert into public.bot_knowledge_bases (bot_id, kb_id)
select b.bot_id, k.kb_id
from public.bots b
cross join public.knowledge_bases k
where b.bot_name = 'HR_Policy_Rag_bot' and k.slug = 'company_hr_policy'
on conflict do nothing;

-- Verify:
-- select slug from public.knowledge_bases;                    -- company_hr_policy
-- select * from public.bot_knowledge_bases;                   -- 1 row
-- select proname, pg_get_function_arguments(oid) from pg_proc
--   where proname in ('match_chunks', 'hybrid_search');       -- both include filter_kb_id
