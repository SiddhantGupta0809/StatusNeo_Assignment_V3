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
  page: number;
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
}

export interface ClassifierTestCase extends TestCaseBase {
  botType: 'classifier';
  documentText: string;
  fileName?: string;
  expectedLabel: string;
}

/** Discriminated union: narrow with `testCase.botType`. */
export type TestCase = RagTestCase | ConversationalTestCase | ClassifierTestCase;

export type TestCaseOf<T extends BotType> = Extract<TestCase, { botType: T }>;
