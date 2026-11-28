-- =========================================================
-- RAG RETRIEVAL METRICS: context precision@k, context recall, MRR
-- Builds on 003 (check_definitions). Safe to run more than once.
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

-- Scored per question and reported per run as the MEAN of the per-question scores (0..1, shown as a percentage).
-- context_precision: rank-weighted precision@6 (rewards putting the relevant chunk first)
-- context_recall:    share of the expected source passage present in the top 6 retrieved chunks
-- mrr:               1 / rank of the first relevant chunk among all retrieved candidates
insert into public.check_definitions
  (bot_type_id, check_id, label, description, comparator, threshold, unit, position)
select t.bot_type_id, v.check_id, v.label, v.description, v.comparator, v.threshold, v.unit, v.position
from (values
  ('rag', 'context_precision', 'Context precision@6', 'Mean rank-weighted precision of the top 6 retrieved chunks (relevant chunks ranked first score higher).', 'gte', 0.6, 'ratio', 9),
  ('rag', 'context_recall',    'Context recall@6',    'Mean share of the expected source passage that is present in the top 6 retrieved chunks.',                      'gte', 0.8, 'ratio', 10),
  ('rag', 'mrr',               'MRR',                 'Mean reciprocal rank: 1 / the rank of the first relevant retrieved chunk (shown as a percentage of 1.0).',      'gte', 0.7, 'ratio', 11)
) as v (type_code, check_id, label, description, comparator, threshold, unit, position)
join public.bot_types t on t.code = v.type_code
on conflict do nothing;

-- Verify:
-- select check_id, comparator, threshold from public.check_definitions c join public.bot_types t using (bot_type_id)
--   where t.code = 'rag' order by position;      -- 11 rows (latency_p95 is ignored)
