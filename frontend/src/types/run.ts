import type { BotType } from './bot';
import type { CheckResult, Verdict, VerdictCounts } from './check';
import type { SourceRef, TestCase } from './testCase';

export interface Evidence {
  kind: 'response_excerpt' | 'retrieved_chunk' | 'log_line';
  /** Short pointer shown in tables, e.g. "Retrieved chunk – Leave Policy p.14". */
  label: string;
  text: string;
  /** Substring to highlight inside `text`. */
  highlight?: string;
}

export interface CaseCheckResult {
  checkId: string;
  verdict: Verdict;
  reason: string;
  evidence: Evidence;
}

export interface RagActual {
  botType: 'rag';
  answer: string;
  citations: SourceRef[];
  retrievedChunks: { document: string; page: number; text: string }[];
}
export interface ConversationalActual {
  botType: 'conversational';
  replies: string[];
}
export interface ClassifierActual {
  botType: 'classifier';
  /** `null` when the model call errored and produced no label. */
  predictedLabel: string | null;
  confidence: number | null;
  top3: { label: string; score: number }[];
}
export type ActualOutput = RagActual | ConversationalActual | ClassifierActual;

export interface CaseResult {
  caseId: string;
  testCase: TestCase;
  actual: ActualOutput;
  latencyMs: number;
  checks: CaseCheckResult[];
}

export interface ClassMetrics {
  label: string;
  precision: number;
  recall: number;
  f1: number;
  support: number;
}

export interface ConfusionMatrix {
  labels: string[];
  /** counts[expectedIdx][predictedIdx]; the last column is "no prediction (error)". */
  counts: number[][];
}

export interface LatencySummary {
  /** Only p50 and p95 exist. The app never shows an average. */
  p50: number;
  p95: number;
}

export type RunOutcome = 'certified' | 'not_certified';

export interface Run {
  id: string;
  /** botType_BotName_YYYYMMDD_HHMMSS */
  name: string;
  botType: BotType;
  botId: string;
  botName: string;
  testSetId: string;
  testSetName: string;
  testSetVersion: number;
  testSetChecksum: string;
  startedAt: string;
  durationSec: number;
  outcome: RunOutcome;
  /** CLI-equivalent exit code: 0 = certified, 1 = not certified. */
  exitCode: 0 | 1;
  checks: CheckResult[];
  latency: LatencySummary;
  totals: VerdictCounts;
  caseResults: CaseResult[];
  /** Classifier runs only. */
  confusionMatrix?: ConfusionMatrix;
  classMetrics?: ClassMetrics[];
}

export interface RunSummary {
  id: string;
  name: string;
  botType: BotType;
  botName: string;
  outcome: RunOutcome;
  startedAt: string;
}

export interface RunConfig {
  botType: BotType;
  botId: string;
  testSetId: string;
}

export interface RunProgress {
  current: number;
  total: number;
}
