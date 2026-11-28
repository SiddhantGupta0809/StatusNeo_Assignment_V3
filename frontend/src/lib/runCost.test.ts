import { describe, expect, it } from 'vitest';
import type { TestCase } from '@/types';
import { countBotCalls } from './runCost';

const conv = (turns: number): TestCase => ({ id: `c${turns}`, origin: 'llm', reviewed: true, botType: 'conversational', title: 't', expectsRefusal: false,
  turns: Array.from({ length: turns }, (_, i) => ({ user: `u${i}`, expectedBehaviour: 'e' })) });
const rag: TestCase = { id: 'r', origin: 'human', reviewed: true, botType: 'rag', question: 'q', expectedAnswer: 'a', expectedSources: [] };

describe('countBotCalls', () => {
  it('counts one call per turn of every conversation', () => {
    expect(countBotCalls([conv(3), conv(1), conv(2)])).toEqual({ calls: 6, conversations: 3 });
  });
  it('counts one call per question for other bot types and 0 for an empty set', () => {
    expect(countBotCalls([rag, rag])).toEqual({ calls: 2, conversations: 2 });
    expect(countBotCalls([])).toEqual({ calls: 0, conversations: 0 });
  });
});
