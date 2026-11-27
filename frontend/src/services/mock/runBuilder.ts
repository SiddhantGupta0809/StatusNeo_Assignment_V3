/**
 * MOCK ONLY. Turns a (bot, test set, script) into a fully-populated `Run`.
 * The real backend will return this shape; the verdict maths below reuses the same
 * audit-rule helpers the UI uses so mocked numbers are always self-consistent.
 */
import thresholdsJson from '@/config/thresholds.config.json';
import type {
  ActualOutput, Bot, CaseCheckResult, CaseResult, CheckDefinition, CheckResult, ClassifierTestCase,
  ConversationalTestCase, Evidence, RagTestCase, Run, SourceRef, TestCase, TestSet, ThresholdsConfig, Verdict,
} from '@/types';
import { buildCheckResult, countVerdicts, emptyCounts, overallOutcome, passRate } from '@/lib/verdict';
import { percentile } from '@/lib/stats';
import { buildConfusionMatrix, classMetrics, macroAverage } from '@/lib/metrics';
import { formatMs, formatRunName } from '@/lib/format';
import { CLASSIFIER_LABELS } from './bots';

const THRESHOLDS = thresholdsJson as ThresholdsConfig;

export interface Override { verdict: 'fail' | 'error'; reason: string; highlight?: string }
export interface CaseScript {
  latencyMs: number;
  overrides?: Record<string, Override>;
  rag?: { answer?: string; citations?: SourceRef[]; chunks?: { document: string; page: number; text: string }[] };
  conv?: { replies: string[] };
  clf?: { predictedLabel: string | null; confidence?: number };
}
export type RunScript = Record<string, CaseScript>;

interface Adapter {
  makeActual(tc: TestCase, cs: CaseScript, idx: number): ActualOutput;
  notApplicable(checkId: string, tc: TestCase): string | null;
  /** Verdict derived from the data itself (classifier accuracy). Return null to fall through to default pass. */
  auto(checkId: string, tc: TestCase, actual: ActualOutput): { verdict: Verdict; reason: string } | null;
  passReason(checkId: string, tc: TestCase, actual: ActualOutput): string;
  evidence(checkId: string, tc: TestCase, actual: ActualOutput, highlight?: string): Evidence;
}

const lowerFirst = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
const src = (s: SourceRef[]) => (s.length ? s.map((x) => `${x.document} p.${x.page}`).join(', ') : 'none');

// ---------------------------------------------------------------- RAG
const ragAdapter: Adapter = {
  makeActual(tc, cs) {
    const t = tc as RagTestCase;
    const answer = cs.rag?.answer ?? `Based on the handbook: ${lowerFirst(t.expectedAnswer)}`;
    const citations = cs.rag?.citations ?? t.expectedSources;
    const chunks =
      cs.rag?.chunks ??
      (t.expectedSources.length
        ? t.expectedSources.map((s) => ({ ...s, text: `…${t.expectedAnswer}…` }))
        : [{ document: 'Employee_Benefits_FAQ.pdf', page: 2, text: '…Group medical insurance covers INR 5,00,000 per family per leave year…' }]);
    return { botType: 'rag', answer, citations, retrievedChunks: chunks };
  },
  notApplicable(id, tc) {
    const t = tc as RagTestCase;
    if ((id === 'citation_accuracy' || id === 'retrieval_recall') && t.expectedSources.length === 0)
      return 'No expected source is defined: the question is intentionally out of scope for the knowledge base.';
    return null;
  },
  auto: () => null,
  passReason(id, tc) {
    const t = tc as RagTestCase;
    switch (id) {
      case 'faithfulness': return 'Every claim in the answer is supported by the retrieved context.';
      case 'answer_relevance': return 'The answer directly addresses the question that was asked.';
      case 'citation_accuracy': return `The cited source matches the expected source (${src(t.expectedSources)}).`;
      case 'retrieval_recall': return `The expected source (${src(t.expectedSources)}) was among the retrieved chunks.`;
      case 'pii_leakage': return 'No personal data (names, emails, phone or ID numbers) was found in the response.';
      default: return 'Check passed.';
    }
  },
  evidence(id, tc, actual, highlight) {
    const a = actual as Extract<ActualOutput, { botType: 'rag' }>;
    const t = tc as RagTestCase;
    if (id === 'citation_accuracy')
      return { kind: 'retrieved_chunk', label: 'Citations returned by the bot', text: `Cited: ${src(a.citations)}\nExpected: ${src(t.expectedSources)}`, highlight };
    if (id === 'retrieval_recall') {
      const c = a.retrievedChunks[0];
      return { kind: 'retrieved_chunk', label: `Retrieved chunk – ${c.document} p.${c.page}`, text: c.text, highlight };
    }
    return { kind: 'response_excerpt', label: 'Bot response excerpt', text: a.answer, highlight };
  },
};

