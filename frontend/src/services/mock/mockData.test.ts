import { describe, expect, it } from 'vitest';
import { getDb } from './store';
import { BOT_TYPES } from '@/types';

describe('mock data covers every state for each bot type', () => {
  const db = getDb();
  for (const type of BOT_TYPES) {
    it(`${type}: 2+ bots, published + draft sets, certified + not-certified runs, N/A and ERROR`, () => {
      expect(db.bots.filter((b) => b.type === type).length).toBeGreaterThanOrEqual(2);
      const sets = db.testSets.filter((t) => t.botType === type);
      expect(sets.some((s) => s.status === 'published')).toBe(true);
      expect(sets.some((s) => s.status === 'draft' && s.cases.some((c) => c.origin === 'llm' && !c.reviewed))).toBe(true);
      const runs = db.runs.filter((r) => r.botType === type);
      expect(runs.some((r) => r.outcome === 'certified' && r.exitCode === 0)).toBe(true);
      expect(runs.some((r) => r.outcome === 'not_certified' && r.exitCode === 1)).toBe(true);
      const verdicts = runs.flatMap((r) => r.caseResults.flatMap((c) => c.checks.map((x) => x.verdict)));
      expect(verdicts).toContain('not_applicable');
      expect(verdicts).toContain('error');
    });
  }

  it('prints run outcomes (sanity)', () => {
    for (const r of db.runs) console.log(r.name, r.outcome, r.checks.map((c) => `${c.checkId}=${c.actual}:${c.status}`).join(' '));
  });
});
