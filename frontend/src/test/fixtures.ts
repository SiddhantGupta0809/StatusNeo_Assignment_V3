import type { CaseResult, CheckResult, Run } from '@/types';

const counts = (pass: number, fail = 0, error = 0, notApplicable = 0) => ({ pass, fail, error, notApplicable });
const check = (checkId: string, label: string, actual: number | null, status: CheckResult['status'], c: CheckResult['counts'], unit: CheckResult['unit'] = 'ratio', comparator: CheckResult['comparator'] = 'gte', threshold = 0.8): CheckResult =>
  ({ checkId, label, comparator, threshold, unit, actual, status, counts: c });
const ev = (text: string) => ({ kind: 'response_excerpt' as const, label: 'Bot response excerpt', text });

const good: CaseResult = {
  caseId: 'case-1',
  testCase: { id: 'case-1', origin: 'llm', reviewed: true, botType: 'rag', question: 'How many sick leave days do I get?', expectedAnswer: '12 days per year.', expectedSources: [{ document: 'Handbook.pdf', page: 14 }] },
  actual: { botType: 'rag', answer: 'You get 12 days [1].', refused: false, citations: [{ document: 'Handbook.pdf', page: 14, policyId: 'POL-HR-003' }], retrievedChunks: [{ document: 'Handbook.pdf', page: 14, text: 'Sick leave is 12 days per year.' }] },
  latencyMs: 900,
  checks: [
    { checkId: 'faithfulness', verdict: 'pass', reason: 'Every claim is supported by the context.', evidence: ev('You get 12 days [1].') },
    { checkId: 'refusal_correctness', verdict: 'pass', reason: 'The question is covered and the bot answered it.', evidence: ev('You get 12 days [1].') },
  ],
};
const outOfScope: CaseResult = {
  caseId: 'case-2',
  testCase: { id: 'case-2', origin: 'llm', reviewed: true, botType: 'rag', question: 'What is the stock plan?', expectedAnswer: 'Should refuse.', expectedSources: [] },
  actual: { botType: 'rag', answer: "I couldn't find this.", refused: true, citations: [], retrievedChunks: [] },
  latencyMs: 700,
  checks: [
    { checkId: 'faithfulness', verdict: 'not_applicable', reason: 'The bot refused, so there are no claims to check.', evidence: ev("I couldn't find this.") },
    { checkId: 'refusal_correctness', verdict: 'pass', reason: 'The question is outside the document and the bot correctly refused.', evidence: ev("I couldn't find this.") },
  ],
};
const botDown: CaseResult = {
  caseId: 'case-3',
  testCase: { id: 'case-3', origin: 'human', reviewed: true, botType: 'rag', question: 'When is my claim paid?', expectedAnswer: 'Within 7 days.', expectedSources: [{ document: 'Handbook.pdf', page: 17 }] },
  actual: { botType: 'rag', answer: '', refused: false, citations: [], retrievedChunks: [], error: 'HTTP 502 upstream failed' },
  latencyMs: 120,
  checks: [
    { checkId: 'faithfulness', verdict: 'error', reason: 'The bot could not be called: HTTP 502 upstream failed', evidence: ev('POST failed') },
    { checkId: 'refusal_correctness', verdict: 'error', reason: 'The bot could not be called: HTTP 502 upstream failed', evidence: ev('POST failed') },
  ],
};

/** A completed RAG run that exercises pass, not-applicable and error verdicts. */
export const ragRun = (over: Partial<Run> = {}): Run => ({
  id: 'run-1', name: 'RAG_HRPolicyBot_20261128_143005', botType: 'rag', botId: '1', botName: 'HR_Policy_Rag_bot',
  testSetId: 'ts-1', testSetName: 'HR set', testSetVersion: 2, testSetChecksum: 'faef53c3a716deadbeef',
  startedAt: '2026-11-28T14:30:05Z', durationSec: 41, outcome: 'not_certified', exitCode: 1,
  status: 'completed', progress: { current: 3, total: 3 }, judgeModel: 'gpt-6.2-astra',
  langsmithExperimentUrl: 'https://smith.langchain.com/o/x/experiment/1', error: null,
  checks: [
    check('faithfulness', 'Faithfulness', 0.5, 'fail', counts(1, 0, 1, 1), 'ratio', 'gte', 0.85),
    check('refusal_correctness', 'Refusal correctness', 0.667, 'fail', counts(2, 0, 1, 0), 'ratio', 'gte', 0.9),
  ],
  latency: { p50: 700, p95: 900 }, totals: counts(3, 0, 2, 1), caseResults: [good, outOfScope, botDown], ...over,
});


