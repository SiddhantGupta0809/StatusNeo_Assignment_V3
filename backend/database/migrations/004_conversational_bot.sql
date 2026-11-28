-- =========================================================
-- CONVERSATIONAL BOT (live web search): query_logs changes + the HDFC Bank bot
-- Builds on 001 (bots) and 002 (query_logs). Safe to run more than once.
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

-- 1. A web-search bot has no knowledge base, so its query logs carry no kb_id.
alter table public.query_logs alter column kb_id drop not null;

-- 2. The web sources an answer used (title, url, official / third_party): audit evidence, because the web changes.
alter table public.query_logs add column if not exists web_sources jsonb;

-- 3. Seed the bot (on conflict do nothing: safe to re-run). It has no knowledge base and no bot_knowledge_bases link.
insert into public.bots (bot_type_id, bot_name, description, bot_url)
select t.bot_type_id, 'HDFC_Bank_Conversational_bot',
       'Answers questions about HDFC Bank''s policies and services from a live web search (unofficial demo).',
       'https://placeholder.invalid/chat/hdfc_bank_policies/messages'
from public.bot_types t
where t.code = 'conversational'
on conflict (bot_name) do nothing;

-- Verify:
-- select is_nullable from information_schema.columns where table_name = 'query_logs' and column_name = 'kb_id';   -- YES
-- select column_name from information_schema.columns where table_name = 'query_logs' and column_name = 'web_sources';
-- select bot_name, bot_url from public.bots where bot_name = 'HDFC_Bank_Conversational_bot';
