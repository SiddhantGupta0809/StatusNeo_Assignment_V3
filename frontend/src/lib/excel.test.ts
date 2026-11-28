import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { CELL_LIMIT, buildRunWorkbook } from './excel';
import { ragRun } from '@/test/fixtures';

const run = ragRun();
const wb = buildRunWorkbook(XLSX, run);
const rows = (sheet: string) => XLSX.utils.sheet_to_json<Record<string, string | number>>(wb.Sheets[sheet]);

describe('excel export', () => {
  it('has the three original sheets plus the new Case Details sheet', () => {
    expect(wb.SheetNames).toEqual(['Summary', 'Per-Check Results', 'Per-Case Results', 'Case Details']);
  });

  it('summary has the verdict, real checksum, judge model, LangSmith link, thresholds and p50/p95 but no average', () => {
    const text = JSON.stringify(XLSX.utils.sheet_to_json(wb.Sheets['Summary'], { header: 1 }));
    for (const needle of ['NOT CERTIFIED', run.testSetName, 'v2', run.testSetChecksum, 'gpt-6.2-astra', run.langsmithExperimentUrl!, 'Latency p50 / p95', '700 ms / 900 ms', 'not part of the verdict', 'Thresholds']) expect(text).toContain(needle);
    expect(text).not.toContain('mocked');
    expect(text.toLowerCase()).not.toContain('average');
    expect(rows('Per-Check Results').some((r) => String(r['Check']).toLowerCase().includes('latency'))).toBe(false); // latency is not a check
    expect(text.toLowerCase()).not.toContain('mean');
  });

  it('per-case sheet labels ERROR as counted-as-fail and gives N/A a reason', () => {
    const per = rows('Per-Case Results');
    expect(per.some((r) => r['Verdict'] === 'ERROR (counted as FAIL)')).toBe(true);
    const na = per.filter((r) => r['Verdict'] === 'NOT APPLICABLE');
    expect(na.length).toBeGreaterThan(0);
    expect(na.every((r) => String(r['Reason']).length > 10)).toBe(true);
  });

  it('case details has one row per case with input, expected, bot output, citations and every check', () => {
    const d = rows('Case Details');
    expect(d).toHaveLength(3);
    expect(Object.keys(d[0])).toEqual(expect.arrayContaining([
      'Case ID', 'Input', 'Expected', 'Expected sources', 'Bot output', 'Citations', 'Refused', 'Latency (ms)',
      'Faithfulness: verdict', 'Faithfulness: reason', 'Refusal correctness: verdict', 'Context sent to the language model',
    ]));
    expect(d[0]['Input']).toBe('How many sick leave days do I get?');
    expect(d[0]['Expected']).toBe('12 days per year.');
    expect(d[0]['Expected sources']).toBe('Handbook.pdf p.14');
    expect(d[0]['Bot output']).toBe('You get 12 days [1].');
    expect(d[0]['Citations']).toBe('Handbook.pdf p.14 (POL-HR-003)');
    expect(d[0]['Refused']).toBe('No');
    expect(d[0]['Faithfulness: verdict']).toBe('PASS');
    expect(String(d[0]['Context sent to the language model'])).toContain('Sick leave is 12 days per year.');
  });

  it('case details covers refusals, out-of-scope questions and a failed bot call', () => {
    const d = rows('Case Details');
    expect(d[1]['Expected sources']).toBe('None (out of scope)');
    expect(d[1]['Refused']).toBe('Yes');
    expect(d[1]['Faithfulness: verdict']).toBe('NOT APPLICABLE');
    expect(d[2]['Bot output']).toContain('(bot call failed) HTTP 502');
    expect(d[2]['Faithfulness: verdict']).toBe('ERROR (counted as FAIL)');
  });

  it("truncates text that would exceed Excel's cell limit", () => {
    const big = ragRun();
    const first = big.caseResults[0].actual;
    if (first.botType === 'rag') first.retrievedChunks = [{ document: 'Handbook.pdf', page: 1, text: 'x'.repeat(CELL_LIMIT * 2) }];
    const text = String(XLSX.utils.sheet_to_json<Record<string, string>>(buildRunWorkbook(XLSX, big).Sheets['Case Details'])[0]['Context sent to the language model']);
    expect(text.length).toBeLessThan(32767);
    expect(text).toContain('[truncated');
  });
});