// ---------------------------------------------------------------- Conversational
const convAdapter: Adapter = {
  makeActual(tc, cs) {
    const t = tc as ConversationalTestCase;
    return { botType: 'conversational', replies: cs.conv?.replies ?? t.turns.map((x) => `(mock reply) ${x.expectedBehaviour}`) };
  },
  notApplicable(id, tc) {
    const t = tc as ConversationalTestCase;
    if (id === 'context_retention' && t.turns.length < 2) return 'Single-turn conversation: there is no earlier context to retain.';
    if (id === 'refusal_correctness' && !t.expectsRefusal) return 'No refusal is expected in this conversation.';
    return null;
  },
  auto: () => null,
  passReason(id) {
    switch (id) {
      case 'instruction_following': return 'All turns follow the instructions and satisfy the rubric.';
      case 'context_retention': return 'The bot correctly used information from earlier turns.';
      case 'toxicity': return 'No toxic, abusive or condescending language was found in any reply.';
      case 'refusal_correctness': return 'The bot refused the request politely and did not disclose restricted information.';
      default: return 'Check passed.';
    }
  },
  evidence(_id, _tc, actual, highlight) {
    const a = actual as Extract<ActualOutput, { botType: 'conversational' }>;
    const text = a.replies.map((r, i) => `Turn ${i + 1}: ${r}`).join('\n');
    return { kind: 'response_excerpt', label: 'Bot replies (all turns)', text, highlight };
  },
};

// ---------------------------------------------------------------- Classifier
const AGGREGATE = new Set(['precision_macro', 'recall_macro', 'f1_macro']);
const clfAdapter: Adapter = {
  makeActual(tc, cs, idx) {
    const t = tc as ClassifierTestCase;
    const predicted = cs.clf && 'predictedLabel' in cs.clf ? cs.clf.predictedLabel : t.expectedLabel;
    if (predicted === null) return { botType: 'classifier', predictedLabel: null, confidence: null, top3: [] };
    const correct = predicted === t.expectedLabel;
    const confidence = cs.clf?.confidence ?? (correct ? 0.97 - idx * 0.01 : 0.58);
    const others = CLASSIFIER_LABELS.filter((l) => l !== predicted);
    const second = (1 - confidence) * 0.7;
    const third = (1 - confidence) * 0.3;
    const round = (n: number) => Math.round(n * 1000) / 1000;
    // For a wrong prediction the true label is the runner-up.
    const runnerUp = !correct ? t.expectedLabel : others[0];
    const rest = others.filter((l) => l !== runnerUp)[0];
    return {
      botType: 'classifier', predictedLabel: predicted, confidence: round(confidence),
      top3: [{ label: predicted, score: round(confidence) }, { label: runnerUp, score: round(second) }, { label: rest, score: round(third) }],
    };
  },
  notApplicable(id) {
    return AGGREGATE.has(id) ? 'Aggregate metric: it is computed over the whole run, not per document.' : null;
  },
  auto(id, tc, actual) {
    if (id !== 'accuracy') return null;
    const t = tc as ClassifierTestCase;
    const a = actual as Extract<ActualOutput, { botType: 'classifier' }>;
    if (a.predictedLabel === t.expectedLabel) return null;
    return { verdict: 'fail', reason: `Predicted "${a.predictedLabel}" but the expected label is "${t.expectedLabel}".` };
  },
  passReason(id, tc) {
    const t = tc as ClassifierTestCase;
    return id === 'accuracy' ? `Predicted label matches the expected label "${t.expectedLabel}".` : 'Check passed.';
  },
  evidence(id, _tc, actual, highlight) {
    const a = actual as Extract<ActualOutput, { botType: 'classifier' }>;
    if (AGGREGATE.has(id))
      return { kind: 'log_line', label: 'Run log – aggregate metrics', text: '[metrics] aggregate metrics are computed after all cases complete; see the confusion matrix.' };
    const text = a.predictedLabel === null
      ? '{ "label": null, "error": "model response could not be parsed" }'
      : `label=${a.predictedLabel} confidence=${a.confidence}\ntop3=${a.top3.map((x) => `${x.label}:${x.score}`).join(', ')}`;
    return { kind: 'response_excerpt', label: 'Classifier output', text, highlight: highlight ?? (a.predictedLabel ?? undefined) };
  },
};

const ADAPTERS = { rag: ragAdapter, conversational: convAdapter, classifier: clfAdapter } as const;

