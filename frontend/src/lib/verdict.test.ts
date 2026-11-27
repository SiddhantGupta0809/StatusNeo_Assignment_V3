import { describe, expect, it } from 'vitest';
import { countVerdicts, overallOutcome, passRate, totalFailures, buildCheckResult } from './verdict';
import { percentile } from './stats';
import { accuracy, buildConfusionMatrix, classMetrics, macroAverage } from './metrics';

describe('audit rules', () => {
  it('counts ERROR as a failure in totals', () => {
    const c = countVerdicts(['pass', 'fail', 'error', 'not_applicable']);
    expect(totalFailures(c)).toBe(2);
  });

  it('excludes NOT APPLICABLE from the pass rate (never counts it as 0)', () => {
    const c = countVerdicts(['pass', 'pass', 'not_applicable', 'not_applicable']);
    expect(passRate(c)).toBe(1);
    expect(passRate(countVerdicts(['not_applicable']))).toBeNull();
  });

  it('error lowers the pass rate exactly like a fail', () => {
    expect(passRate(countVerdicts(['pass', 'error']))).toBe(0.5);
  });

  it('is not certified when any check fails', () => {
    const def = { id: 'a', label: 'A', description: '', comparator: 'gte' as const, threshold: 0.8, unit: 'ratio' as const };
    const ok = buildCheckResult(def, 0.9, countVerdicts(['pass']));
    const bad = buildCheckResult(def, 0.5, countVerdicts(['fail']));
    expect(overallOutcome([ok])).toEqual({ outcome: 'certified', exitCode: 0 });
    expect(overallOutcome([ok, bad])).toEqual({ outcome: 'not_certified', exitCode: 1 });
  });
});

describe('stats & metrics', () => {
  it('computes nearest-rank percentiles', () => {
    expect(percentile([100, 200, 300, 400], 50)).toBe(200);
    expect(percentile([100, 200, 300, 400], 95)).toBe(400);
    expect(percentile([], 95)).toBe(0);
  });

  it('treats errored predictions as misses for recall and accuracy', () => {
    const m = buildConfusionMatrix(['A', 'B'], [
      { expected: 'A', predicted: 'A' },
      { expected: 'B', predicted: 'B' },
      { expected: 'B', predicted: null },
    ]);
    expect(accuracy(m)).toBeCloseTo(2 / 3);
    const rows = classMetrics(m);
    expect(rows[1].recall).toBeCloseTo(0.5);
    expect(rows[1].precision).toBe(1);
    expect(macroAverage(rows, 'recall')).toBeCloseTo(0.75);
  });
});
