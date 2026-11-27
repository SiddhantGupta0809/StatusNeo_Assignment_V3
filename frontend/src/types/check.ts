import type { BotType } from './bot';

/** Per-check outcome. `error` ALWAYS counts as a fail in totals. `not_applicable` is never a score. */
export type Verdict = 'pass' | 'fail' | 'not_applicable' | 'error';

export type Comparator = 'gte' | 'lte';
export type CheckUnit = 'ratio' | 'ms';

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

/** Shape of thresholds.config.json: keyed by bot type. */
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
}
