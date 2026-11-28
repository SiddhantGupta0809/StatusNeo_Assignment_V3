import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { CELL_LIMIT, buildRunWorkbook } from './excel';
import { convRun, ragRun } from '@/test/fixtures';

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


describe('excel export of a conversational run', () => {
  const crun = convRun();
  const cw = buildRunWorkbook(XLSX, crun);
  const d = XLSX.utils.sheet_to_json<Record<string, string | number>>(cw.Sheets['Case Details']);

  it('lists every turn with "Turn n:" prefixes in one row per conversation', () => {
    expect(d).toHaveLength(2);
    expect(String(d[0]['Input'])).toBe('Complaint timeline\nTurn 1: How long does a complaint take?\nTurn 2: and for credit cards?');
    expect(String(d[0]['Expected'])).toBe('Turn 1: The bot should say 30 days.\nTurn 2: The bot should stay on the topic.');
    expect(String(d[0]['Bot output'])).toBe('Turn 1: Within 30 days [1].\nTurn 2: The same applies to cards [1].');
    expect(String(d[0]['Refused'])).toBe('Turn 1: No\nTurn 2: No');
  });

  it('shows the cited sources with their official / third-party label and the source text', () => {
    expect(String(d[0]['Citations'])).toContain('Grievance Redressal [official] https://www.hdfc.bank.in/g');
    expect(String(d[0]['Expected sources'])).toBe('Source text: A final response is given within 30 days.');
  });

  it('shows a failed turn plainly and "unknown" / "not returned" when the bot sends no flag or citations', () => {
    expect(String(d[1]['Bot output'])).toContain('(conversation stopped) Turn 2: HTTP 502 upstream failed');
    expect(String(d[1]['Bot output'])).toContain('Turn 2: (failed) HTTP 502 upstream failed');
    expect(String(d[1]['Refused'])).toBe('Turn 1: unknown\nTurn 2: unknown');
    expect(String(d[1]['Citations'])).toBe('Turn 1: not returned\nTurn 2: not returned');
    expect(d[1]['Instruction following: verdict']).toBe('ERROR (counted as FAIL)');
  });

  it('keeps the RAG sheet layout and still has no latency check or average', () => {
    expect(cw.SheetNames).toEqual(['Summary', 'Per-Check Results', 'Per-Case Results', 'Case Details']);
    const text = JSON.stringify(XLSX.utils.sheet_to_json(cw.Sheets['Summary'], { header: 1 })).toLowerCase();
    expect(text).toContain('900 ms / 1,400 ms');
    expect(text).not.toContain('average');
  });
});


describe('excel export of retrieval scores', () => {
  it('adds a Score column to the per-case sheet, blank for checks without a score', () => {
    const r = ragRun();
    r.caseResults[0].checks.push({ checkId: 'mrr', verdict: 'fail', reason: 'First relevant chunk at rank 3 of 20: reciprocal rank = 0.33', score: 0.333, evidence: { kind: 'retrieved_chunk', label: 'Retrieved chunks (top 6)', text: '#1 -' } });
    const rows = XLSX.utils.sheet_to_json<Record<string, string | number>>(buildRunWorkbook(XLSX, r).Sheets['Per-Case Results']);
    expect(Object.keys(rows[0])).toContain('Score');
    expect(rows.find((x) => x['Check'] === 'mrr')?.['Score']).toBe(0.333);
    expect(rows.find((x) => x['Check'] === 'Faithfulness')?.['Score'] ?? '').toBe('');
  });
});
