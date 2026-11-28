-- =========================================================
-- BOT REGISTRY (relational): bot_types + bots
-- Independent of the RAG tables (000_rag_schema.sql): this file never
-- creates, alters or drops documents, document_chunks, match_chunks or
-- hybrid_search, so 000 and 001 can run in either order, and twice.
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

-- 0. Keep the database vector-ready even if this is the first migration run
create extension if not exists vector with schema extensions;

-- 1. Shared trigger function that keeps updated_at current
--    (name is specific to this registry so it cannot collide with other code)
create or replace function public.set_bot_registry_updated_at()
returns trigger
language plpgsql
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

-- 2. bot_types: the three kinds of AI system the app can audit
create table if not exists public.bot_types (
  bot_type_id  int generated always as identity primary key,
  code         text not null unique
               check (code in ('rag', 'conversational', 'classifier')),
  type_name    text not null unique,
  description  text,
  is_active    boolean not null default true,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

-- 3. bots: the registry of individual bots
create table if not exists public.bots (
  bot_id       int generated always as identity primary key,
  bot_type_id  int not null references public.bot_types (bot_type_id) on delete restrict,
  bot_name     text not null unique,
  description  text,
  bot_url      text,                       -- nullable: real bot backends come later
  is_active    boolean not null default true,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now()
);

create index if not exists bots_bot_type_id_idx on public.bots (bot_type_id);

-- 4. updated_at triggers (drop + create so re-running is safe)
drop trigger if exists bot_types_set_updated_at on public.bot_types;
create trigger bot_types_set_updated_at
  before update on public.bot_types
  for each row execute function public.set_bot_registry_updated_at();

drop trigger if exists bots_set_updated_at on public.bots;
create trigger bots_set_updated_at
  before update on public.bots
  for each row execute function public.set_bot_registry_updated_at();

-- 5. Security: RLS on, NO policies. Only the backend connection (table owner) can
--    read or write; the public Supabase API (anon / authenticated) sees nothing.
alter table public.bot_types enable row level security;
alter table public.bots      enable row level security;

-- 6. Seed data (on conflict do nothing: safe to re-run)
insert into public.bot_types (code, type_name, description) values
  ('rag',            'RAG',            'Answers questions from a document knowledge base.'),
  ('conversational', 'Conversational', 'General multi-turn assistant.'),
  ('classifier',     'ML Chatbot',     'Classic ML model that classifies documents into labels.')
on conflict do nothing;

insert into public.bots (bot_type_id, bot_name, description, bot_url)
select t.bot_type_id, v.bot_name, v.description, v.bot_url
from (values
  ('rag',            'HR_Policy_Rag_bot',                   'Answers HR and IT policy questions from the company handbook.',      'https://placeholder.invalid/rag/hr-policy/ask'),
  ('rag',            'Support_Docs_Rag_bot',                'Answers product-support questions from the support knowledge base.', 'https://placeholder.invalid/rag/support-docs/ask'),
  ('conversational', 'HR_Helper_Conversational_bot',        'Multi-turn HR assistant for leave, claims and benefits.',            'https://placeholder.invalid/chat/hr-helper/messages'),
  ('conversational', 'Onboarding_Coach_Conversational_bot', 'Guides new joiners through their first 90 days.',                    null),  -- NULL on purpose: tests the "not configured" state
  ('classifier',     'Doc_Type_Classifier_ML_bot',          'Classifies documents as Invoice, Resume, Contract or Policy.',       'https://placeholder.invalid/classify/doc-type/predict'),
  ('classifier',     'Legacy_Sorter_ML_bot',                'Older rule-assisted document sorter kept for comparison.',           'https://placeholder.invalid/classify/legacy-sorter/predict')
) as v (type_code, bot_name, description, bot_url)
join public.bot_types t on t.code = v.type_code
on conflict (bot_name) do nothing;

-- Verify:
-- select table_name from information_schema.tables where table_schema = 'public' order by 1;
-- select b.bot_id, b.bot_name, t.code, b.bot_url from public.bots b join public.bot_types t using (bot_type_id);
