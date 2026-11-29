-- =========================================================
-- CLASSIC ML AUDIT: tabular classifiers (UCI Adult), the new numeric unit, the run report
-- Builds on 001 (bots), 003 (check_definitions, runs). Safe to run more than once.
-- Run in: Supabase Dashboard -> SQL Editor -> New query
-- =========================================================

-- 1. check_definitions.unit also allows 'number' (a plain value such as an ECE of 0.021 or a PSI of 0.41, shown with 3 decimals).
--    The old constraint is found by its definition (its generated name can differ) and replaced.
do $$
declare c record;
begin
  for c in select conname from pg_constraint
           where conrelid = 'public.check_definitions'::regclass and contype = 'c' and pg_get_constraintdef(oid) like '%unit%'
  loop
    execute format('alter table public.check_definitions drop constraint %I', c.conname);
  end loop;
  alter table public.check_definitions
    add constraint check_definitions_unit_check check (unit in ('ratio', 'ms', 'number'));
end $$;

-- 2. The full classifier audit report (model, datasets, performance with intervals, calibration, fairness, drift, findings, worst errors).
--    Null for RAG and conversational runs, which keep their results in run_case_results.
alter table public.runs add column if not exists report jsonb;

-- 3. Classifier checks. Accuracy keeps its row; the old document-classifier checks are switched off (kept for history).
update public.check_definitions c
   set label = 'Accuracy', description = 'Share of rows predicted correctly at the decision threshold. The lower bound of the 95% interval must meet the threshold.',
       threshold = 0.82, position = 1
  from public.bot_types t
 where t.bot_type_id = c.bot_type_id and t.code = 'classifier' and c.check_id = 'accuracy' and c.threshold = 0.85;  -- only the original seed value: an edited threshold is kept

update public.check_definitions c set is_active = false
  from public.bot_types t
 where t.bot_type_id = c.bot_type_id and t.code = 'classifier' and c.check_id in ('precision_macro', 'recall_macro', 'f1_macro');

update public.check_definitions c set position = 8   -- information only; ignored by the Engine and the UI API
  from public.bot_types t
 where t.bot_type_id = c.bot_type_id and t.code = 'classifier' and c.check_id = 'latency_p95';

insert into public.check_definitions
  (bot_type_id, check_id, label, description, comparator, threshold, unit, position)
select t.bot_type_id, v.check_id, v.label, v.description, v.comparator, v.threshold, v.unit, v.position
from (values
  ('classifier', 'auc',                   'AUC',                   'Area under the ROC curve: how well the scores rank positives above negatives. The lower bound of the 95% interval must meet the threshold.', 'gte', 0.85, 'ratio',  2),
  ('classifier', 'f1',                    'F1 (positive class)',   'F1 score of the positive class at the decision threshold. The lower bound of the 95% interval must meet the threshold.',                   'gte', 0.65, 'ratio',  3),
  ('classifier', 'calibration_ece',       'Calibration error (ECE)', 'Expected calibration error: how far predicted probabilities are from observed frequencies. The upper bound of the 95% interval must stay within the threshold.', 'lte', 0.05, 'number', 4),
  ('classifier', 'selection_rate_ratio',  'Selection-rate ratio',  'Lowest group selection rate divided by the highest, for the worst declared sensitive attribute (four-fifths rule: 0.80). Not applicable when none is declared.', 'gte', 0.80, 'number', 5),
  ('classifier', 'equal_opportunity_gap', 'Equal-opportunity gap', 'Highest minus lowest true-positive rate across the groups of the worst declared sensitive attribute. Not applicable when none is declared.',          'lte', 0.10, 'number', 6),
  ('classifier', 'drift_psi',             'Drift (max PSI)',       'Largest population stability index over the input features and the model score, current batch against the training data (0.25 = significant).',      'lte', 0.25, 'number', 7)
) as v (type_code, check_id, label, description, comparator, threshold, unit, position)
join public.bot_types t on t.code = v.type_code
on conflict do nothing;

-- 4. Registry: the two real classifiers replace the placeholders. Set bots.bot_url after deploying the Engine (see the verify notes).
insert into public.bots (bot_type_id, bot_name, description, bot_url)
select t.bot_type_id, v.bot_name, v.description, v.bot_url
from (values
  ('Adult_LogReg_ML_bot', 'Logistic regression that predicts whether income exceeds 50K from 10 census attributes (UCI Adult).', 'https://placeholder.invalid/classify/adult_logreg/predict'),
  ('Adult_GBM_ML_bot',    'Gradient-boosted trees that predict whether income exceeds 50K from 10 census attributes (UCI Adult).', 'https://placeholder.invalid/classify/adult_gbm/predict')
) as v (bot_name, description, bot_url)
join public.bot_types t on t.code = 'classifier'
on conflict (bot_name) do nothing;

update public.bots set is_active = false where bot_name in ('Doc_Type_Classifier_ML_bot', 'Legacy_Sorter_ML_bot');

-- A classifier test set in the old document format is left untouched; the app shows it as legacy and does not run it.

-- Verify:
-- select check_id, comparator, threshold, unit, is_active from public.check_definitions c join public.bot_types t using (bot_type_id)
--   where t.code = 'classifier' order by is_active desc, position;   -- accuracy, auc, f1, calibration_ece, selection_rate_ratio, equal_opportunity_gap, drift_psi, latency_p95 active; the three *_macro inactive
-- select column_name from information_schema.columns where table_name = 'runs' and column_name = 'report';
-- select bot_name, bot_url, is_active from public.bots b join public.bot_types t using (bot_type_id) where t.code = 'classifier';
-- Then point the bots at the Engine:
-- update public.bots set bot_url = 'https://<engine-url>/classify/adult_logreg/predict' where bot_name = 'Adult_LogReg_ML_bot';
-- update public.bots set bot_url = 'https://<engine-url>/classify/adult_gbm/predict'    where bot_name = 'Adult_GBM_ML_bot';
