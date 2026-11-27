import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { buildRunWorkbook } from './excel';
import { getDb } from '@/services/mock/store';

describe('excel export', () => {
  const run = getDb().runs.find((r) => r.outcome === 'certified' && r.botType === 'rag')!;
  const wb = buildRunWorkbook(XLSX, run);

  it('has the three required sheets', () => {
    expect(wb.SheetNames).toEqual(['Summary', 'Per-Check Results', 'Per-Case Results']);
  });

  it('summary contains verdict, test set name/version/checksum, thresholds and p50/p95 but no average', () => {
    const text = JSON.stringify(XLSX.utils.sheet_to_json(wb.Sheets['Summary'], { header: 1 }));
    for (const needle of ['CERTIFIED', run.testSetName, `v${run.testSetVersion}`, run.testSetChecksum, 'Latency p50', 'Latency p95', 'Thresholds']) expect(text).toContain(needle);
    expect(text.toLowerCase()).not.toContain('average');
    expect(text.toLowerCase()).not.toContain('mean');
  });

  it('per-case sheet labels ERROR as counted-as-fail and gives N/A a reason', () => {
    const rows = XLSX.utils.sheet_to_json<Record<string, string>>(wb.Sheets['Per-Case Results']);
    expect(rows.some((r) => r['Verdict'] === 'ERROR (counted as FAIL)')).toBe(true);
    const na = rows.filter((r) => r['Verdict'] === 'NOT APPLICABLE');
    expect(na.length).toBeGreaterThan(0);
    expect(na.every((r) => r['Reason'].length > 10)).toBe(true);
  });
});
