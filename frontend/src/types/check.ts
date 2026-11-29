import type { BotType } from './bot';

/** Per-check outcome. `error` ALWAYS counts as a fail in totals. `not_applicable` is never a score. */
export type Verdict = 'pass' | 'fail' | 'not_applicable' | 'error';

export type Comparator = 'gte' | 'lte';
/** `ratio` is shown as a percentage, `ms` as milliseconds, `number` as a plain value with 3 decimals (ECE, PSI, fairness ratios). */
export type CheckUnit = 'ratio' | 'ms' | 'number';

export interface CheckDefinition {
  id: string;
  label: string;
  description: string;
  comparator: Comparator;
  threshold: number;
  unit: CheckUnit;
}

export interface BotTypeThresholds {
  checks: CheckDefinition[];
}

/** Thresholds keyed by bot type. */
export type ThresholdsConfig = Record<BotType, BotTypeThresholds>;

export interface VerdictCounts {
  pass: number;
  fail: number;
  error: number;
  notApplicable: number;
}

/** Run-level summary for one check. */
export interface CheckResult {
  checkId: string;
  label: string;
  comparator: Comparator;
  threshold: number;
  unit: CheckUnit;
  /** `null` only when every case was not applicable. */
  actual: number | null;
  status: Verdict; // 'pass' | 'fail' | 'not_applicable' at summary level
  counts: VerdictCounts;
  /** Classifier runs: the 95% bootstrap interval around `actual` (absent for checks without one, such as drift). */
  ci?: { lower: number; upper: number } | null;
  /** Classifier runs: which value decided the verdict (the interval's lower or upper bound, or the point value). */
  decidedBy?: 'lower' | 'upper' | 'point';
}
