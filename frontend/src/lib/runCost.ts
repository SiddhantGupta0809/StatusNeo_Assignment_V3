import type { TestCase } from '@/types';

/** How many times a run will call the bot: one call per turn of every conversation, one per question otherwise. */
export function countBotCalls(cases: TestCase[]): { calls: number; conversations: number } {
  const calls = cases.reduce((n, c) => n + (c.botType === 'conversational' ? c.turns.length : 1), 0);
  return { calls, conversations: cases.length };
}
