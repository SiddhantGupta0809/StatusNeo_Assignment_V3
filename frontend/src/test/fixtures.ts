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
