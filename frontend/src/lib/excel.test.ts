import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { CELL_LIMIT, buildRunWorkbook } from './excel';
import { convRun, mlRun, ragRun } from '@/test/fixtures';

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

describe('excel export of a classifier run', () => {
  const mrun = mlRun();
  const mw = buildRunWorkbook(XLSX, mrun);
  const sheetRows = (name: string) => XLSX.utils.sheet_to_json<Record<string, string | number>>(mw.Sheets[name]);

  it('has the classifier sheets and no per-case sheet', () => {
    expect(mw.SheetNames).toEqual(['Summary', 'Per-Check Results', 'Calibration', 'Fairness', 'Drift', 'Findings']);
  });

  it('summary carries the model, both dataset checksums, the settings and the verdict; latency has no average', () => {
    const text = JSON.stringify(XLSX.utils.sheet_to_json(mw.Sheets['Summary'], { header: 1 }));
    for (const needle of ['NOT CERTIFIED', 'adult_scoring', 'a'.repeat(64), 'adult_current_shifted', 'b'.repeat(64), 'scikit-learn 1.9.1', '1000 / 42', '30 rows and 30 true positives', '9 ms / 12 ms', 'sex', 'demo run', mrun.testSetChecksum]) expect(text).toContain(needle);
    expect(text.toLowerCase()).not.toContain('average');
  });

  it('per-check sheet has the interval and the bound that decided the verdict; N/A is not a number', () => {
    const rows = sheetRows('Per-Check Results');
    expect(rows[0]).toMatchObject({ Check: 'AUC', 'CI lower (95%)': 0.898, 'CI upper (95%)': 0.908, 'Decided by': 'lower bound', Result: 'PASS' });
    expect(rows[1]).toMatchObject({ Check: 'F1 (positive class)', Result: 'FAIL', Value: '65.2%' });
    expect(rows[2]).toMatchObject({ 'Decided by': 'upper bound', Value: '0.008' });
    expect(rows[4]).toMatchObject({ Value: 'N/A', Result: 'NOT APPLICABLE', 'Decided by': '' });
    expect(rows[4]['CI lower (95%)']).toBeUndefined();
    expect(rows[5]).toMatchObject({ 'Decided by': 'value', Result: 'FAIL' });
  });

  it('calibration, fairness, drift and findings sheets carry the numbers behind the verdict', () => {
    expect(JSON.stringify(sheetRows('Calibration'))).toContain('0.103');
    const fair = JSON.stringify(sheetRows('Fairness'));
    expect(fair).toContain('Female'); expect(fair).toContain('too small to assess'); expect(fair).toContain('Selection-rate ratio');
    const drift = sheetRows('Drift');
    expect(drift[0]).toMatchObject({ Feature: 'model score', PSI: 0.435, Reading: 'significant', 'Training share': 0.1, 'Current share': 0.244 });
    const findings = sheetRows('Findings');
    expect(findings).toHaveLength(3);
    expect(findings[1]).toMatchObject({ Check: 'Selection-rate ratio', Result: 'FAIL' });
    expect(String(findings[1]['Finding'])).toContain('sex=Female');
  });

  it('says plainly when no sensitive attribute was declared and when a run has no report', () => {
    const none = mlRun();
    none.report!.fairness = { declared: [], attributes: [], worst: { ratio: null, gap: null } };
    expect(JSON.stringify(XLSX.utils.sheet_to_json(buildRunWorkbook(XLSX, none).Sheets['Fairness'], { header: 1 }))).toContain('NOT APPLICABLE');
    expect(() => buildRunWorkbook(XLSX, mlRun({ report: null }))).toThrow(/no audit report/);
  });

  it('a run whose model could not be scored still exports', () => {
    const failed = mlRun();
    failed.report = { ...failed.report!, error: 'HTTP 500 boom', performance: undefined, calibration: undefined, fairness: undefined, drift: { features: [], error: 'HTTP 500 boom' } };
    const w = buildRunWorkbook(XLSX, failed);
    expect(JSON.stringify(XLSX.utils.sheet_to_json(w.Sheets['Summary'], { header: 1 }))).toContain('HTTP 500 boom');
    expect(JSON.stringify(XLSX.utils.sheet_to_json(w.Sheets['Calibration'], { header: 1 }))).toContain('could not be scored');
  });
});
