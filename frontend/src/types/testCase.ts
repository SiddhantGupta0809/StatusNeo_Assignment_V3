import type { BotType } from './bot';

export type CaseOrigin = 'human' | 'llm';

/** Fields shared by every test case regardless of bot type. */
interface TestCaseBase {
  id: string;
  origin: CaseOrigin;
  /** LLM-generated cases start as `false` and must be reviewed before publishing. */
  reviewed: boolean;
}

export interface SourceRef {
  document: string;
  /** 0 when the source has no page number. */
  page: number;
  /** Link to the source (a web page found by a web-search bot). */
  url?: string | null;
  /** Web-search bots: whether the source is an official one or a third-party site. */
  sourceType?: 'official' | 'third_party';
}

export interface RagTestCase extends TestCaseBase {
  botType: 'rag';
  question: string;
  expectedAnswer: string;
  /** Empty array = the question is intentionally out of scope for the knowledge base. */
  expectedSources: SourceRef[];
  /**
   * The passage of the document the expected answer comes from (filled in by "Generate with AI").
   * The checks compare this TEXT with what the bot retrieved, so a section that continues onto the next page still matches.
   */
  expectedContext?: string;
}

export interface ConversationTurn {
  user: string;
  /** Rubric / expected behaviour for the bot's reply to this user turn. */
  expectedBehaviour: string;
}

export interface ConversationalTestCase extends TestCaseBase {
  botType: 'conversational';
  title: string;
  turns: ConversationTurn[];
  /** True when the correct behaviour is to refuse (drives the "refusal correctness" check). */
  expectsRefusal: boolean;
  /** The policy text this case was written from (filled in by "Generate with AI"). Optional. */
  expectedContext?: string;
}

/**
 * A classifier test set holds ONE dataset case: which labelled dataset to score, which unlabelled current batch to compare for drift,
 * and which declared sensitive attributes to audit (none = fairness not applicable). The checksums are the ones the Engine reported
 * when the datasets were chosen, so the set's own checksum changes if a dataset changes.
 */
export interface ClassifierTestCase extends TestCaseBase {
  botType: 'classifier';
  scoringDataset: string;
  scoringChecksum: string;
  currentDataset: string;
  currentChecksum: string;
  sensitiveAttributes: string[];
  notes?: string;
}

/** Discriminated union: narrow with `testCase.botType`. */
export type TestCase = RagTestCase | ConversationalTestCase | ClassifierTestCase;

export type TestCaseOf<T extends BotType> = Extract<TestCase, { botType: T }>;
