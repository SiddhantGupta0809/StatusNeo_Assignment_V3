import type { BotType } from './bot';
import type { TestCase } from './testCase';

export type TestSetStatus = 'draft' | 'published';

/** Row shape for the list screen (no case bodies). */
export interface TestSetSummary {
  id: string;
  name: string;
  /** Fixed at creation. Can never change. */
  botType: BotType;
  version: number;
  status: TestSetStatus;
  /** Shortened SHA-256 (mocked). */
  checksum: string;
  caseCount: number;
  reviewedCount: number;
  updatedAt: string;
  /** File name a generated set came from. */
  sourceDocument?: string | null;
}

export interface TestSet extends TestSetSummary {
  cases: TestCase[];
}
