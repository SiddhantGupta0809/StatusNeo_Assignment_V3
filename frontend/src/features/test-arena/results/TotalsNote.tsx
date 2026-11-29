import type { VerdictCounts } from '@/types';
import { totalFailures } from '@/lib/verdict';

/** Spells out how totals are counted, so the ERROR-as-FAIL and N/A-not-scored rules are visible. */
export function TotalsNote({ totals, unit = 'case checks' }: { totals: VerdictCounts; unit?: string }) {
  return (
    <p className="text-sm">
      Totals across all {unit}: <strong>{totals.pass} PASS</strong>, <strong>{totalFailures(totals)} FAIL</strong>
      {' '}({totals.fail} failed + {totals.error} ERROR; <em>ERROR is counted as FAIL in all totals</em>) and <strong>{totals.notApplicable} NOT APPLICABLE</strong>{' '}
      (not scored, and never counted as 0).
    </p>
  );
}
