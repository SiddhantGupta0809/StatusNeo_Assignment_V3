type XLSXModule = typeof import('xlsx');
import type { Run } from '@/types';
import { formatScore, formatThreshold, formatMs } from './format';
import { totalFailures } from './verdict';
import { BOT_TYPE_META } from '@/config/botTypes';

const VERDICT_TEXT = { pass: 'PASS', fail: 'FAIL', not_applicable: 'NOT APPLICABLE', error: 'ERROR (counted as FAIL)' } as const;

/** Pure function: Run -> workbook. Kept separate from the download side effect so it is easy to test. */
export function buildRunWorkbook(XLSX: XLSXModule, run: Run) {
  const summary = [
    ['Report', run.name],
    ['Bot type', BOT_TYPE_META[run.botType].label],
    ['Bot name', run.botName],
    ['Verdict', run.outcome === 'certified' ? 'CERTIFIED' : 'NOT CERTIFIED'],
    ['Exit code', run.exitCode],
    ['Test set', run.testSetName],
    ['Test set version', `v${run.testSetVersion}`],
    ['Test set checksum (SHA-256, mocked)', run.testSetChecksum],
    ['Latency p50', formatMs(run.latency.p50)],
    ['Latency p95', formatMs(run.latency.p95)],
    ['Check verdicts: PASS', run.totals.pass],
    ['Check verdicts: FAIL (incl. ERROR)', totalFailures(run.totals)],
    ['  of which ERROR', run.totals.error],
    ['Check verdicts: NOT APPLICABLE (not scored)', run.totals.notApplicable],
    [],
    ['Thresholds'],
    ['Check', 'Threshold'],
    ...run.checks.map((c) => [c.label, formatThreshold(c)]),
  ];

  const perCheck = [
    ['Check', 'Threshold', 'Actual', 'Result', 'Pass', 'Fail', 'Error (counted as fail)', 'Not applicable'],
    ...run.checks.map((c) => [
      c.label,
      formatThreshold(c),
      formatScore(c.actual, c.unit),
      c.status === 'not_applicable' ? 'NOT APPLICABLE' : c.status.toUpperCase(),
      c.counts.pass,
      c.counts.fail,
      c.counts.error,
      c.counts.notApplicable,
    ]),
  ];

  const labelOf = (id: string) => run.checks.find((c) => c.checkId === id)?.label ?? id;
  const perCase: (string | number)[][] = [['Case ID', 'Check', 'Verdict', 'Reason', 'Evidence pointer', 'Evidence text', 'Latency (ms)']];
  for (const cr of run.caseResults) {
    for (const ch of cr.checks) {
      perCase.push([cr.caseId, labelOf(ch.checkId), VERDICT_TEXT[ch.verdict], ch.reason, ch.evidence.label, ch.evidence.text, cr.latencyMs]);
    }
  }

  const wb = XLSX.utils.book_new();
  const sheet = (rows: unknown[][], widths: number[]) => {
    const ws = XLSX.utils.aoa_to_sheet(rows);
    ws['!cols'] = widths.map((wch) => ({ wch }));
    return ws;
  };
  XLSX.utils.book_append_sheet(wb, sheet(summary, [44, 60]), 'Summary');
  XLSX.utils.book_append_sheet(wb, sheet(perCheck, [32, 14, 14, 16, 8, 8, 24, 16]), 'Per-Check Results');
  XLSX.utils.book_append_sheet(wb, sheet(perCase, [14, 30, 24, 60, 40, 70, 14]), 'Per-Case Results');
  return wb;
}

/** Triggers a browser download of `<run.name>.xlsx`. */
export async function downloadRunWorkbook(run: Run): Promise<void> {
  const XLSX = await import('xlsx'); // loaded on demand so the ~400 kB library stays out of the main bundle
  XLSX.writeFile(buildRunWorkbook(XLSX, run), `${run.name}.xlsx`);
}
