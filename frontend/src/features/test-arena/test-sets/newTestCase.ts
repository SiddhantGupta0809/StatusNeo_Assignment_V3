import type { BotType, TestCase } from '@/types';

/** Blank human-written case for a given bot type. Human-written cases start as reviewed. */
export function newTestCase(botType: BotType, id: string): TestCase {
  const base = { id, origin: 'human' as const, reviewed: true };
  switch (botType) {
    case 'rag':
      return { ...base, botType, question: '', expectedAnswer: '', expectedSources: [{ document: '', page: 1 }] };
    case 'conversational':
      return { ...base, botType, title: '', expectsRefusal: false, turns: [{ user: '', expectedBehaviour: '' }] };
    case 'classifier':
      return { ...base, botType, scoringDataset: '', scoringChecksum: '', currentDataset: '', currentChecksum: '', sensitiveAttributes: [] };
  }
}