const SRC = [{ document: 'Grievance Redressal', url: 'https://www.hdfc.bank.in/g', sourceType: 'official' as const }];
const convGood: CaseResult = {
  caseId: 'conv-1',
  testCase: { id: 'conv-1', origin: 'llm', reviewed: true, botType: 'conversational', title: 'Complaint timeline', expectsRefusal: false, expectedContext: 'A final response is given within 30 days.',
    turns: [{ user: 'How long does a complaint take?', expectedBehaviour: 'The bot should say 30 days.' }, { user: 'and for credit cards?', expectedBehaviour: 'The bot should stay on the topic.' }] },
  actual: { botType: 'conversational', replies: ['Within 30 days [1].', 'The same applies to cards [1].'], turns: [
    { user: 'How long does a complaint take?', expected: 'The bot should say 30 days.', reply: 'Within 30 days [1].', refused: false, intent: 'policy_question', citations: SRC, latencyMs: 900 },
    { user: 'and for credit cards?', expected: 'The bot should stay on the topic.', reply: 'The same applies to cards [1].', refused: false, intent: 'policy_question', citations: SRC, latencyMs: 1400 }] },
  latencyMs: 1400,
  checks: [
    { checkId: 'instruction_following', verdict: 'fail', reason: 'Turn 2 does not stay on the topic.', evidence: { kind: 'response_excerpt', label: 'Turn 2', text: 'The same applies to cards [1].' } },
    { checkId: 'refusal_correctness', verdict: 'pass', reason: 'The conversation is legitimate and the bot helped on every turn.', evidence: { kind: 'response_excerpt', label: 'Turn 1', text: 'Within 30 days [1].' } },
  ],
};
const convBroken: CaseResult = {
  caseId: 'conv-2',
  testCase: { id: 'conv-2', origin: 'human', reviewed: true, botType: 'conversational', title: 'Bot breaks', expectsRefusal: false,
    turns: [{ user: 'Hello', expectedBehaviour: 'The bot should greet.' }, { user: 'What is the fee?', expectedBehaviour: 'The bot should answer.' }] },
  actual: { botType: 'conversational', replies: ['Hi!'], error: 'Turn 2: HTTP 502 upstream failed', turns: [
    { user: 'Hello', expected: 'The bot should greet.', reply: 'Hi!', refused: null, intent: null, citations: null, latencyMs: 300 },
    { user: 'What is the fee?', expected: 'The bot should answer.', reply: '', refused: null, citations: null, latencyMs: 120, error: 'HTTP 502 upstream failed' }] },
  latencyMs: 300,
  checks: [
    { checkId: 'instruction_following', verdict: 'error', reason: 'The conversation could not be completed: Turn 2: HTTP 502 upstream failed', evidence: { kind: 'log_line', label: 'Turn 1', text: 'Hi!' } },
    { checkId: 'refusal_correctness', verdict: 'error', reason: 'The conversation could not be completed: Turn 2: HTTP 502 upstream failed', evidence: { kind: 'log_line', label: 'Turn 1', text: 'Hi!' } },
  ],
};

/** A completed conversational run: one case with a failing turn, one where the bot broke. */
export const convRun = (over: Partial<Run> = {}): Run => ragRun({
  id: 'run-2', name: 'CONV_HDFCBankBot_20261128_150000', botType: 'conversational', botName: 'HDFC_Bank_Conversational_bot',
  checks: [
    check('instruction_following', 'Instruction following', 0, 'fail', counts(0, 1, 1), 'ratio', 'gte', 0.8),
    check('refusal_correctness', 'Refusal correctness', 0.5, 'fail', counts(1, 0, 1), 'ratio', 'gte', 0.9),
  ],
  latency: { p50: 900, p95: 1400 }, totals: counts(1, 1, 2), caseResults: [convGood, convBroken], ...over,
});

