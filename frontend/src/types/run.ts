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
  /** Retrieval metrics only: the case's score from 0 to 1. */
  score?: number | null;
}

/** A citation returned by the bot. Document and page always exist; the rest is extra detail when the bot gives it. */
export interface CitedSource extends SourceRef {
  policyId?: string | null;
  section?: string | null;
  score?: number | null;
}

export interface RetrievalRecord {
  /** How many chunks precision and recall look at. */
  k: number;
  items: { rank: number; chunkId: number | null; page: number | null; pageEnd: number | null; similarity: number | null; sectionPath: string | null;
    /** `null` for unanswerable questions: there is no expected evidence to compare with. */
    relevant: boolean | null; sentToModel: boolean }[];
}

export interface RagActual {
  botType: 'rag';
  answer: string;
  citations: CitedSource[];
  /** The context blocks exactly as the bot sent them to its language model. */
  retrievedChunks: { document: string; page: number; text: string }[];
  /** True when the bot said it could not find the answer. */
  refused?: boolean;
  /** The ranking behind the retrieval metrics (absent for runs made before they existed, and for bots that return no chunks). */
  retrieval?: RetrievalRecord;
  /** Set when the bot could not be called at all (every check is then an ERROR). */
  error?: string;
}
/** One bot call inside a conversation. */
export interface ConversationTurnResult {
  user: string;
  /** The rubric for this turn. */
  expected: string;
  reply: string;
  /** `null` when the bot returns no refusal flag. */
  refused: boolean | null;
  intent?: string | null;
  /** `null` when the bot returns no citations field. */
  citations: { document: string; url?: string | null; sourceType?: 'official' | 'third_party'; page?: number }[] | null;
  latencyMs: number;
  /** Set when this call failed: the conversation stopped here. */
  error?: string;
  /** The user message was longer than the bot accepts and was cut. */
  truncated?: boolean;
}
export interface ConversationalActual {
  botType: 'conversational';
  replies: string[];
  /** Per-turn detail (reply, refused, intent, sources, latency): what each verdict can be audited against. */
  turns?: ConversationTurnResult[];
  error?: string;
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
/** `queued`/`running` while the Engine works, then `completed` or `failed`. */
export type RunStatus = 'queued' | 'running' | 'completed' | 'failed';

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
  /** `outcome`, `checks`, `totals` and `caseResults` are only meaningful once `status === 'completed'`. */
  status: RunStatus;
  progress: RunProgress;
  judgeModel: string | null;
  /** Link to the LangSmith experiment that scored this run. */
  langsmithExperimentUrl: string | null;
  /** Why a `failed` run failed. */
  error: string | null;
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
  outcome: RunOutcome | null;
  status: RunStatus;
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
