import type { CheckDefinition, CheckResult, Comparator, Verdict, VerdictCounts } from '@/types';

export const emptyCounts = (): VerdictCounts => ({ pass: 0, fail: 0, error: 0, notApplicable: 0 });

export function countVerdicts(verdicts: Verdict[]): VerdictCounts {
  const c = emptyCounts();
  for (const v of verdicts) {
    if (v === 'pass') c.pass++;
    else if (v === 'fail') c.fail++;
    else if (v === 'error') c.error++;
    else c.notApplicable++;
  }
  return c;
}

/** AUDIT RULE: an ERROR counts as a FAIL in every total. */
export const totalFailures = (c: VerdictCounts): number => c.fail + c.error;

/**
 * AUDIT RULE: NOT APPLICABLE is excluded from the denominator (never counted as 0).
 * Returns `null` when nothing was applicable.
 */
export function passRate(c: VerdictCounts): number | null {
  const denominator = c.pass + c.fail + c.error;
  return denominator === 0 ? null : c.pass / denominator;
}

export function meetsThreshold(actual: number, comparator: Comparator, threshold: number): boolean {
  return comparator === 'gte' ? actual >= threshold : actual <= threshold;
}

/** Build a run-level CheckResult from an already-computed actual value. */
export function buildCheckResult(def: CheckDefinition, actual: number | null, counts: VerdictCounts): CheckResult {
  const status: Verdict =
    actual === null ? 'not_applicable' : meetsThreshold(actual, def.comparator, def.threshold) ? 'pass' : 'fail';
  return {
    checkId: def.id,
    label: def.label,
    comparator: def.comparator,
    threshold: def.threshold,
    unit: def.unit,
    actual: actual === null ? null : Math.round(actual * 1000) / 1000,
    status,
    counts,
  };
}

/** Certified only if no check failed at run level. */
export function overallOutcome(checks: CheckResult[]): { outcome: 'certified' | 'not_certified'; exitCode: 0 | 1 } {
  const failed = checks.some((c) => c.status === 'fail' || c.status === 'error');
  return failed ? { outcome: 'not_certified', exitCode: 1 } : { outcome: 'certified', exitCode: 0 };
}