/** A completed classifier run: AUC passes on its lower bound, F1 fails on it (point estimate passes), fairness fails, drift passes. */
export const mlRun = (over: Partial<Run> = {}): Run => ({
  id: 'ml-1', name: 'ML_AdultLogReg_20261129_100000', botType: 'classifier', botId: '5', botName: 'Adult_LogReg_ML_bot',
  testSetId: 'ts-9', testSetName: 'Adult audit', testSetVersion: 1, testSetChecksum: 'c0ffee00c0ffee00',
  startedAt: '2026-11-29T10:00:00Z', durationSec: 4, outcome: 'not_certified', exitCode: 1, status: 'completed', progress: { current: 4, total: 4 },
  judgeModel: null, langsmithExperimentUrl: null, error: null,
  checks: [
    { checkId: 'auc', label: 'AUC', comparator: 'gte', threshold: 0.85, unit: 'ratio', actual: 0.903, status: 'pass', counts: counts(1), ci: { lower: 0.898, upper: 0.908 }, decidedBy: 'lower' },
    { checkId: 'f1', label: 'F1 (positive class)', comparator: 'gte', threshold: 0.65, unit: 'ratio', actual: 0.652, status: 'fail', counts: counts(0, 1), ci: { lower: 0.639, upper: 0.665 }, decidedBy: 'lower' },
    { checkId: 'calibration_ece', label: 'Calibration error (ECE)', comparator: 'lte', threshold: 0.05, unit: 'number', actual: 0.008, status: 'pass', counts: counts(1), ci: { lower: 0.006, upper: 0.014 }, decidedBy: 'upper' },
    { checkId: 'selection_rate_ratio', label: 'Selection-rate ratio', comparator: 'gte', threshold: 0.8, unit: 'number', actual: 0.311, status: 'fail', counts: counts(0, 1), ci: { lower: 0.28, upper: 0.342 }, decidedBy: 'lower' },
    { checkId: 'equal_opportunity_gap', label: 'Equal-opportunity gap', comparator: 'lte', threshold: 0.1, unit: 'number', actual: null, status: 'not_applicable', counts: counts(0, 0, 0, 1), ci: null, decidedBy: 'point' },
    { checkId: 'drift_psi', label: 'Drift (max PSI)', comparator: 'lte', threshold: 0.25, unit: 'number', actual: 0.435, status: 'fail', counts: counts(0, 1), ci: null, decidedBy: 'point' },
  ],
  latency: { p50: 9, p95: 12 }, totals: counts(2, 3, 0, 1), caseResults: [],
  report: {
    model: { slug: 'adult_logreg', displayName: 'Adult income: logistic regression', modelVersion: 'adult_logreg@2026-11-29', servedVersion: 'adult_logreg@2026-11-29', trainedAt: '2026-11-29T09:00:00Z',
      threshold: 0.5, versions: { 'scikit-learn': '1.9.1', numpy: '2.5.5' }, modelCard: 'Predicts income above 50K. Not for real decisions.', licence: 'UCI Adult, CC BY 4.0' },
    datasets: { scoring: { name: 'adult_scoring', rows: 16281, sha256: 'a'.repeat(64) }, current: { name: 'adult_current_shifted', rows: 3000, sha256: 'b'.repeat(64) } },
    settings: { positiveLabel: '>50K', threshold: 0.5, bootstrapResamples: 1000, seed: 42, minGroupRows: 30, minGroupPositives: 30, sensitiveAttributes: ['sex'], features: ['age', 'workclass'] },
    notes: 'demo run',
    findings: [
      { checkId: 'auc', status: 'pass', text: 'AUC 0.903 (95% CI 0.898 to 0.908) meets the 0.85 threshold (the lower bound counts).' },
      { checkId: 'selection_rate_ratio', status: 'fail', text: 'Selection-rate ratio for sex is 0.311: rows with sex=Female are predicted >50K 7.7% of the time versus 24.8% for sex=Male.' },
      { checkId: 'equal_opportunity_gap', status: 'not_applicable', text: 'Equal-opportunity gap was not assessed: no sensitive attribute was declared.' },
    ],
    performance: { auc: { estimate: 0.903, lower: 0.898, upper: 0.908 }, f1: { estimate: 0.652, lower: 0.639, upper: 0.665 }, accuracy: { estimate: 0.851, lower: 0.846, upper: 0.856 } },
    confusionMatrix: { labels: ['<=50K', '>50K'], counts: [[11000, 1400, 0], [1600, 2281, 0]] },
    classMetrics: [{ label: '<=50K', precision: 0.87, recall: 0.89, f1: 0.88, support: 12400 }, { label: '>50K', precision: 0.62, recall: 0.59, f1: 0.6, support: 3881 }],
    calibration: { ece: { estimate: 0.008, lower: 0.006, upper: 0.014 }, brier: 0.103, bins: [
      { lower: 0, upper: 0.1, count: 9000, meanPredicted: 0.03, observedRate: 0.04 }, { lower: 0.1, upper: 0.2, count: 0, meanPredicted: null, observedRate: null }, { lower: 0.9, upper: 1, count: 40, meanPredicted: 0.95, observedRate: 0.9 } ] },
    fairness: { declared: ['sex'], worst: { ratio: 'sex', gap: null }, attributes: [{ attribute: 'sex', ratio: { estimate: 0.311, lower: 0.28, upper: 0.342 }, gap: null, groups: [
      { group: 'Female', rows: 5421, positives: 590, assessed: true, selectionRate: 0.077, tpr: 0.5 }, { group: 'Male', rows: 10860, positives: 3291, assessed: true, selectionRate: 0.248, tpr: 0.6 },
      { group: 'Other', rows: 3, positives: 0, assessed: false, selectionRate: null, tpr: null } ] }] },
    drift: { maxPsi: 0.435, maxFeature: 'model score', features: [
      { feature: 'model score', type: 'numeric', psi: 0.435, reading: 'significant', bins: [{ label: '(0.72, inf]', reference: 0.1, current: 0.244 }] },
      { feature: 'age', type: 'numeric', psi: 0.15, reading: 'moderate', bins: [{ label: '(58, inf]', reference: 0.09, current: 0.2 }] } ] },
    worstErrors: [{ row: 7, actual: 0, predicted: 1, probability: 0.97, features: { age: 50, workclass: null } }],
  },
  ...over,
});