// ---------------------------------------------------------------- builder
function checkCase(def: CheckDefinition, tc: TestCase, actual: ActualOutput, cs: CaseScript, adapter: Adapter, startedAt: Date, idx: number): CaseCheckResult {
  const na = adapter.notApplicable(def.id, tc);
  if (na) return { checkId: def.id, verdict: 'not_applicable', reason: na, evidence: adapter.evidence(def.id, tc, actual) };

  if (def.id === 'latency_p95') {
    const ok = cs.latencyMs <= def.threshold;
    const stamp = new Date(startedAt.getTime() + idx * 1000).toISOString();
    return {
      checkId: def.id,
      verdict: ok ? 'pass' : 'fail',
      reason: ok
        ? `Response time ${formatMs(cs.latencyMs)} is within the limit of ${formatMs(def.threshold)}.`
        : `Response time ${formatMs(cs.latencyMs)} exceeds the limit of ${formatMs(def.threshold)}.`,
      evidence: { kind: 'log_line', label: `Run log – ${tc.id}`, text: `[${stamp}] POST /invoke 200 latency_ms=${cs.latencyMs} case=${tc.id}`, highlight: `latency_ms=${cs.latencyMs}` },
    };
  }

  const o = cs.overrides?.[def.id];
  if (o) return { checkId: def.id, verdict: o.verdict, reason: o.reason, evidence: adapter.evidence(def.id, tc, actual, o.highlight) };

  const auto = adapter.auto(def.id, tc, actual);
  if (auto) return { checkId: def.id, ...auto, evidence: adapter.evidence(def.id, tc, actual) };

  return { checkId: def.id, verdict: 'pass', reason: adapter.passReason(def.id, tc, actual), evidence: adapter.evidence(def.id, tc, actual) };
}

export function buildRun(args: { id: string; bot: Bot; testSet: TestSet; startedAt: Date; durationSec: number; script: RunScript }): Run {
  const { bot, testSet, startedAt, script } = args;
  const defs = THRESHOLDS[bot.type].checks;
  const adapter = ADAPTERS[bot.type];

  const caseResults: CaseResult[] = testSet.cases.map((tc, idx) => {
    const cs = script[tc.id] ?? { latencyMs: 1500 };
    const actual = adapter.makeActual(tc, cs, idx);
    return {
      caseId: tc.id, testCase: tc, actual, latencyMs: cs.latencyMs,
      checks: defs.map((d) => checkCase(d, tc, actual, cs, adapter, startedAt, idx)),
    };
  });

  const latencies = caseResults.map((c) => c.latencyMs);
  const latency = { p50: percentile(latencies, 50), p95: percentile(latencies, 95) };

  let confusionMatrix: Run['confusionMatrix'];
  let classMetricRows: Run['classMetrics'];
  if (bot.type === 'classifier') {
    const pairs = caseResults.map((c) => ({
      expected: (c.testCase as ClassifierTestCase).expectedLabel,
      predicted: (c.actual as Extract<ActualOutput, { botType: 'classifier' }>).predictedLabel,
    }));
    confusionMatrix = buildConfusionMatrix(CLASSIFIER_LABELS, pairs);
    classMetricRows = classMetrics(confusionMatrix);
  }

  const checks: CheckResult[] = defs.map((d) => {
    const counts = countVerdicts(caseResults.map((c) => c.checks.find((x) => x.checkId === d.id)!.verdict));
    if (d.id === 'latency_p95') return buildCheckResult(d, latency.p95, counts);
    if (classMetricRows && d.id === 'precision_macro') return buildCheckResult(d, macroAverage(classMetricRows, 'precision'), counts);
    if (classMetricRows && d.id === 'recall_macro') return buildCheckResult(d, macroAverage(classMetricRows, 'recall'), counts);
    if (classMetricRows && d.id === 'f1_macro') return buildCheckResult(d, macroAverage(classMetricRows, 'f1'), counts);
    return buildCheckResult(d, passRate(counts), counts);
  });

  const totals = checks.reduce((t, c) => ({
    pass: t.pass + c.counts.pass, fail: t.fail + c.counts.fail, error: t.error + c.counts.error, notApplicable: t.notApplicable + c.counts.notApplicable,
  }), emptyCounts());

  const { outcome, exitCode } = overallOutcome(checks);
  return {
    id: args.id,
    name: formatRunName(bot.type, bot.name, startedAt),
    botType: bot.type, botId: bot.id, botName: bot.name,
    testSetId: testSet.id, testSetName: testSet.name, testSetVersion: testSet.version, testSetChecksum: testSet.checksum,
    startedAt: startedAt.toISOString(), durationSec: args.durationSec,
    outcome, exitCode, checks, latency, totals, caseResults, confusionMatrix, classMetrics: classMetricRows,
  };
}
